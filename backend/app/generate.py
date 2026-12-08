"""The Generate Job: extract audio, transcribe, shape, save Cues."""

from typing import Literal

from pydantic import BaseModel

from app import cues, media
from app.config import Settings
from app.gateway import AIGateway, GatewayError
from app.jobs import JobError, Step
from app.projects import ProjectStore


class GenerateParams(BaseModel):
    language: Literal["auto", "zh", "en", "ja", "ko"] = "auto"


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
    chosen = None if params.language == "auto" else params.language
    transcript: dict = {}
    shaped: list[dict] = []
    found: dict = {}

    def extract() -> None:
        try:
            media.extract_audio(settings.ffmpeg_bin, folder / video["file"], audio)
        except (media.MediaError, media.ToolMissingError) as error:
            raise JobError(str(error)) from None

    def transcribe() -> None:
        # One Chunk for the whole audio.
        try:
            transcript.update(gateway.transcribe(audio, chosen))
        except GatewayError as error:
            raise JobError(str(error)) from None

    def shape() -> None:
        segments = transcript.get("segments") or []
        language = chosen or cues.language_code(transcript.get("language"), segments)
        # Cue IDs are never reused, so numbering continues across regenerations.
        # Read here, inside the Job, where no other Job can be numbering.
        first_number = store.read(project_id).get("nextCueNumber", 1)
        found.update(language=language, next_number=first_number)
        shaped.extend(cues.shape(segments, language, first_number))

    def save() -> str | None:
        store.update(
            project_id,
            sourceLang=found["language"],
            cues=shaped,
            nextCueNumber=found["next_number"] + len(shaped),
        )
        return None if shaped else "No speech detected"

    return [
        Step("extract", "Extracting audio", extract),
        Step("transcribe", "Transcribing speech", transcribe),
        Step("shape", "Shaping Cues", shape),
        Step("save", "Saving Cues", save),
    ]
