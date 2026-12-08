from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.gateway import KeyStatus, get_gateway
from app.main import app
from tests import media_fixtures


class FakeGateway:
    """Stands in for the iAI API: the only substitution tests make."""

    def __init__(self) -> None:
        self.key_status = KeyStatus(ok=True, message="API key accepted")

    def check_key(self) -> KeyStatus:
        return self.key_status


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
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
