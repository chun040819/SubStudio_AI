import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.gateway import KeyStatus, get_gateway
from app.jobs import JobRunner, get_runner
from app.main import app
from tests import media_fixtures


class FakeGateway:
    """Stands in for the iAI API."""

    def __init__(self) -> None:
        self.key_status = KeyStatus(ok=True, message="API key accepted")
        self.transcript: dict = {"language": "en", "segments": []}
        self.error: Exception | None = None
        self.languages: list[str | None] = []
        # Cleared by a test to hold a Job inside the transcribe step.
        self.release = threading.Event()
        self.release.set()

    def check_key(self) -> KeyStatus:
        return self.key_status

    def transcribe(self, audio: Path, language: str | None) -> dict:
        assert audio.stat().st_size > 0
        self.languages.append(language)
        assert self.release.wait(10)
        if self.error:
            raise self.error
        return self.transcript


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        api_key="test-key",
        api_base_url="http://gateway.invalid/v1",
        asr_model="Asr",
        llm_model="Furen-std",
        ffmpeg_bin=media_fixtures.FFMPEG,
        ffprobe_bin=media_fixtures.FFPROBE,
        data_dir=tmp_path / "data",
    )


@pytest.fixture
def gateway() -> FakeGateway:
    return FakeGateway()


@pytest.fixture
def client(settings: Settings, gateway: FakeGateway):
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_gateway] = lambda: gateway
    runner = JobRunner()
    app.dependency_overrides[get_runner] = lambda: runner
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
