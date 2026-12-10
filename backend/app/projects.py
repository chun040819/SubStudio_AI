"""One folder per Project: the source video, extracted audio and `project.json`."""

import json
import re
import secrets
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO

from app import media, style
from app.config import Settings

_ID = re.compile(r"p_\d{8}_[0-9a-f]{8}")
_MEDIA_TYPES = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}


class ProjectNotFound(Exception):
    pass


def _write(path: Path, project: dict) -> None:
    # Swapped into place so a reader never sees a half-written document.
    partial = path.with_suffix(".tmp")
    partial.write_text(json.dumps(project, ensure_ascii=False, indent=2), "utf-8")
    partial.replace(path)


def _load(path: Path) -> dict:
    project = json.loads(path.read_text("utf-8"))
    # Projects saved before Subtitle Styles existed take the default one.
    project.setdefault("style", style.default())
    return project


class ProjectStore:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._root = settings.data_dir / "projects"

    def create(self, filename: str, content: BinaryIO) -> dict:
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
                shutil.copyfileobj(content, target)
            info = media.probe(self._settings.ffprobe_bin, source)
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
            # Written last: a folder without project.json is not a Project.
            _write(folder / "project.json", project)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return project

    def list(self) -> list[dict]:
        """All Projects, most recently updated first."""
        projects = [_load(p) for p in self._root.glob("*/project.json")]
        return sorted(projects, key=lambda p: p["updatedAt"], reverse=True)

    def read(self, project_id: str) -> dict:
        return _load(self.folder(project_id) / "project.json")

    def update(self, project_id: str, **fields) -> None:
        """Replace top-level fields of the Project document."""
        project = {**self.read(project_id), **fields}
        project["updatedAt"] = datetime.now(timezone.utc).isoformat()
        _write(self.folder(project_id) / "project.json", project)

    def video(self, project_id: str) -> tuple[Path, str]:
        """Path and media type of the source video."""
        path = self.folder(project_id) / self.read(project_id)["video"]["file"]
        return path, _MEDIA_TYPES[path.suffix]

    def delete(self, project_id: str) -> None:
        shutil.rmtree(self.folder(project_id))

    def folder(self, project_id: str) -> Path:
        folder = self._root / project_id
        if not _ID.fullmatch(project_id) or not (folder / "project.json").is_file():
            raise ProjectNotFound(project_id)
        return folder
