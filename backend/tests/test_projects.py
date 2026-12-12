import errno
import json
from dataclasses import replace
from io import BytesIO
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import media as backend_media
from app.projects import ProjectStore
from app.config import get_settings, load_settings
from app.main import app

from tests import media_fixtures as media
from tests.legacy import legacy_project


def upload(client: TestClient, path: Path, filename: str | None = None):
    with path.open("rb") as handle:
        return client.post("/api/projects", files={"file": (filename or path.name, handle)})


def test_uploading_a_video_creates_a_project_with_its_metadata(client, tmp_path):
    response = upload(client, media.speech(tmp_path / "lecture-01.mp4"))

    assert response.status_code == 201
    project = response.json()
    assert project["name"] == "lecture-01"
    video = project["video"]
    assert (video["width"], video["height"]) == media.LANDSCAPE
    assert video["hasAudio"] is True
    assert video["codec"] == "h264"
    assert 1 < video["durationSec"] < 4
    assert client.get(f"/api/projects/{project['id']}").json() == project


def test_a_rotated_phone_clip_reports_the_dimensions_the_viewer_sees(client, tmp_path):
    video = upload(client, media.rotated(tmp_path / "phone.mov")).json()["video"]

    assert (video["width"], video["height"]) == media.PORTRAIT


@pytest.mark.parametrize(
    "make",
    [
        lambda tmp: media.silent(tmp / "silent.mp4"),
        lambda tmp: media.silent(tmp / "portrait.mov", media.PORTRAIT),
        lambda tmp: media.streamed_webm(tmp / "recording.webm"),
    ],
    ids=["silent-mp4", "portrait-mov", "webm-without-duration-header"],
)
def test_accepted_containers(client, tmp_path, make):
    path = make(tmp_path)

    response = upload(client, path)

    assert response.status_code == 201, response.text
    video = response.json()["video"]
    assert video["hasAudio"] is True
    assert 1.5 < video["durationSec"] < 2.5


def _garbage(path: Path) -> Path:
    path.write_bytes(b"definitely not a video" * 100)
    return path


def _disguised_avi(path: Path) -> Path:
    return media.no_audio(path.with_suffix(".avi")).rename(path)


def test_renamed_3gp_is_rejected(client, tmp_path):
    response = upload(client, media.three_gp(tmp_path / "clip.3gp"), "clip.mp4")

    assert response.status_code == 422
    assert "MP4, MOV or WebM" in response.json()["detail"]
    assert client.get("/api/projects").json() == []


def test_renamed_matroska_is_rejected(client, tmp_path):
    response = upload(client, media.silent(tmp_path / "clip.mkv"), "clip.webm")

    assert response.status_code == 422
    assert "MP4, MOV or WebM" in response.json()["detail"]
    assert client.get("/api/projects").json() == []


def _unknown_codec(path: Path) -> Path:
    data = media.no_audio(path.with_name(f"known-{path.name}")).read_bytes()
    path.write_bytes(data.replace(b"avc1", b"zzzz"))
    return path


@pytest.mark.parametrize(
    "make, reason",
    [
        (lambda tmp: media.corrupt(tmp / "cut.mp4"), "could not be read"),
        (lambda tmp: _garbage(tmp / "noise.mp4"), "could not be read"),
        (lambda tmp: media.no_audio(tmp / "mute.mov"), "no audio track"),
        (lambda tmp: media.silent(tmp / "wrong.mov").rename(tmp / "wrong.webm"), "MP4, MOV or WebM"),
        (lambda tmp: media.audio_only(tmp / "song.mp4"), "no video"),
        (lambda tmp: _disguised_avi(tmp / "old.mp4"), "MP4, MOV or WebM"),
        (lambda tmp: media.no_audio(tmp / "clip.mkv"), "MP4, MOV or WebM"),
        (lambda tmp: _unknown_codec(tmp / "odd.mp4"), "codec"),
    ],
    ids=["truncated", "garbage", "missing-audio", "mismatched-container", "audio-only", "disguised-avi", "unsupported-extension", "unknown-codec"],
)
def test_unusable_files_are_rejected_with_a_reason_and_leave_no_project(client, tmp_path, make, reason):
    response = upload(client, make(tmp_path))

    assert response.status_code == 422
    assert reason in response.json()["detail"]
    assert client.get("/api/projects").json() == []


def test_upload_size_limit_is_inclusive(client, settings, tmp_path):
    assert settings.max_upload_bytes == 2_000_000_000
    clip = media.silent(tmp_path / "clip.mp4")
    size = clip.stat().st_size
    app.dependency_overrides[get_settings] = lambda: replace(settings, max_upload_bytes=size - 1)

    response = upload(client, clip)

    assert response.status_code == 422
    assert f"{size - 1:,} bytes" in response.json()["detail"]
    assert client.get("/api/projects").json() == []

    app.dependency_overrides[get_settings] = lambda: replace(settings, max_upload_bytes=size)
    assert upload(client, clip).status_code == 201


def test_actual_bytes_are_bounded_without_a_declared_size(settings):
    store = ProjectStore(replace(settings, max_upload_bytes=3))
    with pytest.raises(backend_media.MediaError, match="3 bytes"):
        store.create("clip.mp4", BytesIO(b"four"))
    assert list((settings.data_dir / "projects").iterdir()) == []


def test_upload_is_bounded_without_a_content_length(client, settings):
    app.dependency_overrides[get_settings] = lambda: replace(settings, max_upload_bytes=3)

    def body():
        yield b'--upload\r\nContent-Disposition: form-data; name="file"; filename="clip.mp4"\r\n\r\n'
        yield b"x" * (64 * 1024)
        yield b"\r\n--upload--\r\n"

    response = client.post(
        "/api/projects", content=body(), headers={"content-type": "multipart/form-data; boundary=upload"},
    )
    assert response.status_code == 422
    assert "3 bytes" in response.json()["detail"]
    assert client.get("/api/projects").json() == []


def test_disk_full_during_import_cleans_up_and_reports_how_to_retry(client, settings, tmp_path, monkeypatch):
    original_open = Path.open

    def open_path(path, mode="r", *args, **kwargs):
        if mode == "wb" and path.name == "source.mp4":
            raise OSError(errno.ENOSPC, "No space left on device")
        return original_open(path, mode, *args, **kwargs)

    clip = media.silent(tmp_path / "clip.mp4")
    monkeypatch.setattr(Path, "open", open_path)

    response = upload(client, clip)

    assert response.status_code == 507
    assert "Free up space and try again" in response.json()["detail"]
    assert list((settings.data_dir / "projects").iterdir()) == []


def test_media_limits_are_configurable_from_environment(monkeypatch):
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "123")
    monkeypatch.setenv("MAX_DURATION_SEC", "456")

    settings = load_settings()

    assert (settings.max_upload_bytes, settings.max_duration_sec) == (123, 456)


def test_webm_without_duration_header_respects_configured_duration_limit(client, settings, tmp_path):
    assert settings.max_duration_sec == 7200
    app.dependency_overrides[get_settings] = lambda: replace(settings, max_duration_sec=1)
    response = upload(client, media.streamed_webm(tmp_path / "recording.webm"))

    assert response.status_code == 422
    assert "1 seconds" in response.json()["detail"]
    assert client.get("/api/projects").json() == []


def test_upload_duration_limit_is_inclusive(client, tmp_path):
    response = upload(client, media.long_video(tmp_path / "too-long.mp4", 121))
    assert response.status_code == 422
    assert "2 hour" in response.json()["detail"]
    assert client.get("/api/projects").json() == []

    response = upload(client, media.long_video(tmp_path / "two-hours.mp4", 120))
    assert response.status_code == 201
    assert response.json()["video"]["durationSec"] == 7200


def test_a_missing_ffprobe_is_reported_as_a_setup_problem(client, settings, tmp_path):
    path = media.silent(tmp_path / "clip.mp4")
    app.dependency_overrides[get_settings] = lambda: replace(settings, ffprobe_bin="/nowhere/ffprobe")

    response = upload(client, path)

    assert response.status_code == 503
    assert "FFPROBE_BIN" in response.json()["detail"]


def test_projects_are_listed_newest_first_and_can_be_deleted(client, tmp_path):
    first = upload(client, media.silent(tmp_path / "first.mp4")).json()
    second = upload(client, media.silent(tmp_path / "second.mp4")).json()
    assert [p["name"] for p in client.get("/api/projects").json()] == ["second", "first"]

    assert client.delete(f"/api/projects/{second['id']}").status_code == 204

    assert [p["id"] for p in client.get("/api/projects").json()] == [first["id"]]
    assert client.get(f"/api/projects/{second['id']}").status_code == 404
    assert client.get(f"/api/projects/{second['id']}/video").status_code == 404


@pytest.mark.parametrize("project_id", ["p_20260101_deadbeef", "..", "%2E%2E"])
def test_unknown_project_ids_are_not_found(client, project_id):
    assert client.get(f"/api/projects/{project_id}").status_code in (404, 405)
    assert client.delete(f"/api/projects/{project_id}").status_code in (404, 405)


def test_the_video_is_streamed_with_range_support(client, tmp_path):
    path = media.silent(tmp_path / "clip.mp4")
    project = upload(client, path).json()

    response = client.get(f"/api/projects/{project['id']}/video", headers={"Range": "bytes=10-19"})

    assert response.status_code == 206
    assert response.content == path.read_bytes()[10:20]
    assert response.headers["content-range"] == f"bytes 10-19/{path.stat().st_size}"
    assert response.headers["content-type"] == "video/mp4"

@pytest.mark.parametrize("location", ["relative", "absolute", "source-link", "project-link"])
def test_media_and_legacy_import_stay_inside_project(client, settings, tmp_path, location):
    project = legacy_project(settings, tmp_path)
    folder = settings.data_dir / "projects" / project["id"]
    outside = settings.data_dir / "outside.mp4"
    (folder / "source.mp4").replace(outside)
    if location == "project-link":
        moved = folder.rename(settings.data_dir / folder.name)
        (moved / "source.mp4").write_bytes(outside.read_bytes())
        folder.symlink_to(moved, target_is_directory=True)
    elif location == "source-link":
        (folder / "source.mp4").symlink_to(outside)
    else:
        project["video"]["file"] = "../../outside.mp4" if location == "relative" else str(outside)
        (folder / "project.json").write_text(json.dumps(project), "utf-8")

    url = f"/api/projects/{project['id']}"
    assert client.get(f"{url}/video").status_code in (404, 422)
    assert client.post(f"{url}/open").status_code in (404, 422)
    assert not (folder / "project.db").exists()
