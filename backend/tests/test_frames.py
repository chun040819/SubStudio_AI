"""Time-linked key frames (p1-expansion #17)."""

import threading

import pytest

from app import frames
from tests.media_fixtures import slides
from tests.project_api import update_project
from tests.test_job_checkpoints import wait_for_job
from tests.test_projects import upload

# red 0–6 s, blue 6–12 s, red again 12–18 s.
SLIDES = (("red", 6), ("blue", 6), ("red", 6))


def project_with_slides(client, tmp_path, cues=()):
    project = upload(client, slides(tmp_path / "talk.mp4", *SLIDES)).json()
    url = f"/api/projects/{project['id']}"
    if cues:
        update_project(client, url, json={"cues": [{"start": a, "end": b, "text": t} for a, b, t in cues]})
    return url


def run(client, url, **params):
    reply = client.post(f"{url}/jobs", json={"type": "analyzeVisual", "params": params})
    assert reply.status_code == 202, reply.text
    return wait_for_job(client, f"/api/jobs/{reply.json()['jobId']}", "done")


def listed(client, url, **query):
    reply = client.get(f"{url}/frames", params=query)
    assert reply.status_code == 200, reply.text
    return reply.json()


def seconds(items):
    return [round(item["sourceUs"] / 1_000_000, 3) for item in items]


def test_samples_every_five_seconds_and_at_scene_changes(client, tmp_path):
    url = project_with_slides(client, tmp_path)
    run(client, url)

    items = listed(client, url)["items"]

    assert seconds(items) == [0, 5, 6, 10, 12, 15]
    by_time = {round(i["sourceUs"] / 1e6): i["reasons"] for i in items}
    assert by_time[5] == ["sample"] and by_time[6] == ["scene"] and by_time[12] == ["scene"]
    assert by_time[0] == ["sample"]


def test_repeated_slides_are_stored_once_and_keep_every_occurrence_time(client, tmp_path):
    url = project_with_slides(client, tmp_path)
    run(client, url)

    result = listed(client, url)
    first = {s["id"]: s for s in result["slides"]}
    assert len(first) == 2
    occurrences = sorted(seconds(s["occurrences"]) for s in result["slides"])
    assert occurrences == [[0, 5, 12, 15], [6, 10]]
    assert len({item["slideId"] for item in result["items"]}) == 2
    images = {client.get(item["imageUrl"]).content for item in result["items"]}
    assert len(images) == 2
    assert all(blob.startswith(b"\xff\xd8") for blob in images)


def test_supplemental_frames_surround_suspicious_cues(client, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[(8.5, 9, "suspicious")])
    cue_id = client.get(url).json()["cues"][0]["id"]
    run(client, url, cueIds=[cue_id])

    items = listed(client, url)["items"]

    extra = [i for i in items if "suspect" in i["reasons"]]
    assert seconds(extra) == [6.5, 8.5, 9, 11]
    assert all(i["cueIds"] == [cue_id] for i in extra)
    assert seconds(items) == [0, 5, 6, 6.5, 8.5, 9, 10, 11, 12, 15]


def test_configurable_interval_and_window(client, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[(8, 9, "x")])
    cue_id = client.get(url).json()["cues"][0]["id"]
    run(client, url, samplingIntervalUs=9_000_000, supplementalWindowUs=1_000_000, cueIds=[cue_id])

    assert seconds(listed(client, url)["items"]) == [0, 6, 7, 8, 9, 10, 12]


def test_range_query_is_half_open_and_links_to_source_playback(client, tmp_path):
    url = project_with_slides(client, tmp_path)
    run(client, url)

    items = listed(client, url, startUs=5_000_000, endUs=10_000_000)["items"]

    assert seconds(items) == [5, 6]
    assert items[0]["playback"] == {"url": f"{url}/video", "startUs": 5_000_000, "fragment": "t=5"}


def test_job_scope_limits_extraction(client, tmp_path):
    url = project_with_slides(client, tmp_path)
    run(client, url, startUs=4_000_000, endUs=11_000_000)

    assert seconds(listed(client, url)["items"]) == [4, 6, 9]


def test_rerunning_reuses_frames_instead_of_analysing_again(client, tmp_path, monkeypatch):
    url = project_with_slides(client, tmp_path)
    run(client, url)
    calls = []
    original = frames.signature
    monkeypatch.setattr(frames, "signature", lambda *a, **k: calls.append(a) or original(*a, **k))

    run(client, url)

    assert calls == []
    assert len(listed(client, url)["items"]) == 6


def test_resume_after_pause_analyses_each_frame_once(client, tmp_path, monkeypatch):
    url = project_with_slides(client, tmp_path)
    monkeypatch.setattr(frames, "BATCH", 2)
    seen, entered, release = [], threading.Event(), threading.Event()
    original = frames.signature

    def slow(ffmpeg, source, at):
        seen.append(at)
        if len(seen) == 3:
            entered.set()
            assert release.wait(10)
        return original(ffmpeg, source, at)

    monkeypatch.setattr(frames, "signature", slow)
    job = client.post(f"{url}/jobs", json={"type": "analyzeVisual", "params": {}}).json()["jobId"]
    assert entered.wait(10)
    assert client.post(f"/api/jobs/{job}/pause").status_code == 200
    release.set()
    wait_for_job(client, f"/api/jobs/{job}", "paused")

    assert client.post(f"/api/jobs/{job}/resume").status_code == 202
    wait_for_job(client, f"/api/jobs/{job}", "done")

    assert sorted(seen) == sorted(set(seen)) and len(seen) == 6
    assert seconds(listed(client, url)["items"]) == [0, 5, 6, 10, 12, 15]


def test_unknown_cue_and_bad_range_are_rejected(client, tmp_path):
    url = project_with_slides(client, tmp_path)
    for params in ({"cueIds": ["nope"]}, {"startUs": 5, "endUs": 5}, {"samplingIntervalUs": 1}):
        reply = client.post(f"{url}/jobs", json={"type": "analyzeVisual", "params": params})
        assert reply.status_code == 422, params
    assert client.get(f"{url}/frames", params={"startUs": 9, "endUs": 3}).status_code == 422


def test_frame_images_are_scoped_to_the_project(client, tmp_path):
    url = project_with_slides(client, tmp_path)
    run(client, url)
    other = upload(client, slides(tmp_path / "other.mp4", ("green", 2))).json()
    frame = listed(client, url)["items"][0]

    assert client.get(f"/api/projects/{other['id']}/frames/{frame['id']}/image").status_code == 404
