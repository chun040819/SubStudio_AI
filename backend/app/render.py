"""The Render Job: burn the Project's ASS subtitles into an MP4 at the source resolution."""

import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app import alignment, analysis, ass, cuesync, effects, media, providers, review_cache, semantic_styles, style, timeline
from app.config import FONTS_DIR, Settings
from app.jobs import JobError, Report, Step, StepResult
from app.project_paths import project_path, render_outputs, source_path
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
    # Soft audio fades beside each join of a cut edit; they never change timing.
    audioFades: bool = True
    audioFadeMs: int = Field(default=10, ge=1, le=100)

    @property
    def fade_us(self) -> int:
        return self.audioFadeMs * 1000 if self.audioFades else 0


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


def _shifted(spans: list[dict], offset: int, length: int) -> list[dict]:
    """Spans lying wholly inside a surviving part of a Cue, re-anchored to the part's text."""
    result = []
    for span in spans:
        bounds = span["range"]
        if bounds["start"] < offset or offset + length < bounds["end"]:
            continue
        timing = span["timing"] and {
            **span["timing"],
            "words": [{**word, "from": word["from"] - offset, "to": word["to"] - offset} for word in span["timing"]["words"]],
        }
        result.append({**span, "range": {"start": bounds["start"] - offset, "end": bounds["end"] - offset}, "timing": timing})
    return result


def edit_view(project: dict, spans: dict, edl: timeline.Timeline) -> tuple[dict, dict]:
    """The Project and caption spans as the cut edit shows them, still in Source Time.

    Captions are burned into the source before it is cut, so every word keeps its
    exact Source Time anchor. A Cue that lost words shows only what survives, once
    per retained stretch; a Translation always travels with its Cue.
    """
    cues = {cue["id"]: cue for cue in project.get("cues") or []}
    shown, shown_spans = [], {}
    for entry in cuesync.sync(list(cues.values()), edl):
        cue = cues[entry["cueId"]]
        if entry["status"] in ("kept", "review"):
            shown.append(cue)
            shown_spans[cue["id"]] = spans.get(cue["id"], {})
            continue
        cursor = 0
        for index, part in enumerate(entry["parts"]):
            offset = cue["text"].find(part["text"], cursor)
            if offset < 0:  # cuesync parts are slices of the text, so this cannot happen
                raise media.MediaError("A Cue part could not be placed in its text")
            cursor = offset + len(part["text"])
            identifier = f"{cue['id']}#{index}"
            shown.append({
                **cue, "id": identifier, "text": part["text"],
                "start": part["source"]["startUs"] / timeline.MICROSECONDS, "end": part["source"]["endUs"] / timeline.MICROSECONDS,
            })
            rows = spans.get(cue["id"], {})
            shown_spans[identifier] = {
                "original": _shifted(rows.get("original", []), offset, len(part["text"])),
                "translation": rows.get("translation", []),
            }
    return {**project, "cues": shown}, shown_spans


def edit_captions(
    settings: Settings, store: ProjectStore, project_id: str, project: dict, mode: DisplayMode, options: CaptionOptions,
) -> str:
    """The ASS for the cut edit: exactly what both the proxy and the exported video burn in."""
    spans = caption_spans(settings, store, project_id, project, mode, options)
    view, view_spans = edit_view(project, spans, timeline.Timeline.from_project(project))
    return ass.render(view, mode, view_spans)


def retained_stretches(project: dict, window: tuple[int, int] | None = None) -> list[media.Retained]:
    """The retained source intervals in order; the single plan behind proxy review and export."""
    return [
        media.Retained(start, end, before, after)
        for (start, end), before, after in timeline.Timeline.from_project(project).retained(window)
    ]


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


def edit_proxy(
    settings: Settings, store: ProjectStore, project_id: str, window: tuple[int, int] | None, params: RenderParams,
) -> tuple[bytes, int]:
    """A small MP4 of the cut edit, optionally only a Preview Time window, built on demand for review.

    Uses the same retained intervals and captions as the export. Returns the clip
    and the Preview Time (µs) where it starts.
    """
    project = store.read(project_id)
    edl = timeline.Timeline.from_project(project)
    if not edl.cuts:
        raise media.MediaError("The video has no cuts to review")
    if window and not 0 <= window[0] < window[1] <= edl.preview_us:
        raise media.MediaError("The review window is outside the edited video")
    if not media.has_subtitles_filter(settings.ffmpeg_bin):
        raise media.ToolMissingError(media.NO_LIBASS)
    mode = params.displayMode or project.get("displayMode") or "original"
    stretches = retained_stretches(project, window)
    length = sum(stretch.end - stretch.start for stretch in stretches) / timeline.MICROSECONDS
    source = source_path(store.folder(project_id), project["video"]["file"])
    captions_text = edit_captions(settings, store, project_id, project, mode, params)
    metadata = source.stat()
    key = analysis.digest(
        1, project_id, source.name, metadata.st_size, metadata.st_mtime_ns, metadata.st_ctime_ns,
        [(item.start, item.end, item.join_before, item.join_after) for item in stretches],
        settings.ffmpeg_bin, params.fade_us, project["video"]["hasAudio"], captions_text,
    )
    start = window[0] if window else 0
    if content := review_cache.read(settings.data_dir, key):
        return content, start
    with TemporaryDirectory(prefix="substudio-proxy-") as directory:
        script, target = Path(directory) / "captions.ass", Path(directory) / "proxy.mp4"
        script.write_text(captions_text, "utf-8")
        media.render_edit(
            settings.ffmpeg_bin, source, script, FONTS_DIR, target, stretches, length, lambda _: None,
            has_audio=project["video"]["hasAudio"], fade_us=params.fade_us, proxy=True,
        )
        content = target.read_bytes()
    review_cache.store(settings.data_dir, key, content)
    return content, start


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
        # Without cuts, the very text the ASS download serves; with cuts, the edit's Cues in Source Time.
        edl = timeline.Timeline.from_project(project)
        cut = bool(edl.cuts)
        text = edit_captions if cut else captions
        subtitles.write_text(text(settings, store, project_id, project, mode, params), "utf-8")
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
            if cut:
                media.render_edit(
                    settings.ffmpeg_bin, source, subtitles, FONTS_DIR, partial, retained_stretches(project),
                    edl.preview_us / timeline.MICROSECONDS, progress,
                    has_audio=project["video"]["hasAudio"], fade_us=params.fade_us,
                )
            else:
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
