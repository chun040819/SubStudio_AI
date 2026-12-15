"""The Generate Job: extract audio, find silences, split, transcribe, shape, save Cues."""

import json
import secrets
import shutil
from collections.abc import Callable
from typing import Any, Literal

from pydantic import BaseModel

from app import asr, asr_runs, corrections, cues, media, projectdb, semantics, translate
from app.config import Settings
from app.gateway import AIGateway, GatewayError
from app.jobs import JobError, JobNotRetryable, Report, Step, StepResult
from app.project_paths import job_scratch, project_path
from app.projects import ProjectStore, write_json


class GenerateParams(BaseModel):
    language: Literal["auto", "zh", "en", "ja", "ko"] = "auto"
    # Set, the new Cues are translated into it in the same Job.
    target: translate.Target | None = None
    # Set, correction candidates are proposed for the new Cues in the same Job. Cues are never edited.
    correct: bool = False
    # Set, semantic annotations are computed for the new Cues in the same Job. Cues are never edited.
    semantics: bool = False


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
    initial = "cues" not in project and not project.get("hasAsrRuns")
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
        remember(segments=found, language=language, originalChunks=originals, asrModel=settings.asr_model)

    def shape(_: Report) -> None:
        silences = state["silences"]
        snapped = cues.snap(state["segments"], silences, state["length"])
        remember(shaped=cues.shape(snapped, state["language"], 1, silences))

    def save(_: Report) -> StepResult:
        raw_available = state.get("originalChunks") is not None
        original = initial and raw_available and project.get("originalAsr") != "unavailable"
        run_id = projectdb.ORIGINAL_ASR_ASSET if original else f"asr_{secrets.token_hex(8)}"
        archive = project_path(folder, f"{run_id}-{secrets.token_hex(6)}.json")
        shaped = state["shaped"]
        run = asr_runs.Archive(
            version=1, model=state.get("asrModel"), language=state["language"],
            segments=state["segments"], chunks=state.get("originalChunks"), cues=shaped,
        )
        write_json(archive, run.model_dump())
        fields: dict[str, Any] = {"asrRunAsset": {
            "id": run_id, "kind": "original-asr" if original else "asr-run",
            "file": archive.name, "checksum": projectdb.digest(archive), "size": archive.stat().st_size,
            "media": {"model": run.model, "language": run.language, "cueCount": len(shaped), "rawAvailable": raw_available},
        }}
        if initial:
            next_number = project.get("nextCueNumber", 1)
            fields.update(
                sourceLang=state["language"],
                cues=[
                    {**cue, "id": cues.mint_cue_id(number), "asrRunId": run_id}
                    for number, cue in enumerate(shaped, start=next_number)
                ],
                nextCueNumber=next_number + len(shaped),
            )
        # The cache is for resuming a failed run; generating again starts afresh.
        shutil.rmtree(cache, ignore_errors=True)
        message = "ASR Run ready for comparison" if shaped else "No speech detected"
        if initial and shaped:
            message = None
        return StepResult(fields, message)

    translating = (
        translate.steps(
            store, gateway, project_id, translate.TranslateParams(target=params.target), settings.llm_model,
        )
        if params.target and (initial or resume_step == "translate")
        else []
    )
    correcting = (
        corrections.steps(store, gateway, project_id, corrections.CorrectParams())
        if params.correct and (initial or resume_step in ("correct_summary", "correct"))
        else []
    )
    analysing = (
        semantics.steps(store, gateway, project_id, semantics.SemanticsParams(), settings.llm_model)
        if params.semantics and (initial or resume_step == "semantics")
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
        *correcting,
        *analysing,
    ]


def _step(name: str, message: str, run: Callable[[Report], str | StepResult | None]) -> Step:
    """A step whose expected failures reach the user as the Job's error."""

    def guarded(report: Report) -> str | StepResult | None:
        try:
            return run(report)
        except (media.MediaError, media.ToolMissingError, GatewayError) as error:
            raise JobError(str(error)) from None

    return Step(name, message, guarded)
