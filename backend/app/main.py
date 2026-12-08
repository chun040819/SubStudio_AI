from fastapi import Depends, FastAPI, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import media
from app.config import REPO_ROOT, Settings, get_settings
from app.gateway import AIGateway, get_gateway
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
def list_projects(store: ProjectStore = Depends(get_store)) -> list[dict]:
    return store.list()


@app.post("/api/projects", status_code=201)
def create_project(file: UploadFile, store: ProjectStore = Depends(get_store)) -> dict:
    return store.create(file.filename or "", file.file)


@app.get("/api/projects/{project_id}")
def read_project(project_id: str, store: ProjectStore = Depends(get_store)) -> dict:
    return store.read(project_id)


@app.delete("/api/projects/{project_id}", status_code=204)
def delete_project(project_id: str, store: ProjectStore = Depends(get_store)) -> None:
    store.delete(project_id)


@app.get("/api/projects/{project_id}/video")
def stream_video(project_id: str, store: ProjectStore = Depends(get_store)) -> FileResponse:
    path, media_type = store.video(project_id)
    return FileResponse(path, media_type=media_type)
