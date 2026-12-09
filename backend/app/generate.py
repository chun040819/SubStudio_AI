"""The Generate Job: extract audio, find silences, split, transcribe, shape, save Cues."""

import json
import shutil
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel

from app import asr, cues, media, translate
from app.config import Settings
from app.gateway import AIGateway, GatewayError
from app.jobs import JobError, Report, Step
from app.projects import ProjectStore


class GenerateParams(BaseModel):
    language: Literal["auto", "zh", "en", "ja", "ko"] = "auto"
    # Set, the new Cues are translated into it in the same Job.
    target: translate.Target | None = None


def steps(
    settings: Settings,
    store: ProjectStore,
    gateway: AIGateway,
    project_id: str,
    params: GenerateParams,
) -> list[Step]:
    project = store.read(project_id)
    video = project["video"]
    if not video["hasAudio"]:
        raise media.MediaError("This video has no audio track, so there is no speech to transcribe")
    folder = store.folder(project_id)
    audio = folder / "audio.mp3"
    cache = folder / "chunks"
    chosen = None if params.language == "auto" else params.language
    # What each step hands to the later ones.
    length = 0.0
    silences: list[media.Silence] = []
    chunks: list[media.Chunk] = []
    segments: list[dict] = []
    language: str | None = None
    shaped: list[dict] = []
    next_number = 1

    def extract(_: Report) -> None:
        media.extract_audio(settings.ffmpeg_bin, folder / video["file"], audio)

    def detect_silence(_: Report) -> None:
        nonlocal length
        length = media.duration(settings.ffprobe_bin, audio)
        silences.extend(media.detect_silences(settings.ffmpeg_bin, audio, length))
        (folder / "silences.json").write_text(json.dumps(silences), "utf-8")

    def chunk(_: Report) -> None:
        chunks.extend(media.plan_chunks(settings.ffmpeg_bin, audio, length, silences))

    def transcribe(report: Report) -> None:
        nonlocal language

        def progress(done: int, total: int) -> None:
            report(done / total, f"Transcribing speech ({done}/{total})")

        found, language = asr.transcribe(
            settings, gateway, audio, cache, chunks, silences, chosen, progress
        )
        segments.extend(found)

    def shape(_: Report) -> None:
        nonlocal next_number
        # Cue IDs are never reused, so numbering continues across regenerations.
        # Read here, inside the Job, where no other Job can be numbering.
        next_number = store.read(project_id).get("nextCueNumber", 1)
        shaped.extend(cues.shape(cues.snap(segments, silences, length), language, next_number, silences))

    def save(_: Report) -> str | None:
        store.update(
            project_id,
            sourceLang=language,
            cues=shaped,
            nextCueNumber=next_number + len(shaped),
        )
        # The cache is for resuming a failed run; generating again starts afresh.
        shutil.rmtree(cache, ignore_errors=True)
        return None if shaped else "No speech detected"

    translating = (
        translate.steps(settings, store, gateway, project_id, translate.TranslateParams(target=params.target))
        if params.target
        else []
    )
    return [
        _step("extract", "Extracting audio", extract),
        _step("detect_silence", "Detecting silence", detect_silence),
        _step("chunk", "Splitting audio", chunk),
        _step("transcribe", "Transcribing speech", transcribe),
        _step("shape", "Shaping Cues", shape),
        _step("save", "Saving Cues", save),
        *translating,
    ]


def _step(name: str, message: str, run: Callable[[Report], str | None]) -> Step:
    """A step whose expected failures reach the user as the Job's error."""

    def guarded(report: Report) -> str | None:
        try:
            return run(report)
        except (media.MediaError, media.ToolMissingError, GatewayError) as error:
            raise JobError(str(error)) from None

    return Step(name, message, guarded)
