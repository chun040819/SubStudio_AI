"""Project consent and usage for requests carrying Project data."""

import hashlib
import json
import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

from app import projectdb, providers
from app.config import Settings
from app.gateway import ConsentDenied, GatewayError

DataType = Literal["audio", "subtitleText", "ocrText", "images"]
_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Destination:
    endpoint: str
    model: str

    @property
    def id(self) -> str:
        return hashlib.sha256(json.dumps([self.endpoint, self.model]).encode()).hexdigest()

    @property
    def label(self) -> str:
        url = urlsplit(self.endpoint)
        return urlunsplit((url.scheme, url.netloc.rsplit("@", 1)[-1], url.path, "", ""))


@dataclass(frozen=True)
class ProjectAI:
    database: Path
    settings: Settings

    def destinations(self) -> dict[Destination, list[str]]:
        registry = providers.ProviderRegistry(self.settings)
        destinations: dict[Destination, list[str]] = {}
        for task in providers.TASKS:
            destination = Destination(self.settings.api_base_url, registry.model(task))
            destinations.setdefault(destination, []).append(task)
        return destinations

    def describe(self) -> dict:
        grants = projectdb.ai_grants(self.database)
        return {
            "destinations": [
                {"id": item.id, "endpoint": item.label, "model": item.model,
                 "tasks": tasks, "grants": grants.get(item.id, [])}
                for item, tasks in self.destinations().items()
            ],
            "usage": projectdb.ai_usage(self.database),
        }

    def set_grant(self, destination_id: str, kind: DataType, allowed: bool) -> bool:
        with providers.assignment_lock:
            if not any(item.id == destination_id for item in self.destinations()):
                return False
            projectdb.set_ai_grant(self.database, destination_id, kind, allowed)
            return True

    def _require(self, task: str, destination: Destination, kinds: tuple[DataType, ...]) -> None:
        with providers.assignment_lock:
            current = Destination(self.settings.api_base_url, providers.ProviderRegistry(self.settings).model(task))
            if current != destination:
                raise GatewayError("The AI destination changed; check this Project's AI permissions and start a new Job")
            granted = projectdb.ai_grants(self.database).get(destination.id, [])
            for kind in kinds:
                if kind not in granted:
                    raise ConsentDenied(f"Allow {kind} for {destination.model} in this Project's AI permissions")

    @contextmanager
    def request(
        self, task: str, destination: Destination, kind: DataType, *other_kinds: DataType,
        audio_seconds: float = 0, frames: int = 0,
    ) -> Iterator[tuple[Callable[[], None], dict]]:
        """Authorize at transport handoff. Admitted requests may finish after revocation."""
        counters: dict = {"calls": 1}
        started = None

        def admit() -> None:
            nonlocal started
            self._require(task, destination, (kind, *other_kinds))
            started = time.monotonic()

        try:
            yield admit, counters
            counters.update(audioSeconds=audio_seconds, frames=frames)
        finally:
            if started is not None:
                counters["inferenceSeconds"] = time.monotonic() - started
                self.record(destination, counters)

    def record(self, destination: Destination, counters: dict) -> None:
        try:
            projectdb.record_ai_usage(self.database, destination.id, destination.model, destination.label, counters)
        except (OSError, projectdb.ProjectUnreadable):
            _LOG.warning("Could not record AI usage for a Project", exc_info=True)


def record_tokens(counters: dict, usage: dict | None) -> None:
    for metric, keys in (
        ("inputTokens", ("prompt_tokens", "input_tokens")),
        ("outputTokens", ("completion_tokens", "output_tokens")),
        ("totalTokens", ("total_tokens",)),
    ):
        for key in keys:
            value = (usage or {}).get(key)
            if type(value) is int and value >= 0:
                counters[metric] = value
                break
