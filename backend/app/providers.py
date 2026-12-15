"""Which model serves each AI task, and what each model is verified to support.

Capabilities come only from probes with synthetic inputs, never from a model listing.
A probe touches exactly one model: there is no failover to another provider."""

import json
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

from app.config import Settings
from app.gateway import AIGateway, GatewayError

TASKS = ("asr", "translation", "vision", "semantics", "planning", "alignment")
CAPABILITIES = ("images", "json", "tools")
UNPROBED = ("asr", "alignment")
UNKNOWN = {"status": "unknown", "reason": "Not probed yet"}
assignment_lock = Lock()


class UnknownTask(Exception):
    pass


class NotProbeable(Exception):
    pass


def _defaults(settings: Settings) -> dict[str, str]:
    return {
        "asr": settings.asr_model,
        "translation": settings.llm_model,
        "vision": settings.vision_model,
        "semantics": settings.semantic_model,
        "planning": settings.planning_model,
        "alignment": settings.alignment_model,
    }


@dataclass(frozen=True)
class ProviderRegistry:
    settings: Settings

    @property
    def _assignments_file(self) -> Path:
        return self.settings.data_dir / "providers.json"

    @property
    def _capabilities_file(self) -> Path:
        return self.settings.data_dir / "capabilities.json"

    def _read(self, path: Path) -> dict:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, path: Path, data: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
        temporary.replace(path)

    def model(self, task: str) -> str:
        if task not in TASKS:
            raise UnknownTask(task)
        chosen = self._read(self._assignments_file).get(task)
        return chosen if isinstance(chosen, str) and chosen else _defaults(self.settings)[task]

    def assign(self, task: str, model: str) -> dict:
        with assignment_lock:
            self.model(task)
            stored = self._read(self._assignments_file)
            stored[task] = model.strip()
            self._write(self._assignments_file, stored)
            return self.describe(task)

    def describe(self, task: str) -> dict:
        model = self.model(task)
        known = self._read(self._capabilities_file).get(model, {})
        if not isinstance(known, dict):
            known = {}
        capabilities = {} if task in UNPROBED else {name: known.get(name, UNKNOWN) for name in CAPABILITIES}
        return {"task": task, "model": model, "default": _defaults(self.settings)[task], "capabilities": capabilities}

    def describe_all(self) -> list[dict]:
        return [self.describe(task) for task in TASKS]

    def probe(self, task: str, gateway: AIGateway) -> dict:
        model = self.model(task)
        if task in UNPROBED:
            raise NotProbeable("This task has no probeable capabilities")
        before = self._read(self._capabilities_file).get(model, {})
        results: dict[str, dict] = {}
        for capability in CAPABILITIES:
            try:
                outcome = gateway.probe(model, capability)
            except GatewayError as error:
                # An outage says nothing about support: record unknown, never unsupported.
                prior = before.get(capability)
                if prior and prior.get("status") != "unknown":
                    results[capability] = prior  # an outage must not erase a verified result
                else:
                    results[capability] = {"status": "unknown", "reason": str(error)}
                continue
            results[capability] = {"status": outcome.status, "reason": outcome.reason}
        stored = self._read(self._capabilities_file)
        stored[model] = results
        self._write(self._capabilities_file, stored)
        return self.describe(task)
