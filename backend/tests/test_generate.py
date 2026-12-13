import time

import httpx2
import pytest
from fastapi.testclient import TestClient

from app.gateway import GatewayError
from tests.project_api import mock_ai_provider, set_ai_grant, update_project
from tests import media_fixtures as media
from tests.legacy import legacy_project
from tests.test_projects import upload


def segments(*items: tuple[float, float, str], language: str = "en") -> dict:
    return {"language": language, "segments": [{"start": s, "end": e, "text": t} for s, e, t in items]}


def new_project(client: TestClient, tmp_path) -> dict:
    # Unbroken sound: one Chunk, and no pause for Cue edges to snap to.
    return upload(client, media.tones(tmp_path / "talk.mp4", (6, 0.5))).json()


def start(client: TestClient, project: dict, language: str = "auto"):
    return client.post(
        f"/api/projects/{project['id']}/jobs",
        json={"type": "generate", "params": {"language": language}},
    )


def retry(client: TestClient, job_id: str):
    return client.post(f"/api/jobs/{job_id}/retry")


def finish(client: TestClient, job_id: str) -> dict:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] != "running":
            return job
        time.sleep(0.02)
    raise AssertionError("Job did not finish")


def generate(client: TestClient, project: dict, language: str = "auto") -> tuple[dict, dict]:
    """Run Generate to the end; return the Job and the saved Project."""
    response = start(client, project, language)
    assert response.status_code == 202, response.text
    job = finish(client, response.json()["jobId"])
    return job, client.get(f"/api/projects/{project['id']}").json()


def test_generating_saves_cues_and_finishes_the_job(client, gateway, tmp_path):
    gateway.transcript = segments((0.0, 1.2, " Hello,"), (1.2, 2.5, " this is a test. "))

    job, project = generate(client, new_project(client, tmp_path))

    assert (job["status"], job["progress"], job["error"]) == ("done", 1, None)
    assert [(c["start"], c["end"], c["text"]) for c in project["cues"]] == [
        (0.0, 1.2, "Hello,"),
        (1.2, 2.5, "this is a test."),
    ]
    assert all(c["translation"] is None for c in project["cues"])
    assert project["sourceLang"] == "en"
    assert project["lastJob"] == job


@pytest.mark.parametrize(
    "chosen, reported",
    [("zh", "zh"), ("auto", "chinese"), ("auto", None)],
    ids=["chosen", "detected-by-name", "not-reported"],
)
def test_simplified_chinese_becomes_taiwan_traditional(client, gateway, tmp_path, chosen, reported):
    gateway.transcript = segments((0, 2, "今天我们介绍软件和网络"), language=reported)

    _, project = generate(client, new_project(client, tmp_path), chosen)

    assert project["cues"][0]["text"] == "今天我們介紹軟體和網路"
    assert project["sourceLang"] == "zh"


def test_japanese_kanji_are_left_alone(client, gateway, tmp_path):
    gateway.transcript = segments((0, 2, "会社の国"), language="japanese")

    _, project = generate(client, new_project(client, tmp_path))

    assert project["cues"][0]["text"] == "会社の国"


def test_cues_have_increasing_times_and_new_runs_have_independent_ids(client, gateway, tmp_path):
    gateway.transcript = segments(
        (2.0, 3.0, "third"), (0.0, 1.5, "first"), (1.0, 2.0, "overlapping"), (3.0, 3.0, "instant"), (3.5, 4.0, "  ")
    )
    project = new_project(client, tmp_path)

    _, once = generate(client, project)
    _, twice = generate(client, project)

    assert [c["text"] for c in once["cues"]] == ["first overlapping", "third instant"]
    times = [t for c in once["cues"] for t in (c["start"], c["end"])]
    assert times == sorted(times)
    assert all(c["start"] < c["end"] for c in once["cues"])
    assert twice["cues"] == once["cues"]
    path = f"/api/projects/{project['id']}/runs"
    runs = client.get(path).json()["runs"]
    groups = client.get(f"{path}/{runs[-1]['id']}/diff", params={"revisionId": twice["revisionId"]}).json()["groups"]
    ids = [c["id"] for c in once["cues"]] + [c["id"] for group in groups for c in group["after"]]
    assert len(set(ids)) == len(ids)


@pytest.mark.parametrize("chosen, sent", [("auto", None), ("ko", "ko")])
def test_the_chosen_language_is_passed_to_asr(client, gateway, tmp_path, chosen, sent):
    generate(client, new_project(client, tmp_path), chosen)

    assert gateway.languages == [sent]


def test_a_running_job_reports_its_step_and_blocks_other_jobs_and_deletion(client, gateway, tmp_path):
    project = new_project(client, tmp_path)
    gateway.release.clear()
    job_id = start(client, project).json()["jobId"]
    deadline = time.monotonic() + 15
    while client.get(f"/api/jobs/{job_id}").json()["step"] != "transcribe":
        assert time.monotonic() < deadline
        time.sleep(0.02)

    job = client.get(f"/api/jobs/{job_id}").json()
    assert (job["status"], job["message"]) == ("running", "Transcribing speech")
    assert job["progress"] == 0
    assert start(client, project).status_code == 409
    assert retry(client, job_id).status_code == 409
    assert client.delete(f"/api/projects/{project['id']}").status_code == 409

    gateway.release.set()
    assert finish(client, job_id)["status"] == "done"


@pytest.mark.parametrize(
    "http_status, reason, attempts",
    [(401, "rejected the API key", 1), (None, "check the network", 3), (503, "HTTP 503", 3)],
    ids=["wrong-key", "network-failure", "gateway-5xx"],
)
def test_a_gateway_failure_fails_the_job_with_its_reason(
    client, settings, tmp_path, monkeypatch, http_status, reason, attempts,
):
    requests = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        requests.append(request.url.path)
        if http_status is None:
            raise httpx2.ConnectError("test network failure", request=request)
        return httpx2.Response(http_status, json={"error": {"message": "test gateway failure"}})

    mock_ai_provider(settings, monkeypatch, respond)
    project = new_project(client, tmp_path)
    path = f"/api/projects/{project['id']}/ai"
    set_ai_grant(client, path, "asr", "audio")
    job, project = generate(client, project)

    assert (job["status"], job["step"]) == ("failed", "transcribe")
    assert reason in job["error"]
    assert requests == ["/v1/audio/transcriptions"] * attempts
    assert "cues" not in project


def test_no_speech_finishes_with_zero_cues(client, tmp_path):
    job, project = generate(client, new_project(client, tmp_path))

    assert (job["status"], job["message"], project["cues"]) == ("done", "No speech detected", [])


def test_generate_is_refused_without_an_audio_track(client, settings, tmp_path):
    project = legacy_project(settings, tmp_path)

    response = start(client, project)

    assert response.status_code == 422
    assert "no audio track" in response.json()["detail"]
    assert client.post(f"/api/projects/{project['id']}/open").status_code == 200
    manual = {"start": 0, "end": 1, "text": "Manual Cue"}
    saved = update_project(client, f"/api/projects/{project['id']}", json={"cues": [manual]})
    assert saved.status_code == 200
    assert saved.json()["cues"][0]["text"] == manual["text"]


def test_unknown_jobs_and_projects_are_not_found(client):
    assert client.get("/api/jobs/j_nothing").status_code == 404
    assert retry(client, "j_nothing").status_code == 404
    assert start(client, {"id": "p_20260101_deadbeef"}).status_code == 404


def test_retry_preserves_saved_cues_when_only_translation_failed(client, gateway, tmp_path):
    project = new_project(client, tmp_path)
    gateway.transcript = segments((1, 3, "Hello."))
    gateway.llm_script = [GatewayError("The iAI gateway returned HTTP 503")]
    path = f"/api/projects/{project['id']}"
    response = client.post(f"{path}/jobs", json={"type": "generate", "params": {"target": "ja"}})
    job_id = response.json()["jobId"]
    job = finish(client, job_id)
    assert (job["status"], job["step"]) == ("failed", "translate")
    cue = client.get(path).json()["cues"][0]

    response = retry(client, job_id)
    assert response.status_code == 202
    assert response.json()["jobId"] == job_id
    assert finish(client, job_id)["status"] == "done"
    saved = client.get(path).json()["cues"]
    assert [{k: v for k, v in c.items() if k != "analysis"} for c in saved] == [{**cue, "translation": "ja:Hello."}]
    assert "translation" in saved[0]["analysis"]
    assert len(gateway.requests) == 1
    assert retry(client, job_id).status_code == 409
