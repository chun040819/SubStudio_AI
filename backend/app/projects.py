"""One folder per Project: the source video, extracted audio and `project.json`."""

import json
import re
import secrets
import shutil
from collections.abc import Iterator
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from app import media, migration, projectdb, style
from app.config import DEFAULT_MAX_UPLOAD_BYTES, Settings
from app.project_paths import project_path, source_path

_ID = re.compile(r"p_\d{8}_[0-9a-f]{8}")
_MEDIA_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}
def upload_limit_message(limit: int) -> str:
    label = "2 GB" if limit == DEFAULT_MAX_UPLOAD_BYTES else f"{limit:,} bytes"
    return f"This file exceeds the {label} upload limit"


class ProjectNotFound(Exception):
    pass


ProjectUnreadable = projectdb.ProjectUnreadable
RevisionConflict = projectdb.RevisionConflict
HistoryUnavailable = projectdb.HistoryUnavailable


def write_json(path: Path, data: dict) -> None:
    # Swapped into place so a reader never sees a half-written document.
    partial = project_path(path.parent, path.with_suffix(".tmp").name)
    partial.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    partial.replace(path)


def _load(path: Path) -> dict:
    project = json.loads(path.read_text("utf-8"))
    # Projects saved before Subtitle Styles existed take the default one.
    project.setdefault("style", style.default())
    project.setdefault("schemaVersion", 0)
    return project


class ProjectStore:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._root = settings.data_dir / "projects"

    @property
    def data_dir(self) -> Path:
        return self._settings.data_dir

    def create(self, filename: str, content: BinaryIO, size: int | None = None) -> dict:
        limit = self._settings.max_upload_bytes
        if size is not None and size > limit:
            raise media.MediaError(upload_limit_message(limit))
        suffix = Path(filename).suffix.lower()
        if suffix not in _MEDIA_TYPES:
            raise media.MediaError(media.UNSUPPORTED)
        now = datetime.now(timezone.utc)
        project_id = f"p_{now:%Y%m%d}_{secrets.token_hex(4)}"
        folder = project_path(self._root, project_id)
        folder.mkdir(parents=True)
        try:
            source = folder / f"source{suffix}"
            with source.open("wb") as target:
                remaining = limit
                while block := content.read(min(1024 * 1024, remaining + 1)):
                    remaining -= len(block)
                    if remaining < 0:
                        raise media.MediaError(upload_limit_message(limit))
                    target.write(block)
            info = media.probe(self._settings.ffprobe_bin, source, self._settings.max_duration_sec)
            project = {
                "id": project_id,
                "name": Path(filename).stem,
                "createdAt": now.isoformat(),
                "updatedAt": now.isoformat(),
                "video": {
                    "file": source.name,
                    "durationSec": info.duration_sec,
                    "width": info.width,
                    "height": info.height,
                    "hasAudio": info.has_audio,
                    "codec": info.codec,
                },
                "style": style.default(),
            }
            # Published last: a folder without project.db is not a Project.
            partial = folder / "project.db.creating"
            projectdb.create(partial, project, kind="create")
            partial.replace(folder / migration.DATABASE)
            project = projectdb.read(folder / migration.DATABASE)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return project

    def list(self) -> list[dict]:
        """All Projects, most recently updated first. One that cannot be read is
        listed by ID with an `unreadable` reason instead of hiding the others."""
        projects = []
        for folder in self.folders():
            try:
                projects.append(self._read(folder))
            except Exception as error:  # noqa: BLE001 - any one broken Project must not hide the rest
                projects.append({"id": folder.name, "name": folder.name, "updatedAt": "", "unreadable": str(error)})
        return sorted(projects, key=lambda p: p.get("updatedAt", ""), reverse=True)

    def folders(self) -> Iterator[Path]:
        if not self._root.is_symlink():
            yield from (
                folder for folder in self._root.glob("p_*")
                if _ID.fullmatch(folder.name) and not folder.is_symlink() and self._is_project(folder)
            )

    def read(self, project_id: str) -> dict:
        return self._read(self.folder(project_id))

    def open(self, project_id: str) -> dict:
        """Read a Project, first importing it into SQLite when it is still a JSON one."""
        folder = self.folder(project_id)
        migration.migrate(folder)
        return self._read(folder)

    def update(self, project_id: str, *, expected: str | None = None,
               actor: str = "system", kind: str = "edit", within=None, **fields) -> None:
        """Replace top-level fields of the Project document."""
        folder = self.folder(project_id)
        with migration.lock_for(folder):
            database = project_path(folder, migration.DATABASE)
            if database.exists():
                projectdb.write_fields(database, fields, expected=expected, actor=actor, kind=kind, within=within)
                return
            if expected is not None:
                raise RevisionConflict("The Project changed. Reopen it before trying again")
            project = {**self._read(folder), **fields}
            project["updatedAt"] = datetime.now(timezone.utc).isoformat()
            write_json(folder / migration.LEGACY, project)

    def ai_database(self, project_id: str) -> Path:
        database = project_path(self.folder(project_id), migration.DATABASE)
        if not database.is_file():
            raise HistoryUnavailable("Open the Project before managing AI permissions")
        return database

    def drafts(self, project_id: str) -> projectdb.Drafts:
        database = project_path(self.folder(project_id), migration.DATABASE)
        if not database.is_file():
            raise projectdb.DraftConflict("Open the Project before managing drafts")
        return projectdb.Drafts(database)

    def move_history(self, project_id: str, direction: str, expected: str) -> dict:
        folder = self.folder(project_id)
        with migration.lock_for(folder):
            database = project_path(folder, migration.DATABASE)
            if not database.is_file():
                raise HistoryUnavailable("Open the Project before using Edit History")
            projectdb.move_history(database, direction, expected)
            return self._read(folder)

    @staticmethod
    def _is_project(folder: Path) -> bool:
        return any(
            not path.is_symlink() and path.is_file()
            for path in (folder / migration.DATABASE, folder / migration.LEGACY)
        )

    @staticmethod
    def _read(folder: Path) -> dict:
        database = project_path(folder, migration.DATABASE)
        # A database wins over legacy JSON, and a damaged one is never papered over with it.
        if database.exists():
            return projectdb.read(database)
        return _load(project_path(folder, migration.LEGACY))

    def video(self, project_id: str, *, project: dict | None = None) -> tuple[Path, str]:
        """Path and media type of the source video."""
        folder = self.folder(project_id)
        document = project if project is not None else self._read(folder)
        path = source_path(folder, document["video"]["file"])
        if path.suffix.lower() not in _MEDIA_TYPES:
            raise media.MediaError(media.UNSUPPORTED)
        return path, _MEDIA_TYPES[path.suffix.lower()]

    def delete(self, project_id: str) -> None:
        shutil.rmtree(self.folder(project_id))

    def folder(self, project_id: str) -> Path:
        folder = self._root / project_id
        if (not _ID.fullmatch(project_id) or self._root.is_symlink()
                or folder.is_symlink() or not self._is_project(folder)):
            raise ProjectNotFound(project_id)
        return folder
