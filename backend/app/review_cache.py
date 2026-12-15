"""Disposable review artifacts, outside the Project asset and checkpoint trees."""

import hashlib
import re
import stat
import time
from pathlib import Path
from threading import Lock

from app.project_paths import project_path
from app.media import MediaError

DIRECTORY = "review-cache"
DAY_NS = 86400 * 10**9
EXPIRY = {"proxies": 7 * DAY_NS, "invalidCaches": 30 * DAY_NS}
_NAME = re.compile(r"[0-9a-f]{64}\.(mp4|part)")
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
            folder.mkdir(parents=True, exist_ok=True)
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


def cleanup(root: Path, *, token: str | None = None, automatic: bool = False) -> dict | None:
    """Preview by default. Apply only the same set of files shown in the preview."""
    with _lock:
        folder = root / DIRECTORY
        candidates = []
        now = time.time_ns()
        if not folder.is_symlink() and folder.is_dir():
            for path in sorted(folder.iterdir()):
                try:
                    metadata = path.lstat()
                except FileNotFoundError:
                    continue
                if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
                    continue
                kind = category(path.name, metadata.st_size)
                if kind and now - metadata.st_mtime_ns >= EXPIRY[kind]:
                    candidates.append((path, kind, metadata))

        summary = {kind: {"files": 0, "bytes": 0} for kind in EXPIRY}
        signature = hashlib.sha256()
        for path, kind, metadata in candidates:
            summary[kind]["files"] += 1
            summary[kind]["bytes"] += metadata.st_size
            signature.update(repr((path.name, metadata.st_ino, metadata.st_ctime_ns,
                                   metadata.st_mtime_ns, metadata.st_size)).encode())
        stamp = signature.hexdigest()
        if not automatic and token is None:
            return {**summary, "token": stamp}
        if not automatic and token != stamp:
            return None

        removed = {"files": 0, "bytes": 0}
        skipped = 0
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
