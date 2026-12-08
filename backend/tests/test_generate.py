import time

import pytest
from fastapi.testclient import TestClient

from app.gateway import GatewayError
from app.jobs import JobRunner, get_runner
from app.main import app
from tests import media_fixtures as media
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


def test_cues_have_increasing_times_and_ids_that_are_never_reused(client, gateway, tmp_path):
    gateway.transcript = segments(
        (2.0, 3.0, "third"), (0.0, 1.5, "first"), (1.0, 2.0, "overlapping"), (3.0, 3.0, "instant"), (3.5, 4.0, "  ")
    )
    project = new_project(client, tmp_path)

    _, once = generate(client, project)
    _, twice = generate(client, project)

    assert [c["text"] for c in once["cues"]] == ["first", "overlapping", "third", "instant"]
    times = [t for c in once["cues"] for t in (c["start"], c["end"])]
    assert times == sorted(times)
    assert all(c["start"] < c["end"] for c in once["cues"])
    ids = [c["id"] for c in once["cues"] + twice["cues"]]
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
    assert client.delete(f"/api/projects/{project['id']}").status_code == 409

    gateway.release.set()
    assert finish(client, job_id)["status"] == "done"


def test_a_job_cut_off_by_a_restart_is_reported_as_failed(client, gateway, tmp_path):
    project = new_project(client, tmp_path)
    gateway.release.clear()
    job_id = start(client, project).json()["jobId"]
    restarted = JobRunner()
    app.dependency_overrides[get_runner] = lambda: restarted

    job = client.get(f"/api/jobs/{job_id}").json()

    assert job["status"] == "failed"
    assert "start it again" in job["error"]
    gateway.release.set()


def test_a_gateway_failure_fails_the_job_with_its_reason(client, gateway, tmp_path):
    gateway.error = GatewayError("The iAI gateway rejected the API key")

    job, project = generate(client, new_project(client, tmp_path))

    assert (job["status"], job["step"]) == ("failed", "transcribe")
    assert job["error"] == "The iAI gateway rejected the API key"
    assert "cues" not in project


def test_no_speech_finishes_with_zero_cues(client, tmp_path):
    job, project = generate(client, new_project(client, tmp_path))

    assert (job["status"], job["message"], project["cues"]) == ("done", "No speech detected", [])


def test_generate_is_refused_without_an_audio_track(client, tmp_path):
    project = upload(client, media.no_audio(tmp_path / "mute.mp4")).json()

    response = start(client, project)

    assert response.status_code == 422
    assert "no audio track" in response.json()["detail"]


def test_unknown_jobs_and_projects_are_not_found(client):
    assert client.get("/api/jobs/j_nothing").status_code == 404
    assert start(client, {"id": "p_20260101_deadbeef"}).status_code == 404
