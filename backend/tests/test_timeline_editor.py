"""Interactive timeline: waveform peaks and the impact of a proposed cut (p1-expansion #30)."""

from tests.media_fixtures import long_video, tones
from tests.project_api import update_project
from tests.test_cue_sync import cue, project_with
from tests.test_projects import upload
from tests.test_timeline import apply, micros, undo


def waveform(client, url, **params):
    return client.get(f"{url}/timeline/waveform", params=params)


def impact(client, url, action, ranges, **options):
    return client.post(f"{url}/timeline/impact", json={"action": action, "ranges": ranges, **options})


def test_waveform_peaks_follow_loudness(client, tmp_path):
    path = tones(tmp_path / "tones.mp4", (2, 0.8), (2, 0), (2, 0.8))
    url = f"/api/projects/{upload(client, path).json()['id']}"

    result = waveform(client, url, buckets=12)

    assert result.status_code == 200, result.text
    body = result.json()
    assert body["hasAudio"] and body["sourceDurationSec"] > 5.5
    peaks = body["peaks"]
    assert len(peaks) == 12 and all(0 <= peak <= 1 for peak in peaks)
    # 0.5 s slices: loud 0–2 s and 4–6 s, silent 2–4 s (edges blur by the encoder delay).
    assert min(peaks[:3]) > 0.5 and min(peaks[9:]) > 0.5
    assert max(peaks[5:7]) < 0.05


def test_waveform_buckets_are_bounded(client, tmp_path):
    url = f"/api/projects/{upload(client, long_video(tmp_path / 'minute.mp4', 1)).json()['id']}"
    assert len(waveform(client, url, buckets=10).json()["peaks"]) == 10
    assert waveform(client, url, buckets=0).status_code == 422
    assert waveform(client, url, buckets=100_000).status_code == 422


def test_waveform_is_decoded_once_per_source_file(client, settings, tmp_path, monkeypatch):
    import os
    import subprocess

    from app import media

    path = tones(tmp_path / "tones.mp4", (2, 0.8), (2, 0))
    project_id = upload(client, path).json()["id"]
    url = f"/api/projects/{project_id}"
    runs = []
    real_run = subprocess.run
    monkeypatch.setattr(media.subprocess, "run", lambda *a, **k: runs.append(a) or real_run(*a, **k))

    first = waveform(client, url, buckets=8).json()["peaks"]
    assert waveform(client, url, buckets=8).json()["peaks"] == first
    assert len(runs) == 1
    assert len(waveform(client, url, buckets=4).json()["peaks"]) == 4
    assert len(runs) == 2

    # A source replaced on disk is decoded again.
    source = next(item for item in (settings.data_dir / "projects" / project_id).iterdir() if item.suffix == ".mp4")
    stat = source.stat()
    os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
    assert waveform(client, url, buckets=8).json()["peaks"] == first
    assert len(runs) == 3


def test_impact_previews_a_range_across_a_join_without_changing_the_project(client, settings, tmp_path):
    url, project = project_with(client, settings, tmp_path, [
        cue("a", 8, 9, "before the join", "接合前"),
        cue("b", 16, 17, "after the join", "接合後"),
        cue("c", 40, 42, "untouched", "不受影響"),
    ])
    apply(client, url, "remove", [micros(10, 15)], timeBase="source")
    current = client.get(url).json()

    # Preview 8–12 spans the join at preview 10 and maps to source 8–10 plus 15–17.
    result = impact(client, url, "remove", [micros(8, 12)])

    assert result.status_code == 200, result.text
    body = result.json()
    assert body["sourceRangesUs"] == [[8_000_000, 10_000_000], [15_000_000, 17_000_000]]
    assert body["beforeDurationUs"] == 55_000_000
    assert body["afterDurationUs"] == 51_000_000
    assert body["cutIntervals"] == [{"start": 8.0, "end": 17.0}]
    assert {entry["cueId"]: entry["status"] for entry in body["cues"]} == {
        "a": "removed", "b": "removed", "c": "kept",  # c only moves in Preview Time
    }
    assert client.get(url).json() == current  # a preview never writes


def test_impact_in_source_time_reports_warnings_and_review(client, settings, tmp_path):
    url, _ = project_with(client, settings, tmp_path, [cue("a", 20, 24, "no word times", "沒有")])

    body = impact(client, url, "remove", [micros(21, 22)], timeBase="source").json()

    assert body["afterDurationUs"] == 59_000_000 and body["sourceRangesUs"] == [[21_000_000, 22_000_000]]
    assert [(entry["cueId"], entry["review"]) for entry in body["cues"]] == [("a", True)]
    assert "CUE_BOUNDARY" in body["warnings"] and "CUE_REVIEW_REQUIRED" in body["warnings"]


def test_impact_rejects_invalid_boundaries(client, tmp_path):
    project = upload(client, long_video(tmp_path / "minute.mp4", 1)).json()
    url = f"/api/projects/{project['id']}"

    for ranges in ([micros(5, 5)], [micros(50, 70)], [micros(0, 60)]):
        assert impact(client, url, "remove", ranges, timeBase="source").status_code == 422, ranges
    assert impact(client, url, "remove", [{"startUs": 9, "endUs": 4}]).status_code == 422
    assert impact(client, url, "explode", [micros(1, 2)]).status_code == 422
    assert client.get(f"{url}/timeline").json()["cutIntervals"] == []


def test_interactive_edit_commits_and_undo_restores_the_cut(client, tmp_path):
    project = upload(client, long_video(tmp_path / "minute.mp4", 1)).json()
    url = f"/api/projects/{project['id']}"
    update_project(client, url, json={"cues": [{"start": 30, "end": 31, "text": "x"}]})

    proposed = impact(client, url, "remove", [micros(10, 20)], timeBase="source").json()
    applied = apply(client, url, "remove", [micros(10, 20)], timeBase="source")

    assert applied["previewDurationSec"] == proposed["afterDurationUs"] / 1_000_000 == 50
    undo(client, url, client.get(url).json()["revisionId"])
    assert client.get(f"{url}/timeline").json()["previewDurationSec"] == 60
