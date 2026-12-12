"""The Render Job: burn the Project's ASS subtitles into an MP4 at the source resolution."""

from pathlib import Path

from pydantic import BaseModel

from app import ass, media
from app.config import FONTS_DIR, Settings
from app.jobs import JobError, Report, Step
from app.project_paths import project_path
from app.projects import ProjectStore
from app.subtitles import DisplayMode

SUBTITLES_FILE = "render.ass"
VIDEO_FILE = "render.mp4"
PARTIAL_FILE = "render.part.mp4"


class RenderNotFound(Exception):
    pass


class RenderParams(BaseModel):
    # Left out, the Project's saved Display Mode.
    displayMode: DisplayMode | None = None


def steps(settings: Settings, store: ProjectStore, project_id: str, params: RenderParams) -> list[Step]:
    store.read(project_id)
    # Refused up front, so the user learns what to install before waiting on anything.
    if not media.has_subtitles_filter(settings.ffmpeg_bin):
        raise media.ToolMissingError(media.NO_LIBASS)

    def run(report: Report) -> str | None:
        project = store.read(project_id)
        mode = params.displayMode or project.get("displayMode") or "original"
        folder = store.folder(project_id)
        subtitles = project_path(folder, SUBTITLES_FILE)
        # The very text the ASS download serves.
        subtitles.write_text(ass.render(project, mode), "utf-8")
        partial = project_path(folder, PARTIAL_FILE)
        shown = -1

        def progress(share: float) -> None:
            nonlocal shown
            percent = int(share * 100)
            # One Project write per whole percent, not per ffmpeg progress line.
            if percent > shown:
                shown = percent
                report(min(share, 0.99), f"Rendering ({percent}%)")

        try:
            source, _ = store.video(project_id)
            media.burn_in(
                settings.ffmpeg_bin, source, subtitles, FONTS_DIR,
                partial, project["video"]["durationSec"], progress,
            )
        except (media.MediaError, media.ToolMissingError) as error:
            partial.unlink(missing_ok=True)
            raise JobError(str(error)) from None
        # Swapped in whole, so a download never gets a half-written video.
        partial.replace(project_path(folder, VIDEO_FILE))
        store.update(project_id, render={"file": VIDEO_FILE, "displayMode": mode})
        return None

    return [Step("render", "Rendering", run)]


def video(store: ProjectStore, project_id: str) -> tuple[Path, DisplayMode]:
    """The last rendered MP4 and the Display Mode it shows."""
    project = store.read(project_id)
    rendered = project.get("render")
    path = project_path(store.folder(project_id), VIDEO_FILE)
    if not rendered or not path.is_file():
        raise RenderNotFound("No rendered video yet; run Render first")
    return path, rendered["displayMode"]
