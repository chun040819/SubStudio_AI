import json
import subprocess
import sys
import threading
import time

import httpx2
import pytest
from openai import OpenAI

from app.gateway import IAIGateway, get_gateway
from app.main import app

from tests.project_api import set_ai_grant, update_project
from tests.test_translate import with_cues


def wait_for_job(client, path, status):
    job = {}
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        job = client.get(path).json()
        if job["status"] == status:
            return job
        time.sleep(0.02)
    raise AssertionError(f"Expected {status}, got {job}")


def delayed_translation(client, gateway, tmp_path, monkeypatch, *, draft_job=False):
    project = with_cues(client, tmp_path, count=90)
    path = f"/api/projects/{project['id']}"
    entered = threading.Event()
    release = threading.Event()
    complete = gateway.complete_json

    def respond(system, payload, before_request):
        before_request()
        if len(gateway.llm_requests) == 1:
            entered.set()
            assert release.wait(10)
        return complete(system, payload, lambda: None)

    monkeypatch.setattr(gateway, "complete_json", respond)
    request = {"type": "translate", "params": {"target": "en"}}
    if draft_job:
        drafts = client.post(f"{path}/drafts", json={"name": "Translation"}).json()
        request["draftId"] = drafts["activeDraftId"]
    response = client.post(f"{path}/jobs", json=request)
    assert response.status_code == 202
    assert entered.wait(10)
    return path, f"/api/jobs/{response.json()['jobId']}", release


def test_pause_finishes_the_in_flight_batch_and_resume_skips_it(client, gateway, tmp_path, monkeypatch):
    project, job, release = delayed_translation(client, gateway, tmp_path, monkeypatch)
    try:
        assert client.post(f"{job}/pause").status_code == 200
        assert client.get(job).json()["status"] == "pausing"
    finally:
        release.set()
    paused = wait_for_job(client, job, "paused")
    assert paused["progress"] == 2 / 3
    assert len(gateway.llm_requests) == 2
    assert all(cue["translation"] is None for cue in client.get(project).json()["cues"])
    style = client.get(project).json()["style"]
    style.update(preset="custom", original={**style["original"], "color": "#DEDEDE"})
    assert update_project(client, project, json={"style": style}).status_code == 200

    assert client.post(f"{job}/resume").status_code == 202
    wait_for_job(client, job, "done")
    assert [len(request["items"]) for request in gateway.llm_requests] == [40, 40, 10]
    assert all(cue["translation"] for cue in client.get(project).json()["cues"])


@pytest.mark.parametrize("draft_job", [False, True])
def test_cancel_suppresses_late_translation_and_keeps_the_global_slot_until_drained(
    client, gateway, tmp_path, monkeypatch, draft_job,
):
    project, job, release = delayed_translation(client, gateway, tmp_path, monkeypatch, draft_job=draft_job)
    other = with_cues(client, tmp_path, count=1)
    try:
        assert client.post(f"{job}/cancel").status_code == 200
        assert client.get(job).json()["status"] == "cancelled"
        response = client.post(f"/api/projects/{other['id']}/jobs", json={"type": "polish"})
        assert response.status_code == 409
    finally:
        release.set()

    deadline = time.monotonic() + 10
    while response.status_code == 409 and time.monotonic() < deadline:
        response = client.post(f"/api/projects/{other['id']}/jobs", json={"type": "polish"})
        time.sleep(0.02)
    assert response.status_code == 202
    wait_for_job(client, f"/api/jobs/{response.json()['jobId']}", "done")
    assert client.get(job).json()["status"] == "cancelled"
    assert all(cue["translation"] is None for cue in client.get(project).json()["cues"])
    if draft_job:
        assert "translationProposal" not in client.get(f"{project}/drafts").json()["drafts"][0]


@pytest.mark.parametrize("action,draft_job", [("resume", False), ("discard", False), ("resume", True)])
def test_reopen_after_backend_exits_mid_batch(client, gateway, settings, tmp_path, action, draft_job):
    before = with_cues(client, tmp_path, count=90)
    project = f"/api/projects/{before['id']}"
    drafts = f"{project}/drafts"
    draft = client.post(drafts, json={"name": "Cuts"}).json()["drafts"][0]
    plan = f"{drafts}/{draft['id']}"
    cuts = [{"start": index / 10, "end": (index + 0.5) / 10} for index in range(30)]
    saved = client.patch(plan, json={"version": 1, "cutIntervals": cuts})
    assert saved.status_code == 200
    selection = {
        "expectedDraftVersion": 2,
        "baseRevision": before["revisionId"],
        "selectedChangeIds": [f"cut-{index}" for index in range(25)],
    }
    headers = {"Idempotency-Key": "select-25-cuts"}
    preview = client.post(f"{plan}/preview", json=selection, headers=headers)
    assert preview.status_code == 200
    assert len(preview.json()["cutIntervals"]) == 25
    saved_drafts = client.get(drafts).json()
    assert saved_drafts["drafts"][0]["selectedCutIds"] == selection["selectedChangeIds"]

    approval_b = {}
    if draft_job:
        b = client.post(drafts, json={"name": "B"}).json()["drafts"][-1]
        b_path = f"{drafts}/{b['id']}"
        b = client.patch(b_path, json={"version": b["version"], "cutIntervals": [
            {"start": 3.5, "end": 4.0},
        ]}).json()["drafts"][-1]
        approval_b = client.post(f"{b_path}/preview", headers={"Idempotency-Key": "preview-b"}, json={
            "expectedDraftVersion": b["version"], "baseRevision": before["revisionId"],
            "selectedChangeIds": ["cut-0"],
        }).json()["identity"]
        assert client.put(f"{drafts}/active", json={"draftId": draft["id"]}).status_code == 200

    # Exit a separate backend process during the second provider call, without
    # letting its worker run any failure handler or shutdown callback.
    worker = """
import json
import os
import sys
import time
from pathlib import Path
from fastapi.testclient import TestClient
from app.config import Settings, get_settings
from app.gateway import get_gateway
from app.main import app
from tests.conftest import FakeGateway
from tests.test_draft_commit import commit

class InterruptedGateway(FakeGateway):
    def complete_json(self, system, user, before_request):
        if self.llm_requests:
            approval = json.loads(sys.argv[4])
            if approval:
                draft_id = approval["draftId"]
                drafts = f"{sys.argv[2]}/drafts"
                assert client.put(f"{drafts}/active", json={"draftId": draft_id}).status_code == 200
                applied = commit(client, f"{drafts}/{draft_id}", approval)
                assert applied.status_code == 200, applied.text
            os._exit(42)
        return super().complete_json(system, user, before_request)

settings = Settings("test-key", "http://gateway.invalid/v1", "Asr", "Furen-std",
                    "ffmpeg", "ffprobe", Path(sys.argv[1]))
app.dependency_overrides[get_settings] = lambda: settings
app.dependency_overrides[get_gateway] = InterruptedGateway
with TestClient(app) as client:
    request = {"type": "translate", "params": {"target": "en"}}
    if sys.argv[3]:
        request["draftId"] = sys.argv[3]
    response = client.post(f"{sys.argv[2]}/jobs", json=request)
    assert response.status_code == 202, response.text
    time.sleep(10)
"""
    stopped = subprocess.run(
        [sys.executable, "-c", worker, str(settings.data_dir), project,
         draft["id"] if draft_job else "", json.dumps(approval_b)],
        capture_output=True, text=True, timeout=15,
    )
    assert stopped.returncode == 42, stopped.stderr

    reopened = client.post(f"{project}/open").json()
    checkpoint = reopened["lastJob"]
    job = f"/api/jobs/{checkpoint['id']}"
    assert checkpoint["status"] == "interrupted"
    assert checkpoint["progress"] == 1 / 3
    assert not gateway.llm_requests
    assert all(cue["translation"] is None for cue in reopened["cues"])
    assert client.get(drafts).json()["drafts"][0] == saved_drafts["drafts"][0]
    assert client.post(f"{plan}/preview", json=selection, headers=headers).json() == preview.json()
    assert client.post(f"{job}/retry").status_code == 409

    if draft_job:
        assert reopened["revisionId"] != before["revisionId"]
        assert reopened["cutIntervals"] == [{"start": 3.5, "end": 4.0}]
        assert client.get(drafts).json()["activeDraftId"] == approval_b["draftId"]
        last = before["cues"][-1]
        assert client.post(f"{job}/resume").status_code == 202
        assert wait_for_job(client, job, "done")["requiresRevalidation"]
        assert [len(request["items"]) for request in gateway.llm_requests] == [40, 10]
        assert gateway.llm_requests[-1]["items"][-1]["text"] == last["text"]
        current = client.get(project).json()
        assert current["revisionId"] == reopened["revisionId"]
        assert current["cues"][-1]["text"] == last["text"]
        assert current["cues"][-1]["translation"] is None
        recovered = client.get(drafts).json()["drafts"][0]
        assert recovered["selectedCutIds"] == selection["selectedChangeIds"]
        assert recovered["translationProposal"]["cues"][-1]["translation"] == f"en:{last['text']}"
    elif action == "resume":
        assert client.post(f"{job}/resume").status_code == 202
        wait_for_job(client, job, "done")
        assert [len(request["items"]) for request in gateway.llm_requests] == [40, 10]
        assert all(cue["translation"] == f"en:{cue['text']}" for cue in client.get(project).json()["cues"])
    else:
        assert client.post(f"{job}/discard").status_code == 200
        after = client.post(f"{project}/open").json()
        assert after["lastJob"]["status"] == "cancelled"
        assert after["revisionId"] == before["revisionId"]
        assert after["cues"] == before["cues"]
        assert (after["canUndo"], after["canRedo"]) == (before["canUndo"], before["canRedo"])
        assert client.get(drafts).json() == saved_drafts
        assert client.post(f"{job}/resume").status_code == 409


@pytest.mark.parametrize("draft_job", [False, True])
def test_resume_rejects_a_changed_project_revision(client, gateway, tmp_path, monkeypatch, draft_job):
    project, job, release = delayed_translation(client, gateway, tmp_path, monkeypatch, draft_job=draft_job)
    try:
        assert client.post(f"{job}/pause").status_code == 200
    finally:
        release.set()
    wait_for_job(client, job, "paused")
    assert update_project(client, project, json={"cues": [{"start": 0, "end": 1, "text": "New text"}]}).status_code == 200
    assert client.post(f"{job}/resume").status_code == 409
    assert len(gateway.llm_requests) == 2


def test_resume_rejects_a_changed_provider_assignment(client, gateway, tmp_path, monkeypatch):
    project, job, release = delayed_translation(client, gateway, tmp_path, monkeypatch)
    try:
        assert client.post(f"{job}/pause").status_code == 200
    finally:
        release.set()
    wait_for_job(client, job, "paused")
    assert client.put("/api/providers/translation", json={"model": "Other"}).status_code == 200
    assert client.post(f"{job}/resume").status_code == 409
    assert len(gateway.llm_requests) == 2


def test_pause_stops_transient_llm_retries(client, settings, tmp_path, monkeypatch):
    project = with_cues(client, tmp_path, count=1)
    set_ai_grant(client, f"/api/projects/{project['id']}/ai", "translation", "subtitleText")
    requests = []
    entered = threading.Event()
    release = threading.Event()

    def respond(request: httpx2.Request) -> httpx2.Response:
        requests.append(request.url.path)
        entered.set()
        assert release.wait(10)
        return httpx2.Response(503, json={"error": {"message": "Test outage"}})

    sdk = OpenAI(api_key=settings.api_key, base_url=settings.api_base_url, max_retries=0,
                 http_client=httpx2.Client(transport=httpx2.MockTransport(respond)))
    monkeypatch.setattr(IAIGateway, "_client", lambda *_args, **_kwargs: sdk)
    app.dependency_overrides[get_gateway] = lambda: IAIGateway(settings)
    response = client.post(f"/api/projects/{project['id']}/jobs",
                           json={"type": "translate", "params": {"target": "en"}})
    assert response.status_code == 202
    job = f"/api/jobs/{response.json()['jobId']}"
    try:
        assert entered.wait(10)
        assert client.post(f"{job}/pause").status_code == 200
    finally:
        release.set()
    wait_for_job(client, job, "paused")
    assert requests == ["/v1/chat/completions"]
