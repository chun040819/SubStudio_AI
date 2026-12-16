"""Preview and render synchronized cuts (p1-expansion #33)."""

import hashlib
import json
import subprocess
from array import array
from pathlib import Path

import pytest

from app import media, render, timeline
from app.config import FONTS_DIR
from app.projects import ProjectStore
from tests import media_fixtures as fixtures
from tests.project_api import update_project
from tests.test_generate import finish, upload
from tests.test_render import needs_libass, probe
from tests.test_timeline import apply, micros

US = 1_000_000


def edl(duration: float = 60, *cuts):
    return timeline.Timeline(duration, [{"start": a, "end": b} for a, b in cuts])


def project_of(duration, *cuts, cues=()):
    return {
        "video": {"durationSec": duration, "hasAudio": True}, "cues": list(cues),
        "cutIntervals": [{"start": a, "end": b} for a, b in cuts],
    }


def test_merged_cuts_leave_the_documented_retained_intervals_with_their_joins():
    # 10-15, 12-18 and 18-20 s merge into one 10-20 s cut: 50 s remain.
    timeline_ = edl(60, (10, 15), (12, 18), (18, 20))

    assert timeline_.retained() == [((0, 10 * US), False, True), ((20 * US, 60 * US), True, False)]
    assert timeline_.preview_us == 50 * US


def test_a_cut_at_either_end_of_the_video_is_not_a_join():
    timeline_ = edl(60, (0, 5), (20, 25), (55, 60))

    assert [(item[1], item[2]) for item in timeline_.retained()] == [(False, True), (True, False)]
    assert [join["fromSourceUs"] for join in timeline_.joins()] == [20 * US]


def test_each_join_loops_two_seconds_either_side_in_preview_time_clamped_to_the_edit():
    joins = edl(60, (1, 4), (20, 30)).joins()

    assert [(j["previewUs"], j["loop"]) for j in joins] == [
        (1 * US, {"startUs": 0, "endUs": 3 * US}),
        (17 * US, {"startUs": 15 * US, "endUs": 19 * US}),
    ]
    assert [j["index"] for j in joins] == [0, 1]


def test_a_review_window_keeps_only_real_joins_as_fade_points():
    timeline_ = edl(60, (10, 20))

    window = timeline_.retained((8 * US, 12 * US))

    # Preview 8-10 s is source 8-10 s, then source 20-22 s; the window's own edges are no join.
    assert window == [((8 * US, 10 * US), False, True), ((20 * US, 22 * US), True, False)]
    assert timeline_.retained((12 * US, 14 * US)) == [((22 * US, 24 * US), False, False)]


def graph(retained, fade_us=10_000, *, audio=True):
    return media.edit_graph(retained, subtitles=None, has_audio=audio, fade_us=fade_us, scale=None)


def stretches(timeline_):
    return [media.Retained(a, b, before, after) for (a, b), before, after in timeline_.retained()]


def test_the_graph_fades_audio_only_beside_a_join_and_never_changes_stretch_lengths():
    filters = graph(stretches(edl(60, (10, 20))))

    assert "atrim=start=0.000000:end=10.000000,asetpts=PTS-STARTPTS,afade=t=out:st=9.990000:d=0.010000[A0]" in filters
    assert "atrim=start=20.000000:end=60.000000,asetpts=PTS-STARTPTS,afade=t=in:st=0:d=0.010000[A1]" in filters
    assert "trim=start=0.000000:end=10.000000,setpts=PTS-STARTPTS" in filters
    assert filters.endswith("concat=n=2:v=1:a=1[v][a]")


def test_fades_off_and_silent_sources_leave_the_graph_without_fades_or_audio():
    assert "afade" not in graph(stretches(edl(60, (10, 20))), fade_us=0)
    silent = graph(stretches(edl(60, (10, 20))), audio=False)
    assert "atrim" not in silent and silent.endswith("concat=n=2:v=1:a=0[v]")


def test_a_fade_never_exceeds_half_of_a_short_stretch():
    filters = graph([media.Retained(0, 8_000, False, True), media.Retained(20 * US, 21 * US, True, False)])

    assert "afade=t=out:st=0.004000:d=0.004000" in filters


def test_one_retained_stretch_needs_no_split():
    filters = graph(stretches(edl(60, (30, 60))))

    assert "split" not in filters and filters.endswith("concat=n=1:v=1:a=1[v][a]")


def hash_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def decode(path: Path) -> array:
    command = [fixtures.FFMPEG, "-v", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", "16000", "pipe:1"]
    samples = array("h")
    samples.frombytes(subprocess.run(command, check=True, capture_output=True).stdout)
    return samples


def render_cut(source, target, cuts, **options):
    timeline_ = edl(float(probe(source)["format"]["duration"]), *cuts)
    media.render_edit(
        fixtures.FFMPEG, source, None, FONTS_DIR, target, stretches(timeline_), timeline_.preview_us / US, lambda _: None,
        has_audio=True, **options,
    )
    return timeline_


def test_rendering_decodes_to_the_edited_duration_and_leaves_the_source_unchanged(tmp_path):
    source = fixtures.tones(tmp_path / "tones.mp4", (2, 0.5), (1, 0.5), (2, 0.5), (1, 0.5))
    before = hash_of(source)

    timeline_ = render_cut(source, tmp_path / "edit.mp4", [(2, 3)], fade_us=10_000)
    again = render_cut(source, tmp_path / "again.mp4", [(2, 3), (4, 5)], fade_us=10_000)

    for name, expected in (("edit.mp4", timeline_), ("again.mp4", again)):
        data = probe(tmp_path / name)
        video = next(s for s in data["streams"] if s["codec_type"] == "video")
        assert abs(float(data["format"]["duration"]) - expected.preview_us / US) < 0.25
        assert (video["codec_name"], video["width"], video["height"]) == ("h264", *fixtures.LANDSCAPE)
    assert hash_of(source) == before


def test_audio_fades_soften_the_join_without_changing_the_duration(tmp_path):
    source = fixtures.tones(tmp_path / "tones.mp4", (3, 0.8), (3, 0.8))
    render_cut(source, tmp_path / "hard.mp4", [(2, 4)], fade_us=0)
    render_cut(source, tmp_path / "soft.mp4", [(2, 4)], fade_us=100_000)

    hard, soft = decode(tmp_path / "hard.mp4"), decode(tmp_path / "soft.mp4")
    join = 2 * 16000

    def loudest(samples, seconds):
        window = samples[join - int(seconds * 16000): join + int(seconds * 16000)]
        return max(max(window), -min(window))

    assert abs(len(hard) - len(soft)) < 16000 * 0.05
    # Fading to zero over 100 ms leaves the samples touching the join quiet.
    assert loudest(soft, 0.005) < loudest(hard, 0.005) * 0.5


def test_a_proxy_is_small_and_covers_only_its_window(tmp_path):
    source = fixtures.tones(tmp_path / "tones.mp4", (4, 0.5), (4, 0.5))
    timeline_ = edl(8, (2, 4))
    window = (1 * US, 3 * US)
    kept = [media.Retained(a, b, before, after) for (a, b), before, after in timeline_.retained(window)]

    media.render_edit(
        fixtures.FFMPEG, source, None, FONTS_DIR, tmp_path / "proxy.mp4", kept, 2.0, lambda _: None,
        has_audio=True, fade_us=10_000, proxy=True,
    )

    data = probe(tmp_path / "proxy.mp4")
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    assert video["height"] == 360 or video["height"] <= fixtures.LANDSCAPE[1]
    assert abs(float(data["format"]["duration"]) - 2.0) < 0.25


CUE = {
    "id": "c1", "start": 20, "end": 24, "text": "alpha beta gamma delta", "translation": "甲乙丙丁",
    "words": [
        {"text": "alpha", "start": 20, "end": 21}, {"text": "beta", "start": 21, "end": 22},
        {"text": "gamma", "start": 22, "end": 23}, {"text": "delta", "start": 23, "end": 24},
    ],
}


def mark(start, end, effect="pop", timing=None):
    return {"range": {"start": start, "end": end}, "properties": {}, "effect": effect, "timing": timing}


def test_a_cue_split_by_a_cut_shows_each_surviving_stretch_with_its_own_emphasis_and_translation():
    project = project_of(60, (22, 23), cues=[CUE])
    karaoke = {"start": 23, "end": 24, "words": [{"from": 17, "to": 22, "start": 23, "end": 24}]}
    spans = {"c1": {"original": [mark(6, 10), mark(11, 16), mark(17, 22, "karaoke", karaoke)], "translation": [mark(0, 2)]}}

    view, shown = render.edit_view(project, spans, edl(60, (22, 23)))

    first, second = view["cues"]
    assert (first["id"], first["text"], first["start"], first["end"]) == ("c1#0", "alpha beta", 20, 22)
    assert (second["id"], second["text"], second["start"], second["end"]) == ("c1#1", "delta", 23, 24)
    # Source Time stays put, so the cue timing is exactly what the source says.
    assert first["translation"] == second["translation"] == "甲乙丙丁"
    assert [(s["range"]["start"], s["range"]["end"]) for s in shown["c1#0"]["original"]] == [(6, 10)]
    [kept] = shown["c1#1"]["original"]
    assert (kept["range"], kept["timing"]["words"][0]["from"], kept["timing"]["words"][0]["to"]) == (
        {"start": 0, "end": 5}, 0, 5,
    )
    assert shown["c1#0"]["translation"] == shown["c1#1"]["translation"] == [mark(0, 2)]


def test_cues_that_lose_nothing_are_untouched_and_fully_removed_cues_disappear():
    gone = {"id": "c2", "start": 30, "end": 32, "text": "bye"}
    project = project_of(60, (30, 33), cues=[CUE, gone])
    spans = {"c1": {"original": [mark(0, 5)]}}

    view, shown = render.edit_view(project, spans, edl(60, (30, 33)))

    assert [cue["id"] for cue in view["cues"]] == ["c1"]
    assert shown == {"c1": {"original": [mark(0, 5)]}}


def test_a_cue_with_untrustworthy_words_is_shown_whole_for_review():
    vague = {"id": "c3", "start": 20, "end": 24, "text": "no timing here"}
    project = project_of(60, (21, 22), cues=[vague])

    view, _ = render.edit_view(project, {}, edl(60, (21, 22)))

    assert [(cue["id"], cue["text"]) for cue in view["cues"]] == [("c3", "no timing here")]


def clean_url(project):
    return f"/api/projects/{project['id']}"


def test_joins_endpoint_lists_review_loops_and_follows_edits(client, tmp_path):
    project = upload(client, fixtures.long_video(tmp_path / "minute.mp4", 1)).json()
    url = clean_url(project)
    assert client.get(f"{url}/timeline/joins").json()["joins"] == []

    apply(client, url, "remove", [micros(10, 20)], timeBase="source")
    body = client.get(f"{url}/timeline/joins").json()

    assert body["previewDurationSec"] == 50
    assert [(j["previewUs"], j["fromSourceUs"], j["toSourceUs"]) for j in body["joins"]] == [(10 * US, 10 * US, 20 * US)]
    assert body["joins"][0]["loop"] == {"startUs": 8 * US, "endUs": 12 * US}


def test_the_proxy_refuses_an_uncut_video_and_a_window_outside_the_edit(client, tmp_path):
    project = upload(client, fixtures.long_video(tmp_path / "minute.mp4", 1)).json()
    url = clean_url(project)

    assert client.get(f"{url}/timeline/proxy").status_code == 422
    apply(client, url, "remove", [micros(10, 20)], timeBase="source")
    assert client.get(f"{url}/timeline/proxy", params={"startUs": 1}).status_code == 422
    if media.has_subtitles_filter(fixtures.FFMPEG):
        assert client.get(f"{url}/timeline/proxy", params={"startUs": 40 * US, "endUs": 60 * US}).status_code == 422


@pytest.mark.parametrize("fade", [{}, {"audioFades": False}, {"audioFadeMs": 30}])
@needs_libass
def test_render_job_exports_the_edit_with_captions_at_the_proxy_intervals(client, settings, tmp_path, fade):
    source = fixtures.tones(tmp_path / "tones.mp4", (3, 0.5), (3, 0.5), (3, 0.5))
    project = upload(client, source).json()
    url = clean_url(project)
    update_project(client, url, json={"cues": [{"start": 0.5, "end": 2.5, "text": "first"}, {"start": 6, "end": 8, "text": "last"}]})
    apply(client, url, "remove", [micros(3, 6)], timeBase="source")
    before = hash_of(source)

    job = client.post(f"{url}/jobs", json={"type": "render", "params": fade}).json()
    assert finish(client, job["jobId"])["status"] == "done"

    exported = client.get(f"{url}/render")
    path = tmp_path / "rendered.mp4"
    path.write_bytes(exported.content)
    assert abs(float(probe(path)["format"]["duration"]) - 6) < 0.3
    script = (ProjectStore(settings).folder(project["id"]) / "render.ass").read_text("utf-8")
    dialogue = [line for line in script.splitlines() if line.startswith("Dialogue")]
    assert [line.split(",")[1:3] for line in dialogue] == [["0:00:00.50", "0:00:02.50"], ["0:00:06.00", "0:00:08.00"]]
    assert hash_of(source) == before

    proxy = client.get(f"{url}/timeline/proxy", params={"startUs": 1 * US, "endUs": 5 * US})
    assert proxy.status_code == 200 and proxy.headers["x-preview-start-us"] == str(US)
    clip = tmp_path / "proxy.mp4"
    clip.write_bytes(proxy.content)
    assert abs(float(probe(clip)["format"]["duration"]) - 4) < 0.3


def test_render_options_default_to_ten_millisecond_fades_and_can_switch_them_off():
    assert render.RenderParams().fade_us == 10_000
    assert render.RenderParams(audioFades=False).fade_us == 0
    assert render.RenderParams(audioFadeMs=25).fade_us == 25_000
    with pytest.raises(ValueError):
        render.RenderParams(audioFadeMs=0)
