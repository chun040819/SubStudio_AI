"""First-open import of a legacy `project.json` Project into `project.db`.

Only the opened Project is touched. The JSON is backed up and left in place, a
temporary database is built and checked against it, and only then renamed into
place, so an interruption at any point leaves the legacy Project openable. No
step calls an external service.
"""

import json
import os
import shutil
import threading
from pathlib import Path

from app import media, projectdb

LEGACY = "project.json"
DATABASE = "project.db"
_TEMP = "project.db.migrating"
_locks: dict[str, threading.Lock] = {}
_registry = threading.Lock()


class MigrationError(Exception):
    pass


def lock_for(folder: Path) -> threading.Lock:
    """Held while a Project is imported; legacy writers take it so no edit lands mid-import."""
    with _registry:
        return _locks.setdefault(folder.name, threading.Lock())


def migrate(folder: Path) -> bool:
    """Import the Project in `folder`. False when it already has a database."""
    with lock_for(folder):
        if (folder / DATABASE).exists():
            return False
        try:
            document = _validated(folder)
            _back_up(folder)
            temporary = folder / _TEMP
            _discard(temporary)
            try:
                projectdb.create(temporary, document, kind="import", original_asr="unavailable")
                projectdb.check(temporary)
                _compare(document, projectdb.read(temporary))
                _publish(temporary, folder / DATABASE)
            except BaseException:
                _discard(temporary)
                raise
        except (OSError, projectdb.ProjectUnreadable) as error:
            raise MigrationError(
                f"Migration failed ({error}); the original Project is untouched. Open it again to retry"
            ) from None
        return True


def _validated(folder: Path) -> dict:
    try:
        document = json.loads((folder / LEGACY).read_text("utf-8"))
        video = document["video"]["file"]
        names = {c["id"] for c in document.get("cues") or []}
        if document["id"] != folder.name or not isinstance(document["name"], str):
            raise ValueError("id or name does not match")
        if len(names) != len(document.get("cues") or []):
            raise ValueError("Cue IDs repeat")
        projectdb.normalize(document)
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise MigrationError(f"This Project's {LEGACY} cannot be read ({error}); it was left unchanged") from None
    source = folder / video
    if source.is_symlink() or not source.is_file() or source.stat().st_size == 0:
        raise media.MediaError(f"This Project's source video {video} is missing or empty; it was left unchanged")
    return document


def _back_up(folder: Path) -> None:
    backup = folder / "backup"
    backup.mkdir(exist_ok=True)
    partial = backup / "project.json.partial"
    shutil.copyfile(folder / LEGACY, partial)
    partial.replace(backup / LEGACY)


def _compare(source: dict, imported: dict) -> None:
    expected = projectdb.normalize(source)
    for key, value in expected.items():
        if imported.get(key) != value:
            raise projectdb.ProjectUnreadable(f"imported {key} differs from the source")
    if imported["video"] != expected["video"]:
        raise projectdb.ProjectUnreadable("imported video details differ from the source")
    extra = set(imported) - set(expected) - {"schemaVersion", "revisionId"}
    if extra:
        raise projectdb.ProjectUnreadable(f"imported fields not in the source: {sorted(extra)}")


def _publish(temporary: Path, final: Path) -> None:
    descriptor = os.open(temporary, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)
    os.replace(temporary, final)
    directory = os.open(final.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def _discard(path: Path) -> None:
    for leftover in (path, path.with_name(path.name + "-journal")):
        leftover.unlink(missing_ok=True)
