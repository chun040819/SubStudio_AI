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
