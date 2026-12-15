"""The Render Job: burn the Project's ASS subtitles into an MP4 at the source resolution."""

import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app import alignment, ass, effects, media, providers, semantic_styles, style
from app.config import FONTS_DIR, Settings
from app.jobs import JobError, Report, Step, StepResult
from app.project_paths import project_path, render_outputs
from app.projects import ProjectStore
from app.subtitles import DisplayMode

class RenderNotFound(Exception):
    pass


class CaptionOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    semanticStyle: semantic_styles.SemanticStyleName = semantic_styles.DEFAULT_SEMANTIC_STYLE
    intensity: semantic_styles.IntensityName = semantic_styles.DEFAULT_INTENSITY
    effect: Literal["none", "fade", "pop", "colorReveal", "karaoke"] | None = None


class RenderParams(CaptionOptions):
    # Left out, the Project's saved Display Mode.
    displayMode: DisplayMode | None = None


def caption_spans(
    settings: Settings, store: ProjectStore, project_id: str, project: dict, mode: DisplayMode, options: CaptionOptions,
) -> dict:
    preset = project["style"]["preset"]
    preset = preset if preset in style.PRESETS else style.DEFAULT_PRESET
    plan = semantic_styles.apply(
        store, project_id, settings.llm_model, preset, options.semanticStyle, options.intensity, mode, project=project,
    )
    cues = {cue["id"]: cue for cue in project.get("cues") or []}
    states = (
        alignment.states(list(cues.values()), providers.ProviderRegistry(settings).model("alignment"))
        if options.effect and effects.EFFECTS[options.effect]["speechDriven"] else {}
    )
    result = {}
    for item in plan["items"]:
        cue_id = item["cueId"]
        rows = {}
        for kind, key in (("original", "spans"), ("translation", "translationSpans")):
            spans = []
            for span in item.get(key, []):
                properties = span.get("properties", plan["emphasis"])
                locked = span.get("sources", {}).get("motion") in {"manualRange", "manualCue"}
                effect = properties["motion"] if locked else options.effect or properties["motion"]
                timing = None
                if effects.EFFECTS[effect]["speechDriven"]:
                    if kind == "original":
                        bounds = span["range"]
                        timing, _ = effects.span_timing(cues[cue_id], states[cue_id], bounds["start"], bounds["end"])
                    # Translation has no independently verified word timing.
                    if timing is None:
                        effect = effects.STATIC
                spans.append({"range": span["range"], "properties": properties, "effect": effect, "timing": timing})
            rows[kind] = sorted(spans, key=lambda span: span["range"]["start"])
        result[cue_id] = rows
    return result


def captions(
    settings: Settings, store: ProjectStore, project_id: str, project: dict, mode: DisplayMode, options: CaptionOptions,
) -> str:
    return ass.render(project, mode, caption_spans(settings, store, project_id, project, mode, options))


def precise_preview(
    settings: Settings, store: ProjectStore, project_id: str, at: float, params: RenderParams,
) -> tuple[bytes, float]:
    project = store.read(project_id)
    duration = project["video"]["durationSec"]
    if at > duration:
        raise media.MediaError("Preview time is outside the source video")
    if not media.has_subtitles_filter(settings.ffmpeg_bin):
        raise media.ToolMissingError(media.NO_LIBASS)
    mode = params.displayMode or project.get("displayMode") or "original"
    start = round(max(0, min(at - 2, duration - 6)), 3)
    source, _ = store.video(project_id)
    with TemporaryDirectory(prefix="substudio-preview-") as directory:
        script, target = Path(directory) / "captions.ass", Path(directory) / "preview.mp4"
        script.write_text(captions(settings, store, project_id, project, mode, params), "utf-8")
        media.burn_in(
            settings.ffmpeg_bin, source, script, FONTS_DIR, target, duration, lambda _: None,
            window=(start, min(6, duration - start)),
        )
        return target.read_bytes(), start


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
        subtitles.write_text(captions(settings, store, project_id, project, mode, params), "utf-8")
        partial, finished = render_outputs(folder, scope)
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
