"""One folder per Project: the source video, extracted audio and `project.json`."""

import json
import re
import secrets
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from app import media, migration, projectdb, style
from app.config import Settings

_ID = re.compile(r"p_\d{8}_[0-9a-f]{8}")
_MEDIA_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}
MAX_UPLOAD_BYTES = 2_000_000_000
MAX_DURATION_SEC = 2 * 60 * 60
UPLOAD_TOO_LARGE = "This file exceeds the 2 GB upload limit"
DURATION_TOO_LONG = "This video exceeds the 2 hour duration limit"


class ProjectNotFound(Exception):
    pass


ProjectUnreadable = projectdb.ProjectUnreadable


def write_json(path: Path, data: dict) -> None:
    # Swapped into place so a reader never sees a half-written document.
    partial = path.with_suffix(".tmp")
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

    def create(self, filename: str, content: BinaryIO, size: int | None = None) -> dict:
        if size is not None and size > MAX_UPLOAD_BYTES:
            raise media.MediaError(UPLOAD_TOO_LARGE)
        suffix = Path(filename).suffix.lower()
        if suffix not in _MEDIA_TYPES:
            raise media.MediaError(media.UNSUPPORTED)
        now = datetime.now(timezone.utc)
        project_id = f"p_{now:%Y%m%d}_{secrets.token_hex(4)}"
        folder = self._root / project_id
        folder.mkdir(parents=True)
        try:
            source = folder / f"source{suffix}"
            with source.open("wb") as target:
                remaining = MAX_UPLOAD_BYTES
                while block := content.read(min(1024 * 1024, remaining + 1)):
                    remaining -= len(block)
                    if remaining < 0:
                        raise media.MediaError(UPLOAD_TOO_LARGE)
                    target.write(block)
            info = media.probe(self._settings.ffprobe_bin, source)
            if info.duration_sec > MAX_DURATION_SEC:
                raise media.MediaError(DURATION_TOO_LONG)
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
        for folder in self._root.glob("p_*"):
            if not _ID.fullmatch(folder.name) or not self._is_project(folder):
                continue
            try:
                projects.append(self._read(folder))
            except Exception as error:  # noqa: BLE001 - any one broken Project must not hide the rest
                projects.append({"id": folder.name, "name": folder.name, "updatedAt": "", "unreadable": str(error)})
        return sorted(projects, key=lambda p: p.get("updatedAt", ""), reverse=True)

    def read(self, project_id: str) -> dict:
        return self._read(self.folder(project_id))

    def open(self, project_id: str) -> dict:
        """Read a Project, first importing it into SQLite when it is still a JSON one."""
        folder = self.folder(project_id)
        migration.migrate(folder)
        return self._read(folder)

    def update(self, project_id: str, **fields) -> None:
        """Replace top-level fields of the Project document."""
        folder = self.folder(project_id)
        with migration.lock_for(folder):
            if (folder / migration.DATABASE).exists():
                projectdb.write_fields(folder / migration.DATABASE, fields)
                return
            project = {**self._read(folder), **fields}
            project["updatedAt"] = datetime.now(timezone.utc).isoformat()
            write_json(folder / migration.LEGACY, project)

    @staticmethod
    def _is_project(folder: Path) -> bool:
        return (folder / migration.DATABASE).is_file() or (folder / migration.LEGACY).is_file()

    @staticmethod
    def _read(folder: Path) -> dict:
        # A database wins over legacy JSON, and a damaged one is never papered over with it.
        if (folder / migration.DATABASE).exists():
            return projectdb.read(folder / migration.DATABASE)
        return _load(folder / migration.LEGACY)

    def video(self, project_id: str) -> tuple[Path, str]:
        """Path and media type of the source video."""
        path = self.folder(project_id) / self.read(project_id)["video"]["file"]
        return path, _MEDIA_TYPES[path.suffix]

    def delete(self, project_id: str) -> None:
        shutil.rmtree(self.folder(project_id))

    def folder(self, project_id: str) -> Path:
        folder = self._root / project_id
        if not _ID.fullmatch(project_id) or not self._is_project(folder):
            raise ProjectNotFound(project_id)
        return folder
