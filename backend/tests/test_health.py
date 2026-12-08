from dataclasses import replace

from app.config import get_settings
from app.gateway import KeyStatus
from app.main import app


def _stub_ffmpeg(tmp_path, filters: str) -> str:
    """Exception to "ffmpeg is real": one machine cannot hold both a build with
    libass and one without, so the filter listing is scripted."""
    stub = tmp_path / "ffmpeg"
    stub.write_text(f"#!/bin/sh\ncat <<'END'\n{filters}\nEND\n")
    stub.chmod(0o755)
    return str(stub)


def _health(client, settings, ffmpeg_bin: str) -> dict:
    app.dependency_overrides[get_settings] = lambda: replace(settings, ffmpeg_bin=ffmpeg_bin)
    return client.get("/api/health").json()


def test_health_is_ok_when_ffmpeg_can_burn_subtitles_and_the_key_works(client, settings, tmp_path):
    ffmpeg = _stub_ffmpeg(tmp_path, " .. subtitles         V->V       Render text subtitles")

    health = _health(client, settings, ffmpeg)

    assert health["ffmpeg"]["ok"] is True
    assert health["apiKey"]["ok"] is True


def test_health_flags_an_ffmpeg_built_without_libass(client, settings, tmp_path):
    ffmpeg = _stub_ffmpeg(tmp_path, " .. scale             V->V       Scale the input video")

    health = _health(client, settings, ffmpeg)

    assert health["ffmpeg"]["ok"] is False
    assert "libass" in health["ffmpeg"]["message"]


def test_health_flags_a_missing_ffmpeg(client, settings):
    health = _health(client, settings, "/nowhere/ffmpeg")

    assert health["ffmpeg"]["ok"] is False
    assert "FFMPEG_BIN" in health["ffmpeg"]["message"]


def test_health_reports_a_rejected_key_without_leaking_it(client, gateway, settings):
    gateway.key_status = KeyStatus(ok=False, message="The iAI gateway rejected the API key")

    response = client.get("/api/health")

    assert response.json()["apiKey"] == {"ok": False, "message": "The iAI gateway rejected the API key"}
    assert settings.api_key not in response.text
