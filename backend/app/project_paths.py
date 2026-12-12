"""Paths for files owned by a local Project."""

from pathlib import Path

from app.media import MediaError


def project_path(folder: Path, name: str) -> Path:
    """Return a direct child. Project-owned files and directories cannot be links."""
    if not isinstance(name, str) or name in ("", ".", "..") or any(c in name for c in ("/", "\\", "\0")):
        raise MediaError("The Project contains an invalid file path")
    path = folder / name
    if folder.is_symlink() or path.is_symlink():
        raise MediaError("Project files and directories must not be symbolic links")
    return path


def job_scratch(folder: Path, scope: str) -> Path:
    return project_path(folder, f"job-{scope}")


def render_outputs(folder: Path, scope: str) -> tuple[Path, Path]:
    return project_path(folder, f"render-{scope}.part.mp4"), project_path(folder, f"render-{scope}.mp4")


def source_path(folder: Path, name: str) -> Path:
    source = project_path(folder, name)
    if not source.is_file() or source.stat().st_size == 0:
        raise MediaError("The Project source video is missing or empty. Restore it and try again")
    return source
