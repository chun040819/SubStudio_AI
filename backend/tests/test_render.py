import json
import subprocess
from pathlib import Path

import pytest

from app.media import has_subtitles_filter
from tests.legacy import legacy_project
from tests.project_api import update_project
from tests import media_fixtures as media
from tests.test_ass import CUES, ass, project_with
from tests.test_generate import finish, upload


needs_libass = pytest.mark.skipif(
    not has_subtitles_filter(media.FFMPEG), reason="this ffmpeg has no libass; run in the Docker test image"
)


def render(client, project, **params):
    response = client.post(f"/api/projects/{project['id']}/jobs", json={"type": "render", "params": params})
    assert response.status_code == 202, response.text
    return finish(client, response.json()["jobId"])


def probe(path: Path) -> dict:
    command = [media.FFPROBE, "-v", "error", "-of", "json", "-show_format", "-show_streams", str(path)]
    return json.loads(subprocess.run(command, check=True, capture_output=True, text=True).stdout)


def probe_bytes(tmp_path: Path, content: bytes) -> dict:
    path = tmp_path / "rendered.mp4"
    path.write_bytes(content)
    return probe(path)


@needs_libass
@pytest.mark.parametrize("size", [media.LANDSCAPE, media.PORTRAIT])
def test_render_burns_subtitles_into_an_mp4_at_the_source_resolution(client, tmp_path, size):
    source = media.speech(tmp_path / "talk.mp4", size)
    project = upload(client, source).json()
    update_project(client, f"/api/projects/{project['id']}", json={"cues": CUES, "displayMode": "bilingual"})

    job = render(client, project)

    assert (job["type"], job["status"], job["error"], job["progress"]) == ("render", "done", None, 1)
    response = client.get(f"/api/projects/{project['id']}/render")
    assert response.status_code == 200
    assert response.headers["content-type"] == "video/mp4"
    assert 'filename="talk.bi.mp4"' in response.headers["content-disposition"]
    data = probe_bytes(tmp_path, response.content)
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    audio = next(s for s in data["streams"] if s["codec_type"] == "audio")
    assert (video["codec_name"], video["pix_fmt"], video["width"], video["height"]) == ("h264", "yuv420p", *size)
    assert audio["codec_name"] == "aac"
    expected = float(probe(source)["format"]["duration"])
    assert abs(float(data["format"]["duration"]) - expected) < 0.2


@needs_libass
def test_render_without_audio_still_makes_a_video(client, settings, tmp_path):
    project = legacy_project(settings, tmp_path, cues=False)
    url = f"/api/projects/{project['id']}"
    assert client.post(f"{url}/open").status_code == 200
    assert update_project(client, url, json={"cues": CUES}).status_code == 200

    job = render(client, project, displayMode="translation")

    assert job["status"] == "done", job["error"]
    response = client.get(f"/api/projects/{project['id']}/render")
    assert response.status_code == 200
    assert 'filename="Legacy%201.mp4"' in response.headers["content-disposition"]
    assert [s["codec_type"] for s in probe_bytes(tmp_path, response.content)["streams"]] == ["video"]


@needs_libass
def test_burn_in_uses_exactly_the_downloadable_ass(client, tmp_path, settings):
    project = project_with(client, tmp_path, CUES)

    render(client, project, displayMode="bilingual")

    used = settings.data_dir / "projects" / project["id"] / "render.ass"
    assert used.read_text("utf-8") == ass(client, project, "bilingual").text


@needs_libass
def test_second_render_replaces_the_download_and_removes_the_previous_file(client, tmp_path, settings):
    project = project_with(client, tmp_path, CUES)
    path = f"/api/projects/{project['id']}"
    assert render(client, project, displayMode="original")["status"] == "done"
    previous = client.get(path).json()["render"]["file"]

    assert render(client, project, displayMode="bilingual")["status"] == "done"
    latest = client.get(path).json()["render"]["file"]
    folder = settings.data_dir / "projects" / project["id"]
    assert previous != latest
    assert not (folder / previous).exists()
    assert client.get(f"{path}/render").content == (folder / latest).read_bytes()


@needs_libass
def test_render_follows_the_saved_display_mode_when_none_is_given(client, tmp_path, settings):
    project = project_with(client, tmp_path, CUES)
    update_project(client, f"/api/projects/{project['id']}", json={"displayMode": "translation"})

    render(client, project)

    used = settings.data_dir / "projects" / project["id"] / "render.ass"
    assert used.read_text("utf-8") == ass(client, project, "translation").text


def test_no_rendered_video_until_a_render_finishes(client, tmp_path):
    project = project_with(client, tmp_path, CUES)

    response = client.get(f"/api/projects/{project['id']}/render")

    assert response.status_code == 404
    assert "Render" in response.json()["detail"]


def test_ffmpeg_without_the_subtitles_filter_is_refused_with_a_clear_message(client, tmp_path, settings):
    project = project_with(client, tmp_path, CUES)
    fake = tmp_path / "ffmpeg"
    fake.write_text("#!/bin/sh\necho 'Filters:'\necho ' ... scale             V->V       Scale the input video size.'\n")
    fake.chmod(0o755)
    object.__setattr__(settings, "ffmpeg_bin", str(fake))

    response = client.post(f"/api/projects/{project['id']}/jobs", json={"type": "render", "params": {}})

    assert response.status_code == 503
    assert "libass" in response.json()["detail"]
    assert "ffmpeg-full" in response.json()["detail"]


def test_precise_preview_rejects_invalid_time_and_unavailable_libass(client, tmp_path, settings):
    project = project_with(client, tmp_path, CUES)
    url = f"/api/projects/{project['id']}/precise-preview"
    assert client.get(url, params={"at": -1}).status_code == 422
    assert client.get(url, params={"at": 999}).status_code == 422

    fake = tmp_path / "ffmpeg-no-libass"
    fake.write_text("#!/bin/sh\necho Filters:\n")
    fake.chmod(0o755)
    object.__setattr__(settings, "ffmpeg_bin", str(fake))
    response = client.get(url, params={"at": 0})
    assert response.status_code == 503
    assert "libass" in response.json()["detail"]


def decode_frames(path: Path, start: float = 0, size: tuple[int, int] = media.LANDSCAPE) -> list[bytes]:
    data = subprocess.run(
        [media.FFMPEG, "-v", "error", "-ss", str(start), "-i", str(path),
         "-map", "0:v:0", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"],
        check=True, capture_output=True,
    ).stdout
    frame_bytes = size[0] * size[1] * 3
    assert len(data) % frame_bytes == 0
    return [data[i:i + frame_bytes] for i in range(0, len(data), frame_bytes)]


def lit_pixels(frame: bytes) -> set[int]:
    return {i // 3 for i in range(0, len(frame), 3) if max(frame[i:i + 3]) > 110}


@needs_libass
@pytest.mark.parametrize("effect", ["none", "fade", "pop", "colorReveal", "karaoke"])
def test_precise_preview_matches_decoded_bilingual_export(client, gateway, tmp_path, settings, effect):
    from tests.test_bilingual_highlights import link
    from tests.test_semantics import analyse, reply, span

    source = media.slides(tmp_path / "sample.mp4", ("black", 8))
    project = upload(client, source).json()
    url = f"/api/projects/{project['id']}"
    style = {**project["style"], "order": "translationFirst"}
    saved = update_project(client, url, json={
        "cues": [{"start": 1.5, "end": 3, "text": "推論 速度", "translation": "Inference speed"}],
        "style": style, "displayMode": "bilingual",
    })
    assert saved.status_code == 200, saved.text
    cue = saved.json()["cues"][0]["id"]
    gateway.llm_script = [reply(**{cue: ("Highlight", 80, [span("推論 速度")])})]
    analyse(client, url)
    link(client, url, gateway, cue, {"推論 速度": "Inference speed"})
    gateway.align_reply = {"words": [
        {"word": "推論", "start": 0.2, "end": 0.45, "confidence": 0.95},
        {"word": "速度", "start": 0.6, "end": 1.0, "confidence": 0.95},
    ]}
    revision = client.get(url).headers["ETag"]
    assert client.post(f"{url}/cues/{cue}/alignment", headers={"If-Match": revision}, json={}).status_code == 200

    options = {"semanticStyle": "business", "effect": effect}
    plan = client.get(f"{url}/caption-spans", params=options).json()[cue]
    assert plan["original"][0]["effect"] == effect
    translation_effect = "none" if effect in {"karaoke", "colorReveal"} else effect
    assert plan["translation"][0]["effect"] == translation_effect
    calls = len(gateway.llm_requests)
    clip = client.get(f"{url}/precise-preview", params={"at": 3.2, **options})
    assert clip.status_code == 200, clip.text[:500] if not clip.is_success else ""
    assert float(clip.headers["X-Preview-Start"]) == 1.2
    assert client.get(f"{url}/render").status_code == 404
    preview_path = tmp_path / "preview.mp4"
    preview_path.write_bytes(clip.content)

    job = render(client, project, **options)
    assert job["status"] == "done", job["error"]
    export = client.get(f"{url}/render")
    export_path = tmp_path / "export.mp4"
    export_path.write_bytes(export.content)
    ass_response = client.get(f"{url}/export/ass", params={"mode": "bilingual", **options})
    script = (settings.data_dir / "projects" / project["id"] / "render.ass").read_text()
    assert script == ass_response.text
    assert len(gateway.llm_requests) == calls

    preview_frames = decode_frames(preview_path)
    export_frames = decode_frames(export_path, start=1.2)
    # 10 fps: 0.1 s/frame. Compare onset, entry peak, speech progress and exit.
    for index in (2, 3, 4, 5, 7, 10, 13, 17, 18):
        reference, actual = export_frames[index], preview_frames[index]
        assert sum(abs(a - b) for a, b in zip(reference, actual)) / len(reference) < 1
        mask, expected = lit_pixels(actual), lit_pixels(reference)
        assert len(mask ^ expected) <= max(8, len(expected) * 0.15)
        if mask:
            width, height = media.LANDSCAPE
            assert all(0 < pixel % width < width - 1 and 0 < pixel // width < height - 1 for pixel in mask)
    assert not lit_pixels(preview_frames[2])
    assert lit_pixels(preview_frames[10])
    assert not lit_pixels(preview_frames[18])
    assert (len(preview_frames), len(export_frames)) == (60, 68)
    if effect in {"fade", "pop"}:
        assert lit_pixels(preview_frames[4]) != lit_pixels(preview_frames[7])
    if effect in {"colorReveal", "karaoke"}:
        # Onset precedes the first word; by 2.5 s, both words have reached the emphasis color.
        assert sum(abs(a - b) for a, b in zip(preview_frames[4], preview_frames[13])) > 2000
    if effect == "karaoke":
        inside = client.get(f"{url}/precise-preview", params={"at": 3.9, **options})
        assert inside.status_code == 200 and float(inside.headers["X-Preview-Start"]) == 1.9
        preview_path.write_bytes(inside.content)
        actual, reference = decode_frames(preview_path)[0], export_frames[7]
        assert sum(abs(a - b) for a, b in zip(actual, reference)) / len(reference) < 1


@needs_libass
@pytest.mark.parametrize("preset", ["lecture", "shortform", "cinema"])
@pytest.mark.parametrize("semantic_style", ["minimal", "social", "educational", "business", "podcast"])
def test_unaligned_highlight_renders_statically_with_every_style(client, gateway, tmp_path, preset, semantic_style):
    from tests.test_semantics import analyse, reply, span

    source = tmp_path / "unaligned.mp4"
    size = (640, 360)
    media._ffmpeg(
        "-f", "lavfi", "-i", "color=black:size=640x360:rate=10:duration=2",
        "-f", "lavfi", "-i", "sine=duration=2", str(source),
    )
    project = upload(client, source).json()
    url = f"/api/projects/{project['id']}"
    style = client.get("/api/styles").json()["presets"][preset]
    saved = update_project(client, url, json={
        "style": style,
        "cues": [{"start": 0.5, "end": 1.6, "text": "推論速度", "translation": "Inference speed"}],
    })
    assert saved.status_code == 200, saved.text
    cue = saved.json()["cues"][0]["id"]
    gateway.llm_script = [reply(**{cue: ("Highlight", 80, [span("推論速度")])})]
    analyse(client, url)

    options = {"semanticStyle": semantic_style, "displayMode": "bilingual", "effect": "karaoke"}
    plan = client.get(f"{url}/caption-spans", params=options).json()
    assert plan[cue]["original"][0]["effect"] == "none"
    clip = client.get(f"{url}/precise-preview", params={"at": 1, **options})
    assert clip.status_code == 200
    path = tmp_path / "preview.mp4"
    path.write_bytes(clip.content)
    frames = decode_frames(path, size=size)
    assert not lit_pixels(frames[4])
    early, late = lit_pixels(frames[6]), lit_pixels(frames[13])
    width, height = size
    palette = {
        "minimal": (255, 255, 255), "social": (255, 224, 102), "educational": (125, 211, 252),
        "business": (134, 239, 172), "podcast": (245, 230, 200),
    }

    def rows_near(color):
        return [
            pixel // width for pixel in early
            if all(abs(actual - target) < 45 for actual, target in zip(frames[6][pixel * 3:pixel * 3 + 3], color))
        ]

    translated = tuple(bytes.fromhex(style["translation"]["color"][1:]))
    original_rows, translated_rows = rows_near(palette[semantic_style]), rows_near(translated)
    assert original_rows and translated_rows
    if palette[semantic_style] != translated:
        assert min(original_rows) < max(translated_rows)
    assert all(0 < pixel % width < width - 1 and 0 < pixel // width < height - 1 for pixel in early)
    assert len(early) > 10
    assert len(early ^ late) <= max(6, len(early) * 0.1)
    assert not lit_pixels(frames[16])

def test_export_keeps_reordered_translation_and_locked_motion(client, gateway, tmp_path):
    import re

    from tests.test_bilingual_highlights import link, setup

    url, first, _ = setup(client, gateway, tmp_path)
    link(client, url, gateway, first, {"推論速度": "inference speed", "三倍": "three times"})
    project = client.get(url)
    cue = project.json()["cues"][0]
    start = cue["text"].index("LoRA")
    response = client.post(f"{url}/cues/{first}/highlights", headers={"If-Match": project.headers["ETag"]}, json={
        "start": start, "end": start + 4, "text": cue["text"], "properties": {"motion": "pop"},
    })
    assert response.status_code == 201, response.text

    options = {"displayMode": "bilingual", "effect": "fade"}
    rows = client.get(f"{url}/caption-spans", params=options).json()[first]
    assert [span["effect"] for span in rows["original"]] == ["fade", "fade", "pop"]
    ranges = [span["range"]["start"] for span in rows["translation"]]
    assert len(ranges) == 2 and ranges == sorted(ranges)

    exported = client.get(f"{url}/export/ass", params={"mode": "bilingual", "effect": "fade"})
    dialogue = next(line for line in exported.text.splitlines() if line.startswith("Dialogue:"))
    text = re.sub(r"\{[^}]*\}", "", dialogue.split(",", 9)[-1])
    assert text.split(r"\N") == [cue["text"], cue["translation"]]

@needs_libass
def test_preview_and_failed_rerender_leave_previous_mp4_and_source_unchanged(client, tmp_path, monkeypatch):
    from app import media as encoder

    project = project_with(client, tmp_path, CUES)
    assert render(client, project)["status"] == "done"
    url = f"/api/projects/{project['id']}"
    completed = client.get(f"{url}/render").content
    source = client.get(f"{url}/video").content
    preview = client.get(f"{url}/precise-preview", params={"at": 1, "displayMode": "bilingual"})
    assert preview.status_code == 200
    assert client.get(f"{url}/render").content == completed

    def fail(*args, **kwargs):
        raise encoder.MediaError("Encoder stopped")

    monkeypatch.setattr(encoder, "burn_in", fail)
    assert render(client, project, displayMode="bilingual")["status"] == "failed"
    assert client.get(f"{url}/render").content == completed
    assert client.get(f"{url}/video").content == source
