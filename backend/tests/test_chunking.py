import json
from dataclasses import replace

import pytest

from app.config import get_settings
from app.gateway import GatewayError
from app.jobs import JobRunner, get_runner
from app.main import app
from tests import media_fixtures as media
from tests.test_generate import finish, generate, retry, segments, start
from tests.test_projects import upload

# 52 s with pauses at 20-22 and 40-42: Chunks of 21 s, 20 s and 11 s.
THREE_CHUNKS = ((20, 0.5), (2, 0), (18, 0.5), (2, 0), (10, 0.5))
# Seven 24 s Chunks (the first is 23 s).
SEVEN_CHUNKS = ((22, 0.5), *(((2, 0), (22, 0.5)) * 6))


def project_with(client, tmp_path, parts) -> dict:
    return upload(client, media.tones(tmp_path / "long.mp4", *parts)).json()


def times(project: dict) -> list[tuple[float, float, str]]:
    return [(c["start"], c["end"], c["text"]) for c in project["cues"]]


def test_chunks_are_cut_in_silences_and_their_times_are_merged(client, gateway, settings, tmp_path):
    gateway.by_length = {
        21: segments((5, 8, "one")),
        20: segments((6, 9, "two")),
        11: segments((4, 7, "three")),
    }

    job, project = generate(client, project_with(client, tmp_path, THREE_CHUNKS), "en")

    assert (job["status"], job["progress"]) == ("done", 1), job
    assert sorted(length for length, _ in gateway.requests) == [11, 20, 21]
    assert [text for _, _, text in times(project)] == ["one", "two", "three"]
    starts = [start for start, _, _ in times(project)]
    assert starts == pytest.approx([5, 27, 45], abs=0.1)
    folder = settings.data_dir / "projects" / project["id"]
    silences = json.loads((folder / "silences.json").read_text())
    assert [t for pause in silences for t in pause] == pytest.approx([20, 22, 40, 42], abs=0.1)


def test_without_a_silence_the_cut_falls_at_the_quietest_moment(client, gateway, tmp_path):
    parts = ((21, 0.5), (0.5, 0.05), (14.5, 0.5))

    generate(client, project_with(client, tmp_path, parts), "en")

    # Cut inside the dip at 21.0-21.5, not at the 25 s limit.
    assert sorted(length for length, _ in gateway.requests) == [15, 21]


def test_cue_edges_snap_to_where_speech_starts_and_stops(client, gateway, tmp_path):
    parts = ((3, 0), (4, 0.5), (3, 0), (4, 0.5), (3, 0))
    gateway.transcript = segments((2.0, 7.9, "early start, late end"), (11.2, 12.8, "late start, early end"))

    _, project = generate(client, project_with(client, tmp_path, parts), "en")

    assert [t for start, end, _ in times(project) for t in (start, end)] == pytest.approx(
        [3, 7, 10, 14], abs=0.1
    )


def test_an_edge_far_from_any_pause_is_left_alone(client, gateway, tmp_path):
    gateway.transcript = segments((0.4, 4, "first"), (4, 8, "second"))

    _, project = generate(client, project_with(client, tmp_path, ((12, 0.5),)), "en")

    assert times(project) == [(0.4, 4.0, "first"), (4.0, 8.0, "second")]


def test_a_blank_segment_does_not_take_the_pause_from_a_real_cue(client, gateway, tmp_path):
    parts = ((3, 0), (4, 0.5))
    gateway.transcript = segments((3.0, 3.5, "  "), (3.8, 6, "words"))

    _, project = generate(client, project_with(client, tmp_path, parts), "en")

    assert [start for start, _, _ in times(project)] == pytest.approx([3], abs=0.1)


def test_a_detected_language_outside_the_menu_is_locked_too(client, gateway, tmp_path):
    gateway.transcript = segments((1, 3, "bonjour"), language="french")

    generate(client, project_with(client, tmp_path, THREE_CHUNKS))

    assert [language for _, language in gateway.requests] == [None, "fr", "fr"]


def test_the_language_of_the_first_speech_chunk_is_locked_for_the_rest(client, gateway, tmp_path):
    # The first Chunk is silent, so detection starts at the second.
    parts = ((26, 0), (20, 0.5), (2, 0), (22, 0.5))
    gateway.transcript = segments((1, 3, "软件"), language="chinese")

    job, project = generate(client, project_with(client, tmp_path, parts))

    assert job["status"] == "done", job
    languages = [language for _, language in gateway.requests]
    assert languages[0] is None
    assert languages[1:] and set(languages[1:]) == {"zh"}
    assert project["sourceLang"] == "zh"
    assert {text for _, _, text in times(project)} == {"軟體"}


def test_a_silent_video_is_never_sent_to_asr(client, gateway, tmp_path):
    job, project = generate(client, project_with(client, tmp_path, ((30, 0),)))

    assert (job["status"], job["message"], project["cues"]) == ("done", "No speech detected", [])
    assert gateway.requests == []


def test_at_most_four_chunks_are_in_flight(client, gateway, tmp_path):
    gateway.delay = 0.5

    job, _ = generate(client, project_with(client, tmp_path, SEVEN_CHUNKS), "en")

    assert job["status"] == "done", job
    assert len(gateway.requests) == 7
    assert gateway.busiest == 4


def test_progress_follows_the_chunks_that_are_done(client, gateway, tmp_path):
    # The last Chunk keeps failing, so the Job stops with two of three done.
    gateway.failures = {11: [GatewayError("Gateway error", retryable=True)] * 4}
    gateway.delay = 0.1

    job, _ = generate(client, project_with(client, tmp_path, THREE_CHUNKS), "en")

    assert job["status"] == "failed"
    assert job["progress"] == pytest.approx(2 / 3)


def test_a_transient_failure_is_retried_three_times(client, gateway, tmp_path):
    gateway.failures = {6: [GatewayError("busy", retryable=True)] * 3}

    job, _ = generate(client, project_with(client, tmp_path, ((6, 0.5),)), "en")

    assert job["status"] == "done", job
    assert len(gateway.requests) == 4


def test_a_rejected_key_is_not_retried(client, gateway, tmp_path):
    gateway.error = GatewayError("The iAI gateway rejected the API key")

    job, _ = generate(client, project_with(client, tmp_path, ((6, 0.5),)), "en")

    assert job["status"] == "failed"
    assert len(gateway.requests) == 1


@pytest.mark.parametrize("language", ["auto", "en"])
def test_generating_again_after_a_failure_only_requests_unfinished_chunks(client, gateway, tmp_path, language):
    gateway.failures = {11: [GatewayError("Gateway error", retryable=True)] * 4}
    gateway.delay = 0.1
    project = project_with(client, tmp_path, THREE_CHUNKS)
    job, _ = generate(client, project, language)
    assert job["status"] == "failed"
    done = set(gateway.answered)
    gateway.requests.clear()

    assert finish(client, start(client, project, language).json()["jobId"])["status"] == "done"

    assert {length for length, _ in gateway.requests} == {21, 20, 11} - done
    assert 11 not in done


def test_retry_after_restart_skips_completed_steps_and_cached_chunks(client, gateway, settings, tmp_path):
    gateway.transcript = segments((1, 3, "Caption."))
    gateway.failures = {11: [GatewayError("The iAI gateway returned HTTP 503", retryable=True)] * 4}
    gateway.delay = 0.1
    project = project_with(client, tmp_path, THREE_CHUNKS)
    job, _ = generate(client, project, "en")
    assert (job["status"], job["step"]) == ("failed", "transcribe")
    assert set(gateway.answered) == {20, 21}
    gateway.requests.clear()

    # The saved plan must be enough: probing the extracted audio again would fail.
    restarted = JobRunner()
    app.dependency_overrides[get_runner] = lambda: restarted
    app.dependency_overrides[get_settings] = lambda: replace(settings, ffprobe_bin="/nowhere/ffprobe")
    response = retry(client, job["id"])
    assert response.status_code == 202
    assert response.json()["jobId"] == job["id"]
    assert finish(client, job["id"])["status"] == "done"
    assert gateway.requests == [(11, "en")]
    stored = client.get(f"/api/projects/{project['id']}").json()
    assert [cue["text"] for cue in stored["cues"]] == ["Caption."] * 3


def test_generating_again_after_success_transcribes_afresh(client, gateway, tmp_path):
    project = project_with(client, tmp_path, ((6, 0.5),))
    generate(client, project, "en")
    generate(client, project, "en")

    assert len(gateway.requests) == 2
