import subprocess
import sys
import threading
import time

import pytest

from tests.project_api import update_project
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


def delayed_translation(client, gateway, tmp_path, monkeypatch):
    project = with_cues(client, tmp_path, count=90)
    path = f"/api/projects/{project['id']}"
    entered = threading.Event()
    release = threading.Event()
    complete = gateway.complete_json

    def respond(system, payload):
        if len(gateway.llm_requests) == 1:
            entered.set()
            assert release.wait(10)
        return complete(system, payload)

    monkeypatch.setattr(gateway, "complete_json", respond)
    response = client.post(f"{path}/jobs", json={"type": "translate", "params": {"target": "en"}})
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

    assert client.post(f"{job}/resume").status_code == 202
    wait_for_job(client, job, "done")
    assert [len(request["items"]) for request in gateway.llm_requests] == [40, 40, 10]
    assert all(cue["translation"] for cue in client.get(project).json()["cues"])


def test_cancel_suppresses_late_translation_and_keeps_the_global_slot_until_drained(
    client, gateway, tmp_path, monkeypatch,
):
    project, job, release = delayed_translation(client, gateway, tmp_path, monkeypatch)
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


@pytest.mark.parametrize("action", ["resume", "discard"])
def test_reopen_after_backend_exits_mid_batch(client, gateway, settings, tmp_path, action):
    before = with_cues(client, tmp_path, count=90)
    project = f"/api/projects/{before['id']}"
    drafts = f"{project}/drafts"
    draft = client.post(drafts, json={"name": "Cuts"}).json()["drafts"][0]
    cuts = [{"start": index / 10, "end": (index + 0.5) / 10} for index in range(30)]
    assert client.patch(f"{drafts}/{draft['id']}", json={"version": 1, "cutIntervals": cuts}).status_code == 200
    saved_drafts = client.get(drafts).json()

    # Exit a separate backend process during the second provider call, without
    # letting its worker run any failure handler or shutdown callback.
    worker = """
import os
import sys
import time
from pathlib import Path
from fastapi.testclient import TestClient
from app.config import Settings, get_settings
from app.gateway import get_gateway
from app.main import app
from tests.conftest import FakeGateway

class InterruptedGateway(FakeGateway):
    def complete_json(self, system, user):
        if self.llm_requests:
            os._exit(42)
        return super().complete_json(system, user)

settings = Settings("test-key", "http://gateway.invalid/v1", "Asr", "Furen-std",
                    "ffmpeg", "ffprobe", Path(sys.argv[1]))
app.dependency_overrides[get_settings] = lambda: settings
app.dependency_overrides[get_gateway] = InterruptedGateway
with TestClient(app) as client:
    response = client.post(f"{sys.argv[2]}/jobs", json={"type": "translate", "params": {"target": "en"}})
    assert response.status_code == 202, response.text
    time.sleep(10)
"""
    stopped = subprocess.run([sys.executable, "-c", worker, str(settings.data_dir), project],
                             capture_output=True, text=True, timeout=15)
    assert stopped.returncode == 42, stopped.stderr

    reopened = client.post(f"{project}/open").json()
    checkpoint = reopened["lastJob"]
    job = f"/api/jobs/{checkpoint['id']}"
    assert checkpoint["status"] == "interrupted"
    assert checkpoint["progress"] == 1 / 3
    assert not gateway.llm_requests
    assert all(cue["translation"] is None for cue in reopened["cues"])
    assert client.get(drafts).json() == saved_drafts
    assert client.post(f"{job}/retry").status_code == 409

    if action == "resume":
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
        assert client.get(drafts).json() == saved_drafts
        assert client.post(f"{job}/resume").status_code == 409


def test_resume_rejects_a_changed_project_revision(client, gateway, tmp_path, monkeypatch):
    project, job, release = delayed_translation(client, gateway, tmp_path, monkeypatch)
    try:
        assert client.post(f"{job}/pause").status_code == 200
    finally:
        release.set()
    wait_for_job(client, job, "paused")
    assert update_project(client, project, json={"cues": [{"start": 0, "end": 1, "text": "New text"}]}).status_code == 200
    assert client.post(f"{job}/resume").status_code == 409
    assert len(gateway.llm_requests) == 2
