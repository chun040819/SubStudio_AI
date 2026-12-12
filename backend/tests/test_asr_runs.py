from tests.project_api import update_project
from tests.test_generate import generate, new_project, segments


def test_regeneration_stages_run_and_preserves_project(client, gateway, tmp_path):
    gateway.transcript = segments((0, 2, "First transcript"))
    _, first = generate(client, new_project(client, tmp_path))
    path = f"/api/projects/{first['id']}"
    edited = update_project(client, path, json={"cues": [{**first["cues"][0], "text": "My edit"}]}).json()

    gateway.transcript = segments((0, 2, "Second transcript"))
    job, after = generate(client, first)

    assert job["status"] == "done"
    assert after["revisionId"] == edited["revisionId"]
    assert after["cues"] == edited["cues"]
    runs = client.get(f"{path}/asr-runs").json()["runs"]
    assert len(runs) == 2
    preview = client.get(f"{path}/asr-runs/{runs[-1]['id']}/comparison").json()
    assert preview["groups"][0]["protected"]
    assert preview["groups"][0]["after"][0]["text"] == "Second transcript"


def test_compare_split_merge_and_apply_modes_survive_reopen(client, settings, gateway, tmp_path):
    from tests import media_fixtures as media
    from tests.test_projects import upload
    from tests.test_revision_history import match, move, restart

    project = upload(client, media.tones(tmp_path / "compare.mp4", (12, 0.5))).json()
    path = f"/api/projects/{project['id']}"
    gateway.transcript = segments(
        (0, 2, "Two parts"), (3, 4, "Join"), (4, 5, "these"),
        (6, 8, "Read this line"), (9, 11, "Manual text"),
    )
    _, first = generate(client, project)
    edited_cues = first["cues"]
    edited_cues[-1]["text"] = "Reviewed text"
    edited = update_project(client, path, json={"cues": edited_cues}).json()

    gateway.transcript = segments(
        (0, 1, "Two"), (1, 2, "parts"), (3, 5, "Join these"),
        (6, 8, "Read that line"), (9, 11, "Other words"),
    )
    _, staged = generate(client, project)
    assert staged["revisionId"] == edited["revisionId"]

    with restart(settings) as reopened:
        current = reopened.post(f"{path}/open").json()
        root = f"{path}/asr-runs"
        runs = reopened.get(root).json()["runs"]
        assert len(runs) == 2
        run = f"{root}/{runs[1]['id']}"
        preview = reopened.get(f"{run}/comparison").json()
        assert preview["revisionId"] == current["revisionId"]
        split, merged, matched, uncertain = preview["groups"]
        assert [g["kind"] for g in preview["groups"]] == ["split", "merged", "matched", "uncertain"]
        assert [g["protected"] for g in preview["groups"]] == [False, False, False, True]
        baseline = reopened.get(f"{run}/comparison", params={"baseRunId": runs[0]["id"]}).json()
        assert baseline["groups"][-1]["before"][0]["text"] == "Manual text"

        def apply(project, **decision):
            return reopened.post(f"{run}/apply", headers=match(project), json=decision)

        assert apply(current, mode="full").status_code == 422
        assert apply(current, mode="batch", groups=[uncertain["id"]]).status_code == 422
        assert apply(current, mode="selected", groups=[uncertain["id"]]).status_code == 422
        selected = apply(current, mode="selected", groups=[matched["id"]]).json()
        assert [c["text"] for c in selected["cues"]][-2:] == ["Read that line", "Reviewed text"]
        assert apply(current, mode="batch", groups=[split["id"], merged["id"]]).status_code == 412

        batch = apply(selected, mode="batch", groups=[split["id"], merged["id"]]).json()
        assert [c["text"] for c in batch["cues"]] == ["Two", "parts", "Join these", "Read that line", "Reviewed text"]
        undone = move(reopened, path, "undo", batch)
        assert undone["cues"] == selected["cues"]

        replaced = apply(undone, mode="full", confirmed=True).json()
        assert [c["text"] for c in replaced["cues"]] == ["Two", "parts", "Join these", "Read that line", "Other words"]
        assert move(reopened, path, "undo", replaced)["cues"] == selected["cues"]
        assert reopened.get(root).json()["runs"] == runs


def test_import_does_not_treat_processed_checkpoint_as_original(client, settings, gateway, tmp_path):
    import json

    from tests import media_fixtures as media
    from tests.legacy import legacy_project

    legacy = legacy_project(settings, tmp_path)
    folder = settings.data_dir / "projects" / legacy["id"]
    (folder / "source.mp4").write_bytes(media.tones(tmp_path / "legacy-audio.mp4", (2, 0.5)).read_bytes())
    legacy["video"]["hasAudio"] = True
    (folder / "project.json").write_text(json.dumps(legacy), "utf-8")
    (folder / "generate-state.json").write_text(json.dumps({
        "segments": [], "shaped": legacy["cues"], "language": "en",
    }), "utf-8")
    path = f"/api/projects/{legacy['id']}"
    imported = client.post(f"{path}/open").json()
    assert not gateway.requests
    assert imported["originalAsr"] == "unavailable"
    assert client.get(f"{path}/asr-runs").json() == {"originalRawAvailable": False, "runs": []}

    gateway.transcript = segments((0, 2, "Hello world"))
    _, staged = generate(client, imported)
    assert staged["revisionId"] == imported["revisionId"]
    assert staged["cues"] == imported["cues"]
    listing = client.get(f"{path}/asr-runs").json()
    assert not listing["originalRawAvailable"]
    assert listing["runs"][0]["rawAvailable"]
    run = listing["runs"][0]["id"]
    groups = client.get(f"{path}/asr-runs/{run}/comparison").json()["groups"]
    assert groups[0]["protected"]
    assert all("confidence" not in cue for g in groups for cue in g["before"] + g["after"])
