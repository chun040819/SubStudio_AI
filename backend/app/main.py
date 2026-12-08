from typing import Literal
from urllib.parse import quote

from fastapi import Depends, FastAPI, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from app import generate, media, subtitles
from app.config import REPO_ROOT, Settings, get_settings
from app.gateway import AIGateway, get_gateway
from app.jobs import JobBusy, JobNotFound, JobRunner, get_runner
from app.projects import ProjectNotFound, ProjectStore

app = FastAPI(title="SubStudio AI")
# The browser preview and (later) libass load the very same font files.
app.mount("/api/fonts", StaticFiles(directory=REPO_ROOT / "backend" / "fonts"), name="fonts")


def _error(status: int):
    def handler(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=status)

    return handler


app.add_exception_handler(media.MediaError, _error(422))
app.add_exception_handler(media.ToolMissingError, _error(503))
app.add_exception_handler(ProjectNotFound, _error(404))
app.add_exception_handler(JobNotFound, _error(404))
app.add_exception_handler(JobBusy, _error(409))


def get_store(settings: Settings = Depends(get_settings)) -> ProjectStore:
    return ProjectStore(settings)


@app.get("/api/health")
def health(
    settings: Settings = Depends(get_settings), gateway: AIGateway = Depends(get_gateway)
) -> dict:
    try:
        if media.has_subtitles_filter(settings.ffmpeg_bin):
            ffmpeg = {"ok": True, "message": "ffmpeg can burn in subtitles"}
        else:
            ffmpeg = {
                "ok": False,
                "message": "ffmpeg was built without libass; install ffmpeg-full and set FFMPEG_BIN",
            }
    except media.ToolMissingError as error:
        ffmpeg = {"ok": False, "message": str(error)}
    key = gateway.check_key()
    return {"ffmpeg": ffmpeg, "apiKey": {"ok": key.ok, "message": key.message}}


@app.get("/api/projects")
def list_projects(
    store: ProjectStore = Depends(get_store), runner: JobRunner = Depends(get_runner)
) -> list[dict]:
    return [runner.settle(store, project) for project in store.list()]


@app.post("/api/projects", status_code=201)
def create_project(file: UploadFile, store: ProjectStore = Depends(get_store)) -> dict:
    return store.create(file.filename or "", file.file)


@app.get("/api/projects/{project_id}")
def read_project(
    project_id: str,
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    return runner.settle(store, store.read(project_id))


class CueEdit(BaseModel):
    # A Cue added in the editor has no ID yet; the server hands one out.
    id: str | None = None
    start: float = Field(ge=0)
    end: float
    text: str
    translation: str | None = None
    translationStale: bool = False
    translationEdited: bool = False

    @model_validator(mode="after")
    def _ordered(self):
        if self.end <= self.start:
            raise ValueError("a Cue must end after it starts")
        return self


class ProjectEdit(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    cues: list[CueEdit] | None = None


@app.put("/api/projects/{project_id}")
def save_project(
    project_id: str,
    edit: ProjectEdit,
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    with runner.idle(project_id):
        project = store.read(project_id)
        fields: dict = {}
        if edit.name is not None:
            fields["name"] = edit.name.strip() or project["name"]
        if edit.cues is not None:
            next_number = project.get("nextCueNumber", 1)
            cues = []
            for cue in sorted(edit.cues, key=lambda c: c.start):
                if cue.id is None:
                    cue.id = f"c_{next_number:04d}"
                    next_number += 1
                cues.append(cue.model_dump())
            fields.update(cues=cues, nextCueNumber=next_number)
        store.update(project_id, **fields)
    return store.read(project_id)


@app.delete("/api/projects/{project_id}", status_code=204)
def delete_project(
    project_id: str,
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> None:
    with runner.idle(project_id):
        store.delete(project_id)


class JobRequest(BaseModel):
    type: Literal["generate"]
    params: generate.GenerateParams = generate.GenerateParams()


@app.post("/api/projects/{project_id}/jobs", status_code=202)
def start_job(
    project_id: str,
    request: JobRequest,
    settings: Settings = Depends(get_settings),
    store: ProjectStore = Depends(get_store),
    gateway: AIGateway = Depends(get_gateway),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    steps = generate.steps(settings, store, gateway, project_id, request.params)
    return {"jobId": runner.start(store, project_id, request.type, steps)}


@app.get("/api/jobs/{job_id}")
def read_job(
    job_id: str,
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    return runner.find(store, job_id)


@app.get("/api/projects/{project_id}/video")
def stream_video(project_id: str, store: ProjectStore = Depends(get_store)) -> FileResponse:
    path, media_type = store.video(project_id)
    return FileResponse(path, media_type=media_type)


@app.get("/api/projects/{project_id}/export/{kind}")
def export_subtitles(
    project_id: str,
    kind: subtitles.Format,
    mode: Literal["original"] = "original",
    store: ProjectStore = Depends(get_store),
) -> Response:
    project = store.read(project_id)
    # Percent-encoded so non-ASCII Project names survive the latin-1 header.
    name = quote(subtitles.filename(project, kind))
    return Response(
        subtitles.render(project.get("cues") or [], kind),
        media_type=subtitles.MEDIA_TYPES[kind],
        headers={"Content-Disposition": f"attachment; filename=\"{name}\"; filename*=UTF-8''{name}"},
    )
