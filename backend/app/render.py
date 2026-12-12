"""The Render Job: burn the Project's ASS subtitles into an MP4 at the source resolution."""

import secrets
from pathlib import Path

from pydantic import BaseModel

from app import ass, media
from app.config import FONTS_DIR, Settings
from app.jobs import JobError, Report, Step, StepResult
from app.project_paths import project_path
from app.projects import ProjectStore
from app.subtitles import DisplayMode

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

    def run(report: Report) -> StepResult:
        project = store.read(project_id)
        mode = params.displayMode or project.get("displayMode") or "original"
        folder = store.folder(project_id)
        scope = report.scope or secrets.token_hex(6)
        subtitles = project_path(folder, "render.ass")
        # The very text the ASS download serves.
        subtitles.write_text(ass.render(project, mode), "utf-8")
        partial = project_path(folder, f"render-{scope}.part.mp4")
        finished = project_path(folder, f"render-{scope}.mp4")
        result = StepResult({"render": {"file": finished.name, "displayMode": mode}})
        if report.saved("render") and finished.is_file():
            return result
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
            raise JobError(str(error)) from None
        else:
            # Swapped in whole, so a download never gets a half-written video.
            partial.replace(finished)
            report.checkpoint("render", True, progress=1, message="Rendering (100%)")
            return result
        finally:
            partial.unlink(missing_ok=True)

    return [Step("render", "Rendering", run)]


def video(store: ProjectStore, project_id: str) -> tuple[Path, DisplayMode]:
    """The last rendered MP4 and the Display Mode it shows."""
    project = store.read(project_id)
    rendered = project.get("render")
    if not rendered:
        raise RenderNotFound("No rendered video yet; run Render first")
    path = project_path(store.folder(project_id), rendered["file"])
    if not path.is_file():
        raise RenderNotFound("No rendered video yet; run Render first")
    return path, rendered["displayMode"]
