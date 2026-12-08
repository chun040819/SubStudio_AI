from tests.test_generate import generate, new_project, segments


def save(client, project, **body):
    return client.put(f"/api/projects/{project['id']}", json=body)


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
