"""The Generate Job: extract audio, find silences, split, transcribe, shape, save Cues."""

import json
import secrets
import shutil
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel

from app import asr, cues, media, projectdb, translate
from app.config import Settings
from app.gateway import AIGateway, GatewayError
from app.jobs import JobError, JobNotRetryable, Report, Step, StepResult
from app.project_paths import job_scratch, project_path
from app.projects import ProjectStore, write_json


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
    resume_step: str | None = None,
    scope: str | None = None,
) -> list[Step]:
    project = store.read(project_id)
    video = project["video"]
    if not video["hasAudio"]:
        raise media.MediaError("This video has no audio track, so there is no speech to transcribe")
    folder = store.folder(project_id)
    scratch = job_scratch(folder, scope) if scope else folder
    audio = project_path(scratch, "audio.mp3")
    cache = project_path(scratch, "chunks")
    checkpoint = project_path(scratch, "generate-state.json")
    chosen = None if params.language == "auto" else params.language
    state: dict = {}
    if resume_step in ("chunk", "transcribe", "shape", "save"):
        try:
            state = json.loads(checkpoint.read_text("utf-8"))
        except (OSError, ValueError):
            raise JobNotRetryable("The saved Generate progress could not be read; start a new Job") from None

    def remember(**fields) -> None:
        state.update(fields)
        write_json(checkpoint, state)

    def extract(_report: Report) -> None:
        scratch.mkdir(exist_ok=True)
        source, _ = store.video(project_id)
        media.extract_audio(settings.ffmpeg_bin, source, audio)

    def detect_silence(_: Report) -> None:
        length = media.duration(settings.ffprobe_bin, audio)
        silences = media.detect_silences(settings.ffmpeg_bin, audio, length)
        project_path(folder, "silences.json").write_text(json.dumps(silences), "utf-8")
        remember(length=length, silences=silences)

    def chunk(_: Report) -> None:
        remember(chunks=media.plan_chunks(settings.ffmpeg_bin, audio, state["length"], state["silences"]))

    def transcribe(report: Report) -> None:
        def progress(done: int, total: int) -> None:
            report(done / total, f"Transcribing speech ({done}/{total})")

        chunks = [(start, end) for start, end in state["chunks"]]
        found, language, originals = asr.transcribe(
            settings, gateway, audio, cache, chunks, state["silences"], chosen, progress, report.check,
        )
        provenance = {} if project.get("originalAsrFile") else {
            "originalChunks": originals, "asrModel": settings.asr_model,
        }
        remember(segments=found, language=language, **provenance)

    def shape(_: Report) -> None:
        silences = state["silences"]
        snapped = cues.snap(state["segments"], silences, state["length"])
        remember(shaped=cues.shape(snapped, state["language"], 1, silences))

    def save(_: Report) -> StepResult:
        # Allocate IDs on save, including when the Project was edited before a retry.
        project = store.read(project_id)
        next_number = project.get("nextCueNumber", 1)
        shaped = [
            {**cue, "id": cues.mint_cue_id(number)}
            for number, cue in enumerate(state["shaped"], start=next_number)
        ]
        fields = {"sourceLang": state["language"], "cues": shaped, "nextCueNumber": next_number + len(shaped)}
        if project.get("revisionId") and not project.get("originalAsrFile") and "originalChunks" in state:
            # Publish immutable bytes before SQLite references them. A failed commit leaves an unreferenced file.
            original = project_path(folder, f"original-asr-{secrets.token_hex(6)}.json")
            write_json(original, {
                "model": state["asrModel"], "language": state["language"],
                "segments": state["segments"], "chunks": state["originalChunks"],
            })
            fields["originalAsrAsset"] = (original.name, projectdb.digest(original), original.stat().st_size)
        # The cache is for resuming a failed run; generating again starts afresh.
        shutil.rmtree(cache, ignore_errors=True)
        return StepResult(fields, None if shaped else "No speech detected")

    translating = (
        translate.steps(store, gateway, project_id, translate.TranslateParams(target=params.target))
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


def _step(name: str, message: str, run: Callable[[Report], str | StepResult | None]) -> Step:
    """A step whose expected failures reach the user as the Job's error."""

    def guarded(report: Report) -> str | StepResult | None:
        try:
            return run(report)
        except (media.MediaError, media.ToolMissingError, GatewayError) as error:
            raise JobError(str(error)) from None

    return Step(name, message, guarded)
