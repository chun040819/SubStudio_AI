"""Disposable review artifacts and expired caches with no owning Job."""

import hashlib
import re
import stat
import time
from collections.abc import Iterator
from pathlib import Path
from threading import Lock

from app.project_paths import project_path
from app.media import MediaError
from app.projects import ProjectNotFound, ProjectStore, ProjectUnreadable

DIRECTORY = "review-cache"
DAY_NS = 86400 * 10**9
EXPIRY = {"proxies": 7 * DAY_NS, "invalidCaches": 30 * DAY_NS}
_NAME = re.compile(r"[0-9a-f]{64}\.(mp4|part)")
_JOB = re.compile(r"job-j_[0-9a-f]{12}")
_CHUNK = re.compile(r"\d+-\d+-(?:auto|[a-z]{2})-[A-Za-z0-9_]+\.(?:json|tmp)")
_lock = Lock()


def read(root: Path, key: str) -> bytes | None:
    with _lock:
        try:
            path = project_path(root / DIRECTORY, key + ".mp4")
            metadata = path.lstat()
            if stat.S_ISREG(metadata.st_mode) and metadata.st_nlink == 1 and (content := path.read_bytes()):
                path.touch()
                return content
        except (OSError, MediaError):
            pass
    return None


def store(root: Path, key: str, content: bytes) -> None:
    with _lock:
        try:
            folder = root / DIRECTORY
            target = project_path(folder, key + ".mp4")
            partial = project_path(folder, key + ".part")
            folder.mkdir(exist_ok=True)
            # Create exclusively so a leftover hard link cannot be overwritten.
            partial.unlink(missing_ok=True)
            with partial.open("xb") as handle:
                handle.write(content)
            partial.replace(target)
        except (OSError, MediaError):
            # Proxy playback can still use the freshly rendered bytes.
            pass


def category(name: str, size: int) -> str | None:
    if match := _NAME.fullmatch(name):
        return "proxies" if match[1] == "mp4" and size else "invalidCaches"
    return None


def _entries(folder: Path) -> list[Path]:
    if folder.is_symlink():
        return []
    try:
        return sorted(folder.iterdir())
    except (FileNotFoundError, NotADirectoryError):
        return []


def _files(store: ProjectStore, folder: Path) -> Iterator[tuple[Path, str]]:
    for path in _entries(folder / DIRECTORY):
        if match := _NAME.fullmatch(path.name):
            yield path, "proxies" if match[1] == "mp4" else "invalidCaches"
    job_folders = [path for path in folder.glob("job-*") if _JOB.fullmatch(path.name) and not path.is_symlink()]
    if not job_folders:
        return
    try:
        project = store.read(folder.name)
    except (OSError, ProjectNotFound, ProjectUnreadable, ValueError, MediaError):
        return
    if not project.get("schemaVersion"):
        return
    # ASR Runs are copied into their own archives. Scoped Chunk responses only
    # belong to the persisted Job, including while it is paused or resumable.
    job = project.get("lastJob") or {}
    protected = {job.get("id"), job.get("_scope")}
    for scratch in job_folders:
        if scratch.name.removeprefix("job-") not in protected:
            for path in _entries(scratch / "chunks"):
                if _CHUNK.fullmatch(path.name):
                    yield path, "invalidCaches"


def cleanup(
    store: ProjectStore, categories: set[str], *, token: str | None = None, automatic: bool = False,
) -> dict | None:
    """Preview by default. Apply only the same set of files shown in the preview."""
    with _lock:
        candidates = []
        skipped = 0
        now = time.time_ns()
        for folder in sorted(store.folders()):
            try:
                for path, kind in _files(store, folder):
                    try:
                        metadata = path.lstat()
                    except FileNotFoundError:
                        continue
                    if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
                        continue
                    if not metadata.st_size:
                        kind = "invalidCaches"
                    if kind in categories and now - metadata.st_mtime_ns >= EXPIRY[kind]:
                        candidates.append((path, kind, metadata))
            except OSError:
                skipped += 1

        summary = {kind: {"files": 0, "bytes": 0} for kind in EXPIRY}
        signature = hashlib.sha256()
        signature.update(repr(sorted(categories)).encode())
        for path, kind, metadata in candidates:
            summary[kind]["files"] += 1
            summary[kind]["bytes"] += metadata.st_size
            signature.update(repr((path.relative_to(store.data_dir), metadata.st_ino, metadata.st_ctime_ns,
                                   metadata.st_mtime_ns, metadata.st_size)).encode())
        stamp = signature.hexdigest()
        if not automatic and token is None:
            return {**summary, "token": stamp, "skipped": skipped}
        if not automatic and token != stamp:
            return None

        removed = {"files": 0, "bytes": 0}
        for path, _, metadata in candidates:
            try:
                if path.lstat() != metadata:
                    skipped += 1
                    continue
                path.unlink()
            except OSError:
                skipped += 1
            else:
                removed["files"] += 1
                removed["bytes"] += metadata.st_size
        return {"removed": removed, "skipped": skipped}
