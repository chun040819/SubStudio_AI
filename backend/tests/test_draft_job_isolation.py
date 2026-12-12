import threading

from tests.test_draft_commit import commit, preview
from tests.test_job_checkpoints import wait_for_job
from tests.test_revision_history import restart
from tests.test_translate import with_cues


def test_draft_job_keeps_its_base_across_another_drafts_commit(
    client, gateway, settings, tmp_path, monkeypatch,
):
    initial = with_cues(client, tmp_path, count=90)
    project = f"/api/projects/{initial['id']}"
    drafts = f"{project}/drafts"

    def create(name):
        return client.post(drafts, json={"name": name}).json()["drafts"][-1]

    def select(draft):
        assert client.put(f"{drafts}/active", json={"draftId": draft["id"]}).status_code == 200

    def start(draft, target):
        return client.post(f"{project}/jobs", json={
            "type": "translate", "params": {"target": target}, "draftId": draft["id"],
        })

    b = create("B")
    b_path = f"{drafts}/{b['id']}"
    response = start(b, "ja")
    assert response.status_code == 202, response.text
    wait_for_job(client, f"/api/jobs/{response.json()['jobId']}", "done")
    b = client.get(drafts).json()["drafts"][0]
    b_review = preview(client, b_path, b, ["translations"])

    a = create("A")
    a_path = f"{drafts}/{a['id']}"
    a = client.patch(a_path, json={"version": a["version"], "cutIntervals": [
        {"start": 0.1, "end": 0.2}, {"start": 0.3, "end": 0.4},
    ]}).json()["drafts"][-1]
    chosen = client.put(f"{a_path}/selection", json={"expectedDraftVersion": a["version"], "selectedChangeIds": ["cut-0"]})
    assert chosen.json()["drafts"][-1]["selectedCutIds"] == ["cut-0"]
    assert start({**a, "id": " "}, "en").status_code == 422
    old_approval = preview(client, a_path, a, ["cut-0"])["identity"]
    entered = threading.Event()
    release = threading.Event()
    complete = gateway.complete_json
    gateway.llm_requests.clear()

    def respond(system, payload, before_request):
        if len(gateway.llm_requests) == 1:
            entered.set()
            assert release.wait(10)
        return complete(system, payload, before_request)

    monkeypatch.setattr(gateway, "complete_json", respond)
    response = start(a, "en")
    assert response.status_code == 202, response.text
    job = f"/api/jobs/{response.json()['jobId']}"
    try:
        assert entered.wait(10)
        activity = client.get("/api/jobs/active").json()
        assert activity["projectId"] == initial["id"]
        assert activity["job"]["draftId"] == a["id"]
        assert activity["job"]["progress"] == 1 / 3
        assert client.patch(a_path, json={"version": a["version"], "name": "Locked"}).status_code == 409
        assert client.delete(a_path).status_code == 409
        assert commit(client, a_path, old_approval).status_code == 409
        select(b)
        assert start(b, "en").status_code == 409
        applied = commit(client, b_path, b_review["identity"])
        assert applied.status_code == 200, applied.text
        saved_b = client.patch(b_path, json={"version": b["version"], "name": "Edited B"})
        assert saved_b.status_code == 200, saved_b.text
    finally:
        release.set()
    assert wait_for_job(client, job, "done")["draftId"] == a["id"]
    with restart(settings) as reopened:
        saved = reopened.post(f"{project}/open").json()
        assert saved["revisionId"] == applied.json()["revisionId"]
        assert saved["canUndo"]
        assert all(cue["translation"] == f"ja:{cue['text']}" for cue in saved["cues"])
        state = reopened.get(drafts).json()
        assert state["activeDraftId"] == b["id"]
        saved_b, saved_a = state["drafts"]
        assert saved_b["name"] == "Edited B"
        assert saved_a["baseRevisionId"] == initial["revisionId"]
        assert saved_a["selectedCutIds"] == ["cut-0"]
        last = initial["cues"][-1]
        assert saved_a["translationProposal"]["cues"][-1]["translation"] == f"en:{last['text']}"
        assert gateway.llm_requests[-1]["items"][-1]["text"] == last["text"]
        assert commit(reopened, a_path, old_approval).status_code == 412
        updated = reopened.post(f"{a_path}/revalidate", headers={"Idempotency-Key": "revalidate-a"}, json={
            "expectedDraftVersion": saved_a["version"], "currentRevision": saved["revisionId"],
        })
        assert updated.status_code == 200, updated.text
        fresh = updated.json()["drafts"][-1]
        assert "translationProposal" not in fresh
        assert fresh["selectedCutIds"] == ["cut-0"]
        assert preview(reopened, a_path, fresh, ["cut-0"])["identity"] != old_approval
