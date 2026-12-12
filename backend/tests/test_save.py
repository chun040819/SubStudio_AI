from tests.project_api import update_project
from tests.test_generate import generate, new_project, segments


def save(client, project, **body):
    return update_project(client, f"/api/projects/{project['id']}", json=body)


def generated(client, gateway, tmp_path) -> dict:
    gateway.transcript = segments((0.0, 1.0, "helo"), (1.0, 2.0, "world"))
    _, project = generate(client, new_project(client, tmp_path))
    return project


def test_saving_persists_edited_cues_and_name(client, gateway, tmp_path):
    project = generated(client, gateway, tmp_path)
    cues = project["cues"]
    cues[0] = {**cues[0], "text": "hello", "start": 0.2, "end": 0.9}

    response = save(client, project, name="Lecture one", cues=cues)

    assert response.status_code == 200, response.text
    stored = client.get(f"/api/projects/{project['id']}").json()
    assert stored["name"] == "Lecture one"
    assert [(c["id"], c["start"], c["end"], c["text"]) for c in stored["cues"]] == [
        ("c_0001", 0.2, 0.9, "hello"),
        ("c_0002", 1.0, 2.0, "world"),
    ]


def test_a_cue_that_does_not_end_after_it_starts_is_rejected(client, gateway, tmp_path):
    project = generated(client, gateway, tmp_path)
    cues = project["cues"]
    cues[1] = {**cues[1], "start": 2.0, "end": 2.0}

    response = save(client, project, cues=cues)

    assert response.status_code == 422
    stored = client.get(f"/api/projects/{project['id']}").json()
    assert (stored["cues"][1]["start"], stored["cues"][1]["end"]) == (1.0, 2.0)


def test_negative_start_is_rejected(client, gateway, tmp_path):
    project = generated(client, gateway, tmp_path)

    assert save(client, project, cues=[{**project["cues"][0], "start": -1.0}]).status_code == 422


def test_cue_ids_are_never_reused_after_delete_and_add(client, gateway, tmp_path):
    project = generated(client, gateway, tmp_path)
    kept = project["cues"][:1]  # c_0002 deleted

    saved = save(client, project, cues=[*kept, {"start": 3.0, "end": 4.0, "text": "new"}]).json()
    again = save(client, project, cues=[*saved["cues"], {"start": 5.0, "end": 6.0, "text": "newer"}]).json()

    assert [c["id"] for c in again["cues"]] == ["c_0001", "c_0003", "c_0004"]


def test_saving_without_translation_flags_keeps_the_stored_ones(client, gateway, tmp_path):
    project = generated(client, gateway, tmp_path)
    cue = {**project["cues"][0], "translation": "你好", "translationEdited": True}
    save(client, project, cues=[cue, project["cues"][1]])

    bare = {k: cue[k] for k in ("id", "start", "end", "text", "translation")}
    stored = save(client, project, cues=[{**bare, "start": 0.1}, project["cues"][1]]).json()

    assert stored["cues"][0]["translationEdited"] is True
    assert stored["cues"][0]["translationStale"] is False


def test_editing_text_of_a_translated_cue_marks_translation_stale(client, gateway, tmp_path):
    project = generated(client, gateway, tmp_path)
    cue = {**project["cues"][0], "translation": "你好"}
    save(client, project, cues=[cue, project["cues"][1]])

    stored = save(client, project, cues=[{**cue, "text": "hello"}, project["cues"][1]]).json()

    assert stored["cues"][0]["translationStale"] is True
    assert stored["cues"][1]["translationStale"] is False


def test_split_and_merge_keep_unique_ids_and_ordered_times(client, gateway, tmp_path):
    project = generated(client, gateway, tmp_path)
    first, second = project["cues"]
    split = [
        {"start": 0.0, "end": 0.5, "text": "he"},
        {"start": 0.5, "end": 1.0, "text": "lo"},
        second,
    ]

    saved = save(client, project, cues=split)
    assert saved.status_code == 200, saved.text
    left, right, kept = saved.json()["cues"]
    assert len({first["id"], left["id"], right["id"], kept["id"]}) == 4
    assert kept["id"] == second["id"]
    assert [(c["start"], c["end"]) for c in (left, right, kept)] == [
        (0.0, 0.5), (0.5, 1.0), (1.0, 2.0),
    ]

    merged = {**left, "end": right["end"], "text": "he lo"}
    assert save(client, project, cues=[merged, kept]).status_code == 200
    assert save(client, project, cues=[merged, {**kept, "id": merged["id"]}]).status_code == 422
    stored = client.get(f"/api/projects/{project['id']}").json()
    assert [(c["id"], c["start"], c["end"], c["text"]) for c in stored["cues"]] == [
        (left["id"], 0.0, 1.0, "he lo"),
        (second["id"], 1.0, 2.0, "world"),
    ]


def test_undo_restores_cue_identity_and_translation_flags(client, gateway, tmp_path):
    project = generated(client, gateway, tmp_path)
    first, second = project["cues"]
    translated = {**first, "translation": "你好"}
    original = save(client, project, cues=[translated, second]).json()["cues"]
    edited = {**original[0], "text": "hello", "translation": "哈囉"}
    saved = save(client, project, cues=[edited])
    changed = saved.json()["cues"][0]
    assert changed["translationEdited"] and changed["translationStale"]

    restored = client.post(f"/api/projects/{project['id']}/history/undo",
                           headers={"If-Match": saved.headers["ETag"]})
    assert restored.status_code == 200, restored.text
    assert restored.json()["cues"] == original
