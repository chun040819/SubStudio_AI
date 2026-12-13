import json
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.gateway import GatewayError, KeyStatus, ProbeOutcome, get_gateway
from app.jobs import JobRunner, get_runner
from app.main import app
from tests import media_fixtures


class FakeGateway:
    """Stands in for the iAI API."""

    def __init__(self) -> None:
        self.key_status = KeyStatus(ok=True, message="API key accepted")
        self.transcript: dict = {"language": "en", "segments": []}
        self.error: Exception | None = None
        # Per-Chunk script: Chunks are told apart by their length in whole seconds.
        self.by_length: dict[int, dict] = {}
        self.failures: dict[int, list[Exception]] = {}
        self.requests: list[tuple[int, str | None]] = []
        self.answered: list[int] = []
        self.busiest = 0
        self.delay = 0.0
        self._in_flight = 0
        self._lock = threading.Lock()
        self.languages: list[str | None] = []
        # Cleared by a test to hold a Job inside the transcribe step.
        self.release = threading.Event()
        self.release.set()
        # Fake LLM: scripted replies are used first, in order; then each item's text
        # comes back translated as `<target>:<text>`.
        self.llm_script: list[str | Exception] = []
        self.llm_requests: list[dict] = []
        # Capability probes: (model, capability) pairs seen, with scripted answers.
        self.probes: list[tuple[str, str]] = []
        self.probe_results: dict[tuple[str, str], ProbeOutcome] = {}
        self.probe_errors: dict[tuple[str, str], GatewayError] = {}
        # Forced alignment: a scripted reply or error, else evenly spread words.
        self.align_reply: dict | None = None
        self.align_error: Exception | None = None
        self.align_requests: list[tuple[str, str | None, float]] = []

    def check_key(self) -> KeyStatus:
        return self.key_status

    def probe(self, model: str, capability: str) -> ProbeOutcome:
        key = (model, capability)
        self.probes.append(key)
        if key in self.probe_errors:
            raise self.probe_errors[key]
        return self.probe_results.get(key, ProbeOutcome("verified", f"{capability} probe passed"))

    def complete_json(self, system: str, user: str, before_request: Callable[[], None]) -> str:
        before_request()
        request = json.loads(user)
        self.llm_requests.append(request)
        if self.llm_script:
            reply = self.llm_script.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply
        target = request.get("target")
        items = [
            {"id": item["id"], "text": f"{target}:{item['text']}" if target else item["text"]}
            for item in request["items"]
        ]
        return json.dumps({"items": items})

    def align(self, audio: Path, text: str, language: str | None, *, duration: float = 0) -> dict:
        assert audio.stat().st_size > 0
        self.align_requests.append((text, language, duration))
        if self.align_error:
            raise self.align_error
        if self.align_reply is not None:
            return self.align_reply
        words = text.split()
        step = duration / max(len(words), 1)
        return {"words": [{"word": w, "start": i * step, "end": (i + 1) * step, "confidence": 0.9} for i, w in enumerate(words)]}

    def record_cache_hit(self, task: str) -> None:
        pass

    def transcribe(self, audio: Path, language: str | None, *, duration: float = 0) -> dict:
        assert audio.stat().st_size > 0
        length = round(_seconds(audio))
        with self._lock:
            self.languages.append(language)
            self.requests.append((length, language))
            self._in_flight += 1
            self.busiest = max(self.busiest, self._in_flight)
        try:
            assert self.release.wait(10)
            time.sleep(self.delay)
            if self.error:
                raise self.error
            if self.failures.get(length):
                raise self.failures[length].pop(0)
            self.answered.append(length)
            return self.by_length.get(length, self.transcript)
        finally:
            with self._lock:
                self._in_flight -= 1


def _seconds(audio: Path) -> float:
    command = [media_fixtures.FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(audio)]
    return float(subprocess.run(command, check=True, capture_output=True, text=True).stdout)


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
        retry_delay_sec=0,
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
