from tests.project_api import review_polish, update_project
from tests.test_generate import finish
from tests.test_translate import reply, with_cues


def test_polish_ignores_unknown_ids_and_leaves_cues_untouched(client, gateway, tmp_path):
    project = with_cues(client, tmp_path, count=2)
    first, second = (cue["id"] for cue in project["cues"])
    gateway.llm_script = [
        reply((first, "Line zero."), ("unknown", "Add me")),
        reply((first, "Line zero."), (second, "line 1")),
    ]

    started = client.post(f"/api/projects/{project['id']}/jobs", json={"type": "polish"})
    assert started.status_code == 202, started.text
    assert finish(client, started.json()["jobId"])["status"] == "done"
    updated = client.get(f"/api/projects/{project['id']}").json()
    assert updated["polishSuggestions"] == {first: {"original": "line 0", "text": "Line zero."}}
    assert updated["cues"] == project["cues"]


def test_review_accepts_only_selected_suggestions_and_marks_translation_stale(client, gateway, tmp_path):
    project = with_cues(client, tmp_path, count=2)
    path = f"/api/projects/{project['id']}"
    a, b = project["cues"]
    project = update_project(client, path, json={"cues": [{**a, "translation": "Translation"}, b]}).json()
    gateway.llm_script = [reply((a["id"], "Line zero."), (b["id"], "Line one."))]
    started = client.post(f"{path}/jobs", json={"type": "polish"})
    finish(client, started.json()["jobId"])
    proposals = client.get(path).json()["polishSuggestions"]

    accepted = review_polish(client,
        f"{path}/polish/review", json={"action": "accept", "suggestions": {a["id"]: proposals[a["id"]]}}
    )
    assert accepted.status_code == 200, accepted.text
    reverted = review_polish(client,
        f"{path}/polish/review", json={"action": "revert", "suggestions": {b["id"]: proposals[b["id"]]}}
    )
    assert reverted.status_code == 200, reverted.text
    assert reverted.json()["polishSuggestions"] == {}
    original, unchanged = project["cues"]
    assert reverted.json()["cues"] == [{**original, "text": "Line zero.", "translationStale": True}, unchanged]


def test_accept_all_does_not_apply_a_partial_review_if_a_cue_changed(client, gateway, tmp_path):
    project = with_cues(client, tmp_path, count=2)
    path = f"/api/projects/{project['id']}"
    a, b = project["cues"]
    gateway.llm_script = [reply((a["id"], "Line zero."), (b["id"], "Line one."))]
    started = client.post(f"{path}/jobs", json={"type": "polish"})
    assert finish(client, started.json()["jobId"])["status"] == "done"
    proposals = client.get(path).json()["polishSuggestions"]
    update_project(client, path, json={"cues": [a, {**b, "text": "Hand-edited."}]})

    request = {"action": "accept", "suggestions": proposals}
    assert review_polish(client, f"{path}/polish/review", json=request).status_code == 409
    assert [cue["text"] for cue in client.get(path).json()["cues"]] == ["line 0", "Hand-edited."]

    gateway.llm_script = [reply((a["id"], "Line zero."), (b["id"], "Hand-edited!"))]
    started = client.post(f"{path}/jobs", json={"type": "polish"})
    assert finish(client, started.json()["jobId"])["status"] == "done"
    proposals = client.get(path).json()["polishSuggestions"]
    response = review_polish(client, f"{path}/polish/review", json={"action": "accept", "suggestions": proposals})
    assert response.status_code == 200, response.text
    assert [cue["text"] for cue in response.json()["cues"]] == ["Line zero.", "Hand-edited!"]
    assert response.json()["polishSuggestions"] == {}


def test_polish_retries_duplicate_ids_and_can_clear_filler_only_text(client, gateway, tmp_path):
    project = with_cues(client, tmp_path, count=2)
    path = f"/api/projects/{project['id']}"
    a, b = project["cues"]
    a["text"], b["text"] = "Um.", "  Keep this.  "
    update_project(client, path, json={"cues": [a, b]})
    duplicate = reply((a["id"], "Uh."), (a["id"], "Hmm."), (b["id"], b["text"]))
    gateway.llm_script = [duplicate, duplicate, reply((a["id"], ""))]

    started = client.post(f"{path}/jobs", json={"type": "polish"})
    assert finish(client, started.json()["jobId"])["status"] == "done"
    assert [item["id"] for item in gateway.llm_requests[-1]["items"]] == [a["id"]]
    proposals = client.get(path).json()["polishSuggestions"]
    assert proposals == {a["id"]: {"original": "Um.", "text": ""}}

    accepted = review_polish(client, f"{path}/polish/review", json={"action": "accept", "suggestions": proposals})
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["cues"] == [{**a, "text": ""}, b]
