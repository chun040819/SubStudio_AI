import json
import sqlite3
from uuid import uuid4

from tests import media_fixtures as media
from tests.legacy import legacy_project
from tests.test_projects import upload
from tests.test_revision_history import match, move, restart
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
    runs = client.get(f"{path}/runs").json()["runs"]
    assert len(runs) == 2
    preview = client.get(f"{path}/runs/{runs[-1]['id']}/diff", params={"revisionId": after["revisionId"]}).json()
    assert preview["groups"][0]["protected"]
    assert preview["groups"][0]["after"][0]["text"] == "Second transcript"


def test_compare_split_merge_and_apply_modes_survive_reopen(client, settings, gateway, tmp_path):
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
        root = f"{path}/runs"
        runs = reopened.get(root).json()["runs"]
        assert len(runs) == 2
        run = f"{root}/{runs[1]['id']}"
        preview = reopened.get(f"{run}/diff", params={"revisionId": current["revisionId"]}).json()
        assert preview["revisionId"] == current["revisionId"]
        split, merged, matched, uncertain = preview["groups"]
        assert [g["kind"] for g in preview["groups"]] == ["split", "merged", "matched", "uncertain"]
        assert [g["protected"] for g in preview["groups"]] == [False, False, False, True]
        baseline = reopened.get(f"{run}/diff", params={"baseRunId": runs[0]["id"], "revisionId": current["revisionId"]}).json()
        assert baseline["groups"][-1]["before"][0]["text"] == "Manual text"

        def apply(project, key=None, **decision):
            return reopened.post(
                f"{run}/apply", headers={**match(project), "Idempotency-Key": key or uuid4().hex},
                json=decision,
            )

        assert apply(current, mode="full").status_code == 422
        assert apply(current, mode="batch", groups=[uncertain["id"]]).status_code == 422
        assert apply(current, mode="selected", groups=[uncertain["id"]]).status_code == 422
        selected = apply(current, mode="selected", groups=[matched["id"]]).json()
        assert [c["text"] for c in selected["cues"]][-2:] == ["Read that line", "Reviewed text"]
        assert apply(current, mode="batch", groups=[split["id"], merged["id"]]).status_code == 412

        batch = apply(selected, key="batch", mode="batch", groups=[split["id"], merged["id"]]).json()
        replay = apply(selected, key="batch", mode="batch", groups=[split["id"], merged["id"]]).json()
        assert replay["revisionId"] == batch["revisionId"]
        assert apply(selected, key="batch", mode="batch", groups=[split["id"]]).status_code == 409
        assert batch["cues"][0]["parentCueIds"] == [current["cues"][0]["id"]]
        assert [c["text"] for c in batch["cues"]] == ["Two", "parts", "Join these", "Read that line", "Reviewed text"]
        undone = move(reopened, path, "undo", batch)
        assert undone["cues"] == selected["cues"]

        replaced = apply(undone, mode="full", confirmed=True).json()
        assert [c["text"] for c in replaced["cues"]] == ["Two", "parts", "Join these", "Read that line", "Other words"]
        assert move(reopened, path, "undo", replaced)["cues"] == selected["cues"]
        assert reopened.get(root).json()["runs"] == runs


def test_import_does_not_treat_processed_checkpoint_as_original(client, settings, gateway, tmp_path):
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
    assert client.get(f"{path}/runs").json() == {"originalRawAvailable": False, "runs": []}

    gateway.transcript = segments((0, 2, "Hello world"))
    _, staged = generate(client, imported)
    assert staged["revisionId"] == imported["revisionId"]
    assert staged["cues"] == imported["cues"]
    listing = client.get(f"{path}/runs").json()
    assert not listing["originalRawAvailable"]
    assert listing["runs"][0]["rawAvailable"]
    run = listing["runs"][0]["id"]
    groups = client.get(f"{path}/runs/{run}/diff", params={"revisionId": staged["revisionId"]}).json()["groups"]
    assert groups[0]["protected"]
    assert groups[0]["before"][0]["importedText"]
    assert all("confidence" not in cue for g in groups for cue in g["before"] + g["after"])


def test_previous_sqlite_original_archive_can_be_compared(client, settings, gateway, tmp_path):
    gateway.transcript = segments((0, 2, "Archived first result"))
    _, project = generate(client, new_project(client, tmp_path))
    base = f"/api/projects/{project['id']}"
    folder = settings.data_dir / "projects" / project["id"]
    archive = folder / project["originalAsrFile"]
    old = json.loads(archive.read_text("utf-8"))
    del old["cues"], old["version"]
    archive.write_text(json.dumps(old), "utf-8")
    with sqlite3.connect(folder / "project.db") as db:
        db.execute("update asset set media = '{}' where kind = 'original-asr'")

    gateway.transcript = segments((0, 2, "Second result"))
    _, staged = generate(client, project)
    listing = client.get(f"{base}/runs").json()
    original, recent = listing["runs"]
    assert listing["originalRawAvailable"]
    assert original["rawAvailable"]
    groups = client.get(
        f"{base}/runs/{recent['id']}/diff",
        params={"revisionId": staged["revisionId"], "baseRunId": original["id"]},
    ).json()["groups"]
    assert groups[0]["before"][0]["text"] == "Archived first result"
