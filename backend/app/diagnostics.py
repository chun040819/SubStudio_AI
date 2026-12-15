"""Component checks and a content-free diagnostic event journal."""

import json
import os
import re
import shutil
import stat
import time
from pathlib import Path
from threading import Lock

from app import alignment, analysis, media, projectdb, providers, review_cache
from app.config import Settings
from app.gateway import AIGateway
from app.project_paths import project_path
from app.projects import HistoryUnavailable, ProjectNotFound, ProjectStore, write_json

JOURNAL = "diagnostic-events.json"
_LIMIT = 30
_JOB_TYPES = {"generate", "translate", "render", "polish", "analyzeVisual", "correct", "semantics", "linkHighlights"}
_JOB_ID = re.compile(r"j_[0-9a-f]{12}")
_USAGE_METRICS = (
    "calls", "audioSeconds", "frames", "inferenceSeconds", "cacheHits",
    "inputTokens", "outputTokens", "totalTokens", "points",
)
_lock = Lock()


def events(root: Path) -> list[dict]:
    try:
        raw = json.loads(project_path(root, JOURNAL).read_text("utf-8"))
    except (OSError, ValueError, media.MediaError):
        return []
    if not isinstance(raw, dict) or not isinstance(raw.get("events"), list):
        return []
    return [
        {"event": "job.failed", "jobId": item["jobId"], "type": item["type"], "at": item["at"]}
        for item in raw["events"][-_LIMIT:]
        if isinstance(item, dict) and type(item.get("at")) is int and 0 <= item["at"] <= 253402300799
        and isinstance(item.get("jobId"), str) and _JOB_ID.fullmatch(item["jobId"])
        and isinstance(item.get("type"), str) and item["type"] in _JOB_TYPES
    ]


def record_failure(root: Path, job: dict) -> None:
    if job["type"] not in _JOB_TYPES or not _JOB_ID.fullmatch(job["id"]):
        return
    event = {"event": "job.failed", "jobId": job["id"], "type": job["type"], "at": int(time.time())}
    with _lock:
        try:
            root.mkdir(parents=True, exist_ok=True)
            write_json(project_path(root, JOURNAL), {"events": [*events(root), event][-_LIMIT:]})
        except (OSError, media.MediaError):
            # A full or unavailable disk must not alter the Job outcome.
            pass


def _storage_category(relative: Path, size: int) -> str:
    parts = relative.parts
    name = relative.name
    if len(parts) < 3 or parts[0] != "projects":
        return "other"
    if len(parts) == 4 and parts[2] == review_cache.DIRECTORY:
        return review_cache.category(name, size) or "other"
    if parts[2] == "frames":
        return "evidence"
    if parts[2].startswith("job-") or parts[2] in {"chunks", "generate-state.json", "audio.mp3", "silences.json"}:
        return "jobData"
    if name.startswith("source.") and len(parts) == 3:
        return "source"
    if name.startswith(("asr_", "a_original_asr")):
        return "asrRuns"
    if name.startswith("render"):
        return "exports"
    if name.startswith("project.") or parts[2] == "backup":
        return "projectState"
    return "other"


def storage(root: Path) -> dict:
    counts = {name: 0 for name in (
        "source", "projectState", "asrRuns", "evidence", "jobData", "exports", "proxies", "invalidCaches", "other",
    )}
    errors = 0

    def unreadable(_: OSError) -> None:
        nonlocal errors
        errors += 1

    if root.is_dir() and not root.is_symlink():
        for folder, _, files in os.walk(root, onerror=unreadable, followlinks=False):
            for name in files:
                path = Path(folder) / name
                try:
                    metadata = path.lstat()
                except FileNotFoundError:
                    continue
                except OSError:
                    errors += 1
                    continue
                if stat.S_ISREG(metadata.st_mode):
                    counts[_storage_category(path.relative_to(root), metadata.st_size)] += metadata.st_size
    try:
        disk = shutil.disk_usage(root if root.exists() else root.parent)
    except OSError:
        disk = None
    return {"categories": counts, "freeBytes": disk.free if disk else None, "scanErrors": errors}


def report(settings: Settings, store: ProjectStore, gateway: AIGateway) -> dict:
    try:
        filters = media.ffmpeg_filters(settings.ffmpeg_bin)
    except media.ToolMissingError:
        filters = None
    registry = providers.ProviderRegistry(settings)
    capabilities = {}
    for entry in registry.describe_all():
        capabilities[entry["task"]] = {
            name: result["status"] for name, result in entry["capabilities"].items()
            if isinstance(result, dict) and result.get("status") in ("verified", "unsupported", "unknown")
        }
    usage: dict[str, dict] = {}
    schema_versions: dict[int, int] = {}
    unreadable = 0
    models = {task: registry.model(task) for task in providers.TASKS}
    aligner_fingerprint = analysis.digest(alignment.environment(models["alignment"])["model"])
    observed_alignment = False
    for project in store.list():
        if "unreadable" in project:
            unreadable += 1
            continue
        version = project["schemaVersion"]
        schema_versions[version] = schema_versions.get(version, 0) + 1
        observed_alignment = observed_alignment or any(
            (cue.get("alignment") or {}).get("status") == "aligned"
            and ((cue.get("analysis") or {}).get("alignment") or {}).get("deps", {}).get("model") == aligner_fingerprint
            for cue in project.get("cues") or []
        )
        if not version:
            continue
        try:
            for entry in projectdb.ai_usage(store.ai_database(project["id"])):
                model = entry["model"]
                totals = usage.setdefault(model, {"model": model, **dict.fromkeys(_USAGE_METRICS)})
                for metric in _USAGE_METRICS:
                    if (count := entry.get(metric)) is not None:
                        totals[metric] = (totals[metric] or 0) + count
        except ProjectNotFound:
            continue
        except (projectdb.ProjectUnreadable, HistoryUnavailable, media.MediaError, OSError, ValueError, KeyError, TypeError):
            unreadable += 1
    provider_ok = gateway.check_key().ok
    return {
        "components": {
            "ffmpeg": filters is not None, "libass": "subtitles" in (filters or ()),
            "vad": "silencedetect" in (filters or ()),
            "alignment": "unavailable" if not provider_ok else "observed" if observed_alignment else "unprobed",
        },
        "provider": {"ok": provider_ok, "tasks": capabilities, "models": models},
        "schemaVersion": projectdb.SCHEMA_VERSION,
        "projectSchemas": schema_versions,
        "unreadableProjects": unreadable,
        "storage": storage(settings.data_dir),
        "usage": [usage[model] for model in sorted(usage)],
        "recentFailures": events(settings.data_dir),
    }


def export(settings: Settings) -> dict:
    # The journal contains only validated identifiers, enums and timestamps.
    return {"version": 1, "schemaVersion": projectdb.SCHEMA_VERSION, "events": events(settings.data_dir)}
