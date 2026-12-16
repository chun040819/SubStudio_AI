import asyncio
import errno
import hashlib
import json
import logging
import secrets
import sqlite3
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
from pathlib import Path
from typing import Annotated, Any, Literal, cast
from urllib.parse import quote

from fastapi import HTTPException, Depends, FastAPI, Header, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from pydantic import BaseModel, ConfigDict, Field, StrictBool, TypeAdapter, StringConstraints, ValidationError, model_validator

from app import agent, agent_export, agent_plan, agent_reversal, alignment, analysis, asr_runs, ass, assistant, bilingual, corrections, effects, frames, generate, glossary, media, polish, project_ai, providers, render, segmentation, semantic_styles, semantics, style, subtitles, timeline, translate
from app import cuesync, diagnostics, fillers, highlights, pauses, protection, review_cache
from app.cues import mint_cue_id
from app.projectdb import DraftConflict, DraftNotFound, InvalidDraft
from app.config import FONTS_DIR, REPO_ROOT, Settings, get_settings
from app.gateway import AIGateway, IAIGateway, get_gateway
from app.jobs import JobBusy, JobNotFound, JobNotRetryable, JobRunner, Step, get_runner, public_job
from app.migration import MigrationError
from app.projects import HistoryUnavailable, ProjectNotFound, ProjectStore, ProjectUnreadable, RevisionConflict, upload_limit_message
from app.style import SubtitleStyle

@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = app.dependency_overrides.get(get_settings, get_settings)()

    def expire() -> None:
        try:
            review_cache.cleanup(ProjectStore(settings), set(review_cache.EXPIRY), automatic=True)
        except OSError:
            logging.getLogger(__name__).warning("Could not expire review cache")

    async def expire_daily() -> None:
        while True:
            await asyncio.sleep(86400)
            await run_in_threadpool(expire)

    await run_in_threadpool(expire)
    task = asyncio.create_task(expire_daily())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="SubStudio AI", lifespan=lifespan)
# The browser preview and libass load the very same font files.
app.mount("/api/fonts", StaticFiles(directory=FONTS_DIR), name="fonts")


def _error(status: int):
    def handler(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=status)

    return handler


app.add_exception_handler(media.MediaError, _error(422))
app.add_exception_handler(media.ToolMissingError, _error(503))
app.add_exception_handler(ProjectNotFound, _error(404))
app.add_exception_handler(ProjectUnreadable, _error(422))
app.add_exception_handler(RevisionConflict, _error(412))
app.add_exception_handler(HistoryUnavailable, _error(409))
app.add_exception_handler(DraftNotFound, _error(404))
app.add_exception_handler(DraftConflict, _error(409))
app.add_exception_handler(InvalidDraft, _error(422))
app.add_exception_handler(timeline.InvalidTimeline, _error(422))
app.add_exception_handler(MigrationError, _error(500))
app.add_exception_handler(JobNotFound, _error(404))
app.add_exception_handler(render.RenderNotFound, _error(404))
app.add_exception_handler(providers.UnknownTask, _error(404))
app.add_exception_handler(providers.NotProbeable, _error(422))
app.add_exception_handler(JobBusy, _error(409))
app.add_exception_handler(JobNotRetryable, _error(409))
app.add_exception_handler(polish.ReviewConflict, _error(409))
app.add_exception_handler(asr_runs.RunNotFound, _error(404))
app.add_exception_handler(asr_runs.InvalidSelection, _error(422))
app.add_exception_handler(frames.InvalidFrameRequest, _error(422))
app.add_exception_handler(frames.FrameNotFound, _error(404))
app.add_exception_handler(corrections.InvalidCorrectionRequest, _error(422))
app.add_exception_handler(corrections.CandidateNotFound, _error(404))
app.add_exception_handler(corrections.ReviewConflict, _error(409))
app.add_exception_handler(semantics.InvalidSemanticsRequest, _error(422))
app.add_exception_handler(semantic_styles.InvalidSemanticStyleRequest, _error(422))
app.add_exception_handler(effects.InvalidEffectRequest, _error(422))
app.add_exception_handler(bilingual.InvalidLinkRequest, _error(422))
app.add_exception_handler(highlights.InvalidHighlight, _error(422))
app.add_exception_handler(highlights.HighlightNotFound, _error(404))
app.add_exception_handler(highlights.ReviewRequired, _error(409))
app.add_exception_handler(glossary.GlossaryConflict, _error(409))
app.add_exception_handler(agent.ApprovalConflict, _error(409))
app.add_exception_handler(agent_plan.InvalidPlan, _error(422))
app.add_exception_handler(assistant.ConversationNotFound, _error(404))
app.add_exception_handler(assistant.InvalidAssistantRequest, _error(422))
app.add_exception_handler(segmentation.InvalidSegmentation, _error(422))
app.add_exception_handler(segmentation.SegmentationConflict, _error(409))


@app.exception_handler(glossary.InvalidGlossary)
def _invalid_glossary(_: Request, error: glossary.InvalidGlossary) -> JSONResponse:
    return JSONResponse({"detail": str(error), "errors": error.errors}, status_code=422)


def get_store(settings: Settings = Depends(get_settings)) -> ProjectStore:
    return ProjectStore(settings)


@app.get("/api/diagnostics")
def read_diagnostics(
    response: Response, export: bool = False,
    settings: Settings = Depends(get_settings), store: ProjectStore = Depends(get_store),
    gateway: AIGateway = Depends(get_gateway),
) -> dict:
    if export:
        response.headers["Content-Disposition"] = "attachment; filename=substudio-diagnostics.json"
        response.headers["Cache-Control"] = "no-store"
        return diagnostics.export(settings)
    return diagnostics.report(settings, store, gateway)


class CleanupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dryRun: StrictBool
    categories: set[Literal["proxies", "invalidCaches"]] = Field(
        default_factory=lambda: {"proxies", "invalidCaches"}, min_length=1,
    )
    token: str | None = Field(None, pattern=r"^[0-9a-f]{64}$")


@app.post("/api/storage/cleanup")
def clean_storage(body: CleanupRequest, store: ProjectStore = Depends(get_store)) -> dict:
    if not body.dryRun and body.token is None:
        raise HTTPException(422, "Preview cleanup before removing files.")
    result = review_cache.cleanup(store, set(body.categories), token=None if body.dryRun else body.token)
    if result is None:
        raise HTTPException(409, "Storage changed. Preview cleanup again.")
    return result


@app.get("/api/health")
def health(
    settings: Settings = Depends(get_settings), gateway: AIGateway = Depends(get_gateway)
) -> dict:
    try:
        if media.has_subtitles_filter(settings.ffmpeg_bin):
            ffmpeg = {"ok": True, "message": "ffmpeg can burn in subtitles"}
        else:
            ffmpeg = {"ok": False, "message": media.NO_LIBASS}
    except media.ToolMissingError as error:
        ffmpeg = {"ok": False, "message": str(error)}
    key = gateway.check_key()
    return {"ffmpeg": ffmpeg, "apiKey": {"ok": key.ok, "message": key.message}}


def get_registry(settings: Settings = Depends(get_settings)) -> providers.ProviderRegistry:
    return providers.ProviderRegistry(settings)


class ProviderChoice(BaseModel):
    model: str = Field(min_length=1, max_length=100, pattern=r"\S")


@app.get("/api/providers")
def list_providers(registry: providers.ProviderRegistry = Depends(get_registry)) -> dict:
    return {"tasks": registry.describe_all()}


@app.put("/api/providers/{task}")
def choose_provider(
    task: str, choice: ProviderChoice, registry: providers.ProviderRegistry = Depends(get_registry)
) -> dict:
    return registry.assign(task, choice.model)


@app.post("/api/providers/{task}/probe")
def probe_provider(
    task: str,
    registry: providers.ProviderRegistry = Depends(get_registry),
    gateway: AIGateway = Depends(get_gateway),
) -> dict:
    return registry.probe(task, gateway)


class AIGrant(BaseModel):
    allowed: StrictBool


@app.get("/api/projects/{project_id}/ai")
def read_project_ai(
    project_id: str, store: ProjectStore = Depends(get_store), settings: Settings = Depends(get_settings),
) -> dict:
    return project_ai.ProjectAI(store.ai_database(project_id), settings).describe()


@app.put("/api/projects/{project_id}/ai/grants/{destination_id}/{kind}")
def set_project_ai_grant(
    project_id: str, destination_id: str, kind: project_ai.DataType, grant: AIGrant,
    store: ProjectStore = Depends(get_store), settings: Settings = Depends(get_settings),
) -> dict:
    scope = project_ai.ProjectAI(store.ai_database(project_id), settings)
    if not scope.set_grant(destination_id, kind, grant.allowed):
        raise HTTPException(409, "The AI destination changed; reload AI permissions")
    return scope.describe()


@app.get("/api/styles")
def styles() -> dict:
    """The Presets, which one new Projects start from, and the layout every style shares."""
    return {
        "presets": style.PRESETS, "default": style.DEFAULT_PRESET, "layout": style.LAYOUT, **semantic_styles.catalogue(), **effects.catalogue(),
    }


@app.get("/api/projects")
def list_projects(
    store: ProjectStore = Depends(get_store), runner: JobRunner = Depends(get_runner)
) -> list[dict]:
    return [runner.settle(store, project) for project in store.list()]


@app.post(
    "/api/projects",
    status_code=201,
    openapi_extra={"requestBody": {"required": True, "content": {"multipart/form-data": {
        "schema": {"type": "object", "required": ["file"], "properties": {
            "file": {"type": "string", "format": "binary"},
        }},
    }}}},
)
async def create_project(
    request: Request, response: Response, store: ProjectStore = Depends(get_store), settings: Settings = Depends(get_settings),
) -> dict:
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
        raise HTTPException(422, "Choose one video to upload")

    async def bounded_body() -> AsyncGenerator[bytes, None]:
        # Allow space for the multipart envelope without relying on Content-Length.
        remaining = settings.max_upload_bytes + 64 * 1024
        async for chunk in request.stream():
            remaining -= len(chunk)
            if remaining < 0:
                raise MultiPartException(upload_limit_message(settings.max_upload_bytes))
            yield chunk

    parser = MultiPartParser(request.headers, bounded_body(), max_files=1, max_fields=0)
    try:
        form = await parser.parse()
        try:
            file = form.get("file")
            if not isinstance(file, UploadFile):
                raise HTTPException(422, "Choose one video to upload")
            project = await run_in_threadpool(store.create, file.filename or "", file.file, file.size)
            return _with_etag(response, project)
        finally:
            await form.close()
    except MultiPartException as error:
        raise HTTPException(422, error.message) from None
    except (OSError, sqlite3.OperationalError) as error:
        if (getattr(error, "errno", None) == errno.ENOSPC
                or getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL):
            raise HTTPException(507, "Not enough disk space to import this video. Free up space and try again") from None
        raise


def _with_etag(response: Response, project: dict) -> dict:
    if revision := project.get("revisionId"):
        response.headers["ETag"] = f'"{revision}"'
    if job := project.get("lastJob"):
        return {**project, "lastJob": public_job(job)}
    return project


def _expected_revision(project: dict, if_match: str | None) -> str:
    revision = project.get("revisionId")
    if if_match is None or revision is None:
        raise HTTPException(428, "Open the Project and provide its revision before editing")
    if if_match != f'"{revision}"':
        raise RevisionConflict("The Project changed. Reopen it before trying again")
    return revision


@app.get("/api/projects/{project_id}/analysis")
def read_analysis(
    project_id: str,
    settings: Settings = Depends(get_settings),
    store: ProjectStore = Depends(get_store),
    gateway: AIGateway = Depends(get_gateway),
) -> dict:
    """Which derived results still match what they were computed from."""
    project = store.read(project_id)
    target = project.get("targetLang")
    envs = {"translation": translate.environment(_job_settings(settings, gateway).llm_model, target)} if target else {}
    envs["alignment"] = alignment.environment(providers.ProviderRegistry(settings).model("alignment"))
    return analysis.assess(project.get("cues") or [], envs, present={"translation": "translation"})


@app.get("/api/projects/{project_id}")
def read_project(
    project_id: str,
    response: Response,
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    return _with_etag(response, runner.settle(store, store.read(project_id)))


@app.post("/api/projects/{project_id}/open")
def open_project(
    project_id: str,
    response: Response,
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    """Open a Project, importing a legacy JSON one into SQLite on first open."""
    project = store.open(project_id)
    return _with_etag(response, runner.settle(store, project))


DraftName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Seconds = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class NewDraft(BaseModel):
    name: DraftName


class DraftSelection(BaseModel):
    draftId: str | None


class DraftCut(BaseModel):
    start: Seconds
    end: Seconds


class TimelineRange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    startUs: int = Field(ge=0, le=2**53 - 1, strict=True)
    endUs: int = Field(ge=0, le=2**53 - 1, strict=True)


class TimelineSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ranges: list[TimelineRange] = Field(min_length=1)
    timeBase: timeline.TimeBase = "preview"

    def intervals(self) -> list[dict]:
        return [timeline.bounds((item.startUs, item.endUs)) for item in self.ranges]


class TimelineEdit(TimelineSelection):
    action: timeline.Action


@app.get("/api/projects/{project_id}/timeline")
def read_timeline(project_id: str, response: Response, store: ProjectStore = Depends(get_store)) -> dict:
    project = store.read(project_id)
    return _with_etag(response, {
        **timeline.Timeline.from_project(project).document(), "revisionId": project.get("revisionId"),
    })


@app.post("/api/projects/{project_id}/timeline/map")
def map_timeline(
    project_id: str, selection: TimelineSelection, response: Response, store: ProjectStore = Depends(get_store),
) -> dict:
    project = store.read(project_id)
    edl = timeline.Timeline.from_project(project)
    return _with_etag(response, {
        "segments": edl.map(selection.intervals(), selection.timeBase), "revisionId": project.get("revisionId"),
    })


@app.get("/api/projects/{project_id}/timeline/cues")
def read_timeline_cues(project_id: str, response: Response, store: ProjectStore = Depends(get_store)) -> dict:
    project = store.read(project_id)
    edl = timeline.Timeline.from_project(project)
    return _with_etag(response, {
        "cues": cuesync.sync(project.get("cues") or [], edl), "revisionId": project.get("revisionId"),
    })


@app.get("/api/projects/{project_id}/timeline/waveform")
def read_waveform(
    project_id: str, buckets: Annotated[int, Query(ge=1, le=8000)] = 1000,
    store: ProjectStore = Depends(get_store), settings: Settings = Depends(get_settings),
) -> dict:
    project = store.read(project_id)
    duration = project["video"]["durationSec"]
    if not project["video"]["hasAudio"]:
        return {"hasAudio": False, "sourceDurationSec": duration, "peaks": []}
    path, _ = store.video(project_id)
    return {
        "hasAudio": True, "sourceDurationSec": duration,
        "peaks": media.waveform_peaks(settings.ffmpeg_bin, path, duration, buckets),
    }


def _edit_impact(project: dict, folder: Path, action: timeline.Action, ranges: list[dict], time_base: timeline.TimeBase) -> dict:
    return cuesync.edit_impact(project, folder, action, ranges, time_base)


@app.post("/api/projects/{project_id}/timeline/impact")
def timeline_impact(
    project_id: str, edit: TimelineEdit, response: Response, store: ProjectStore = Depends(get_store),
) -> dict:
    """What an edit would do, without staging it: durations, cuts, Cues and boundary warnings."""
    project = store.read(project_id)
    impact = _edit_impact(project, store.folder(project_id), edit.action, edit.intervals(), edit.timeBase)
    return _with_etag(response, {**impact, "revisionId": project.get("revisionId")})


class PauseEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thresholdSec: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    retainSec: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    confirmed: StrictBool = False


class PauseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pacing: Literal["natural", "balanced", "fast", "custom"] = pauses.DEFAULT_PACING
    thresholdSec: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    retainSec: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    ranges: list[TimelineRange] | None = Field(default=None, min_length=1)
    opening: PauseEdge = PauseEdge()
    closing: PauseEdge = PauseEdge()
    verify: StrictBool = True

    @model_validator(mode="after")
    def _consistent(self):
        if self.pacing != "custom" and (self.thresholdSec is not None or self.retainSec is not None):
            raise ValueError("Use pacing custom to set a threshold or retention")
        if any(item.endUs <= item.startUs for item in self.ranges or []):
            raise ValueError("A range must end after it starts")
        return self

    def rule(self) -> pauses.Rule:
        if self.pacing == "custom":
            if self.thresholdSec is None or self.retainSec is None:
                raise ValueError("Custom pacing needs thresholdSec and retainSec")
            return pauses.custom_rule(self.thresholdSec, self.retainSec)
        return pauses.rule_for(self.pacing)

    def edge(self, edge: PauseEdge, base: pauses.Rule) -> pauses.Edge:
        threshold = base.thresholdUs if edge.thresholdSec is None else timeline.microseconds(edge.thresholdSec)
        retain = base.retainUs if edge.retainSec is None else timeline.microseconds(edge.retainSec)
        if retain >= threshold:
            raise ValueError("The Retained Pause must be shorter than the pause threshold")
        return pauses.Edge(pauses.Rule(threshold, retain), edge.confirmed)


@app.post("/api/projects/{project_id}/pauses")
async def detect_pauses(
    project_id: str, request: PauseRequest, response: Response,
    store: ProjectStore = Depends(get_store), settings: Settings = Depends(get_settings),
) -> dict:
    """Cut Candidates that shorten pauses. Read-only: stage `selectedRangesUs` as a source `remove` edit."""
    try:
        rule = request.rule()
        opening, closing = request.edge(request.opening, rule), request.edge(request.closing, rule)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    project = store.read(project_id)
    edl = timeline.Timeline.from_project(project)
    found: list[dict] = []
    if project["video"]["hasAudio"]:
        path, _ = store.video(project_id)
        found = await run_in_threadpool(
            pauses.detect, settings.ffmpeg_bin, path, source_duration=project["video"]["durationSec"], cuts=edl.cuts,
            rule=rule, opening=opening, closing=closing, verify=request.verify,
            ranges=[(item.startUs, item.endUs) for item in request.ranges] if request.ranges else None,
        )
    selected = [[item["removeStartUs"], item["removeEndUs"]] for item in found if item["selected"]]
    body = {
        "hasAudio": bool(project["video"]["hasAudio"]), "pacing": request.pacing,
        "thresholdSec": rule.thresholdUs / timeline.MICROSECONDS, "retainSec": rule.retainUs / timeline.MICROSECONDS,
        "candidates": found, "selectedRangesUs": selected,
        "beforeDurationUs": edl.preview_us, "afterDurationUs": edl.preview_us, "warnings": [], "cues": [],
    }
    if selected:
        impact = _edit_impact(
            project, store.folder(project_id), "remove",
            [timeline.bounds((start, end)) for start, end in selected], "source",
        )
        body.update({key: impact[key] for key in ("afterDurationUs", "warnings", "cues")})
    return _with_etag(response, {**body, "revisionId": project.get("revisionId")})


class FillerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    terms: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(default_factory=list, max_length=50)
    selectedIds: list[str] = Field(default_factory=list)
    revisionId: str | None = None


def _filler_review(project: dict, folder: Path, request: FillerRequest) -> dict:
    revision = project.get("revisionId")
    if request.selectedIds and request.revisionId != revision:
        raise HTTPException(409, "The Project changed. Find fillers again")
    edl = timeline.Timeline.from_project(project)
    candidates = fillers.detect(project.get("cues") or [], edl, request.terms) if project["video"]["hasAudio"] else []
    impact = None
    if request.selectedIds:
        selected, _ = fillers.select(candidates, request.selectedIds)
        ranges = [timeline.bounds(part) for part in selected]
        impact = _edit_impact(project, folder, "remove", ranges, "source")
        if fillers.needs_review(selected, impact["cues"], impact["warnings"]):
            raise HTTPException(422, "The selected fillers would cut through a word or Cue that needs review")
    return {"revisionId": revision, "candidates": candidates, "impact": impact}


@app.post("/api/projects/{project_id}/fillers")
def review_fillers(
    project_id: str, request: FillerRequest, response: Response, store: ProjectStore = Depends(get_store),
) -> dict:
    """Find source-anchored fillers and optionally preview the selected cuts."""
    return _with_etag(response, _filler_review(store.read(project_id), store.folder(project_id), request))


class FillerDraftRequest(FillerRequest):
    name: DraftName
    revisionId: str | None = Field(min_length=1)
    selectedIds: list[str] = Field(min_length=1)


@app.post("/api/projects/{project_id}/fillers/draft", status_code=201)
def stage_fillers(
    project_id: str, request: FillerDraftRequest, store: ProjectStore = Depends(get_store),
    idempotency_key: Annotated[str | None, Header(max_length=128)] = None,
) -> dict:
    def prepare(project: dict) -> dict:
        review = _filler_review(project, store.folder(project_id), request)
        ranges, evidence = fillers.select(review["candidates"], request.selectedIds)
        return {
            "action": "remove", "sourceRangesUs": ranges,
            "fillerReview": {"terms": request.terms, "cues": evidence},
        }

    return store.drafts(project_id).create_timeline_draft(
        request.name, request.model_dump(), _draft_request_key(idempotency_key), prepare,
    )


class DraftEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    name: DraftName | None = None
    retainedPauseSec: Seconds | None = None
    cutIntervals: list[DraftCut] | None = None
    timelineEdit: TimelineEdit | None = None

    @model_validator(mode="after")
    def _one_cut_edit(self):
        if self.timelineEdit is not None and self.cutIntervals is not None:
            raise ValueError("Provide either cut intervals or a timeline edit")
        return self


class DraftChangeSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedDraftVersion: int = Field(ge=1)
    selectedChangeIds: list[str]


class DraftPreviewRequest(DraftChangeSelection):
    baseRevision: str


class DraftRevalidation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expectedDraftVersion: int = Field(ge=1)
    currentRevision: str


class DraftApproval(BaseModel):
    model_config = ConfigDict(extra="forbid")

    draftId: str
    draftVersion: int = Field(ge=1)
    baseRevision: str
    digest: str
    approvalId: str


@app.get("/api/projects/{project_id}/drafts")
def read_drafts(project_id: str, store: ProjectStore = Depends(get_store)) -> dict:
    return store.drafts(project_id).read()


@app.post("/api/projects/{project_id}/drafts", status_code=201)
def create_draft(project_id: str, draft: NewDraft, store: ProjectStore = Depends(get_store)) -> dict:
    return store.drafts(project_id).create(draft.name)


@app.put("/api/projects/{project_id}/drafts/active")
def select_draft(project_id: str, selection: DraftSelection, store: ProjectStore = Depends(get_store)) -> dict:
    return store.drafts(project_id).select(selection.draftId)


@app.post("/api/projects/{project_id}/drafts/{draft_id}/duplicate", status_code=201)
def duplicate_draft(
    project_id: str, draft_id: str, draft: NewDraft, store: ProjectStore = Depends(get_store),
) -> dict:
    return store.drafts(project_id).create(draft.name, source=draft_id)


@app.patch("/api/projects/{project_id}/drafts/{draft_id}")
def edit_draft(
    project_id: str, draft_id: str, edit: DraftEdit, store: ProjectStore = Depends(get_store),
) -> dict:
    changes = edit.model_dump(exclude={"version", "timelineEdit"}, exclude_none=True)
    if edit.timelineEdit:
        changes["timelineEdit"] = {
            "action": edit.timelineEdit.action,
            "ranges": edit.timelineEdit.intervals(),
            "timeBase": edit.timelineEdit.timeBase,
        }
    return store.drafts(project_id).update(draft_id, edit.version, changes)


@app.delete("/api/projects/{project_id}/drafts/{draft_id}")
def discard_draft(project_id: str, draft_id: str, store: ProjectStore = Depends(get_store)) -> dict:
    return store.drafts(project_id).discard(draft_id)


@app.put("/api/projects/{project_id}/drafts/{draft_id}/selection")
def save_draft_selection(
    project_id: str, draft_id: str, selection: DraftChangeSelection, store: ProjectStore = Depends(get_store),
) -> dict:
    return store.drafts(project_id).select_changes(
        draft_id, selection.expectedDraftVersion, selection.selectedChangeIds,
    )


@app.post("/api/projects/{project_id}/drafts/{draft_id}/preview")
def preview_draft(
    project_id: str, draft_id: str, preview: DraftPreviewRequest, store: ProjectStore = Depends(get_store),
    idempotency_key: Annotated[str | None, Header(max_length=128)] = None,
) -> dict:
    return store.drafts(project_id).preview(
        draft_id, preview.expectedDraftVersion, preview.baseRevision, preview.selectedChangeIds,
        _draft_request_key(idempotency_key),
    )


def _draft_request_key(key: str | None) -> str:
    if not key or not key.strip():
        raise HTTPException(428, "Provide an Idempotency-Key for the draft request")
    return key


@app.post("/api/projects/{project_id}/drafts/{draft_id}/revalidate")
def revalidate_draft(
    project_id: str, draft_id: str, review: DraftRevalidation, store: ProjectStore = Depends(get_store),
    idempotency_key: Annotated[str | None, Header(max_length=128)] = None,
) -> dict:
    return store.drafts(project_id).revalidate(
        draft_id, review.expectedDraftVersion, review.currentRevision, _draft_request_key(idempotency_key),
    )


@app.post("/api/projects/{project_id}/drafts/{draft_id}/commit")
def commit_draft(
    project_id: str, draft_id: str, approval: DraftApproval,
    if_match: Annotated[str | None, Header()] = None,
    idempotency_key: Annotated[str | None, Header(max_length=128)] = None,
    store: ProjectStore = Depends(get_store),
) -> dict:
    key = _draft_request_key(idempotency_key)
    _expected_revision({"revisionId": approval.baseRevision}, if_match)
    return store.drafts(project_id).commit(draft_id, approval.model_dump(), key)


class CueEdit(BaseModel):
    # A Cue added in the editor has no ID yet; the server hands one out.
    id: str | None = None
    start: float = Field(ge=0)
    end: float
    text: str
    translation: str | None = None
    # Left out, the stored flags are kept; the editor need not round-trip them.
    translationStale: bool | None = None
    translationEdited: bool | None = None

    @model_validator(mode="after")
    def _ordered(self):
        if self.end <= self.start:
            raise ValueError("a Cue must end after it starts")
        return self


class ProjectEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=200)
    cues: list[CueEdit] | None = None
    restoreCueFlags: bool = False
    displayMode: subtitles.DisplayMode | None = None
    style: SubtitleStyle | None = None


def _merge_cues(project: dict, edits: list[CueEdit], restore_flags: bool) -> tuple[list[dict], int]:
    """Edited Cues in time order: new ones get IDs, translation flags carry over,
    a text change on a translated Cue marks its translation stale, and a changed
    Translation is marked as edited by hand."""
    stored = {c["id"]: c for c in project.get("cues") or []}
    next_number = project.get("nextCueNumber", 1)
    reserved_ids = {edit.id for edit in edits if edit.id is not None}
    if not reserved_ids.issubset(stored):
        raise HTTPException(422, "New Cues must omit the ID so the server can assign one")
    if len(reserved_ids) != sum(edit.id is not None for edit in edits):
        raise HTTPException(422, "Cue IDs must be unique")
    merged = []
    for edit in sorted(edits, key=lambda c: c.start):
        cue = edit.model_dump()
        if cue["id"] is None:
            while mint_cue_id(next_number) in stored or mint_cue_id(next_number) in reserved_ids:
                next_number += 1
            cue["id"] = mint_cue_id(next_number)
            next_number += 1
        before = stored.get(cue["id"], {})
        for flag in ("translationStale", "translationEdited"):
            if cue[flag] is None:
                cue[flag] = before.get(flag, False)
        if cue["translation"] and before and before.get("text") != cue["text"] and (
            not restore_flags or edit.translationStale is None
        ):
            cue["translationStale"] = True
        if before and before.get("translation") != cue["translation"] and (
            not restore_flags or edit.translationEdited is None
        ):
            cue["translationEdited"] = cue["translation"] is not None
        if before.get("asrRunId") and any(before[key] != cue[key] for key in ("start", "end", "text")):
            cue["asrProtected"] = True
        merged.append({**before, **cue})
        if before.get("protectedRanges"):
            merged[-1]["protectedRanges"] = protection.reanchor(
                before["protectedRanges"], before["text"], cue["text"], row=len(merged) - 1,
            )
        if before.get("highlights"):
            merged[-1]["highlights"] = highlights.reanchor(before, cue["text"], len(merged) - 1)
    return merged, next_number


@app.put("/api/projects/{project_id}")
def save_project(
    project_id: str,
    edit: ProjectEdit,
    response: Response,
    if_match: Annotated[str | None, Header()] = None,
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    with runner.idle(project_id):
        project = store.read(project_id)
        expected = _expected_revision(project, if_match)
        fields: dict = {}
        if edit.name is not None:
            fields["name"] = edit.name.strip() or project["name"]
        if edit.cues is not None:
            cues, next_number = _merge_cues(project, edit.cues, edit.restoreCueFlags)
            fields.update(cues=cues, nextCueNumber=next_number)
        if edit.displayMode is not None:
            fields["displayMode"] = edit.displayMode
        if edit.style is not None:
            fields["style"] = style.normalized(edit.style)
        store.update(project_id, expected=expected, actor="user", **fields)
        return _with_etag(response, store.read(project_id))


class ProtectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Browser selection offsets (UTF-16 code units) in the Cue text the user saw.
    start: int
    end: int
    text: str


def _protect(project_id: str, cue_id: str, if_match: str | None, store: ProjectStore, runner: JobRunner,
             change: Callable[[dict, int], list[dict]], response: Response) -> dict:
    with runner.idle(project_id):
        project = store.read(project_id)
        expected = _expected_revision(project, if_match)
        cues = project.get("cues") or []
        row = next((i for i, c in enumerate(cues) if c["id"] == cue_id), None)
        if row is None:
            raise HTTPException(404, "Cue not found")
        try:
            ranges = change(cues[row], row)
        except protection.ProtectionError as error:
            raise HTTPException(422, str(error)) from None
        cues = [{**c, "protectedRanges": ranges} if i == row else c for i, c in enumerate(cues)]
        store.update(project_id, expected=expected, actor="user", cues=cues)
        return _with_etag(response, store.read(project_id))


@app.post("/api/projects/{project_id}/cues/{cue_id}/protections", status_code=201)
def protect_text(
    project_id: str,
    cue_id: str,
    request: ProtectionRequest,
    response: Response,
    if_match: Annotated[str | None, Header()] = None,
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    def add(cue: dict, row: int) -> list[dict]:
        if cue["text"] != request.text:
            raise protection.ProtectionError("The Cue text changed. Select the text again")
        existing = cue.get("protectedRanges", [])
        if len(existing) >= protection.MAX_PROTECTIONS:
            raise protection.ProtectionError("This Cue has too many protected ranges")
        start, end = protection.from_utf16(cue["text"], request.start, request.end)
        if protection.overlaps(existing, start, end):
            raise protection.ProtectionError("The selection overlaps text that is already protected")
        made = protection.make(cue["id"], row, cue["text"], start, end, f"p_{secrets.token_hex(4)}")
        return sorted([*existing, made], key=lambda p: p["start"])

    return _protect(project_id, cue_id, if_match, store, runner, add, response)


@app.delete("/api/projects/{project_id}/cues/{cue_id}/protections/{protection_id}")
def unlock_text(
    project_id: str,
    cue_id: str,
    protection_id: str,
    response: Response,
    if_match: Annotated[str | None, Header()] = None,
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    def remove(cue: dict, row: int) -> list[dict]:
        existing = cue.get("protectedRanges", [])
        if all(p["id"] != protection_id for p in existing):
            raise HTTPException(404, "Protection not found")
        return [p for p in existing if p["id"] != protection_id]

    return _protect(project_id, cue_id, if_match, store, runner, remove, response)


class HighlightRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Browser selection offsets (UTF-16 code units) in the Cue text the user saw.
    start: int
    end: int
    text: str
    kind: Literal["span", "plain"] = "span"
    importance: int | None = None
    properties: dict[str, Any] = {}


class HighlightChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    importance: int | None = None
    # A value locks the property on this highlight; null unlocks it.
    properties: dict[str, Any] = {}


class PlainCaptionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Must equal the manual choices the review listed, so none is discarded unseen.
    confirmCount: int


def _edit_cue(project_id: str, cue_id: str, if_match: str | None, store: ProjectStore, runner: JobRunner,
              change: Callable[[dict, int], dict], response: Response) -> dict:
    """One revision (one Undo step) that sets the fields `change` returns on one Cue."""
    with runner.idle(project_id):
        project = store.read(project_id)
        expected = _expected_revision(project, if_match)
        cues = project.get("cues") or []
        row = next((i for i, c in enumerate(cues) if c["id"] == cue_id), None)
        if row is None:
            raise HTTPException(404, "Cue not found")
        fields = change(cues[row], row)
        cues = [{**c, **fields} if i == row else c for i, c in enumerate(cues)]
        store.update(project_id, expected=expected, actor="user", cues=cues)
        return _with_etag(response, store.read(project_id))


def _cue_for_review(project_id: str, cue_id: str, store: ProjectStore) -> dict:
    cue = next((c for c in store.read(project_id).get("cues") or [] if c["id"] == cue_id), None)
    if cue is None:
        raise HTTPException(404, "Cue not found")
    return cue


@app.get("/api/projects/{project_id}/cues/{cue_id}/highlights")
def review_highlights(project_id: str, cue_id: str, store: ProjectStore = Depends(get_store)) -> dict:
    """Every manual highlight choice on a Cue."""
    return highlights.review(_cue_for_review(project_id, cue_id, store))


@app.post("/api/projects/{project_id}/cues/{cue_id}/highlights", status_code=201)
def add_highlight(
    project_id: str, cue_id: str, request: HighlightRequest, response: Response,
    if_match: Annotated[str | None, Header()] = None,
    store: ProjectStore = Depends(get_store), runner: JobRunner = Depends(get_runner),
) -> dict:
    def add(cue: dict, row: int) -> dict:
        existing = cue.get("highlights") or []
        if len(existing) >= highlights.MAX_HIGHLIGHTS:
            raise highlights.InvalidHighlight("This Cue has too many manual highlights")
        start, end = highlights.selection(cue, request.start, request.end, request.text)
        if highlights.overlapping(cue, start, end):
            raise highlights.InvalidHighlight("The selection overlaps a manual highlight. Change that one instead")
        properties = highlights.check_properties(request.properties)
        highlights.check_plain(request.kind, properties, request.importance)
        made = highlights.make(
            cue, row, start, end, request.kind, highlights.check_importance(request.importance), properties,
        )
        return {"highlights": sorted([*existing, made], key=lambda h: h["start"]), "plainCaption": False}

    return _edit_cue(project_id, cue_id, if_match, store, runner, add, response)


@app.patch("/api/projects/{project_id}/cues/{cue_id}/highlights/{highlight_id}")
def change_highlight(
    project_id: str, cue_id: str, highlight_id: str, request: HighlightChange, response: Response,
    if_match: Annotated[str | None, Header()] = None,
    store: ProjectStore = Depends(get_store), runner: JobRunner = Depends(get_runner),
) -> dict:
    def change(cue: dict, row: int) -> dict:
        target = highlights.find(cue, highlight_id)
        if target["flagged"]:
            raise highlights.InvalidHighlight("The highlighted words were edited. Reset it and select the text again")
        highlights.check_plain(target["kind"], request.properties, request.importance)
        updated = {**target, "properties": highlights.merge_properties(
            target["properties"], highlights.check_properties(request.properties),
        )}
        updated.pop("agent", None)
        if request.importance is not None:
            updated["importance"] = highlights.check_importance(request.importance)
        return {"highlights": [updated if h["id"] == highlight_id else h for h in cue["highlights"]]}

    return _edit_cue(project_id, cue_id, if_match, store, runner, change, response)


@app.delete("/api/projects/{project_id}/cues/{cue_id}/highlights/{highlight_id}")
def reset_highlight(
    project_id: str, cue_id: str, highlight_id: str, response: Response,
    if_match: Annotated[str | None, Header()] = None,
    store: ProjectStore = Depends(get_store), runner: JobRunner = Depends(get_runner),
) -> dict:
    """Local reset: drop one manual highlight, so the automatic emphasis there is back."""
    def reset(cue: dict, row: int) -> dict:
        highlights.find(cue, highlight_id)
        return {"highlights": [h for h in cue["highlights"] if h["id"] != highlight_id]}

    return _edit_cue(project_id, cue_id, if_match, store, runner, reset, response)


@app.patch("/api/projects/{project_id}/cues/{cue_id}/highlight-style")
def change_cue_highlight_style(
    project_id: str, cue_id: str, request: HighlightChange, response: Response,
    if_match: Annotated[str | None, Header()] = None,
    store: ProjectStore = Depends(get_store), runner: JobRunner = Depends(get_runner),
) -> dict:
    """Lock properties for every highlight of the Cue; null unlocks one."""
    def change(cue: dict, row: int) -> dict:
        if request.importance is not None:
            raise highlights.InvalidHighlight("Importance belongs to one highlight")
        merged = highlights.merge_properties(
            cue.get("highlightStyle") or {}, highlights.check_properties(request.properties),
        )
        return {"highlightStyle": merged}

    return _edit_cue(project_id, cue_id, if_match, store, runner, change, response)


@app.post("/api/projects/{project_id}/cues/{cue_id}/plain-caption")
def restore_plain_caption(
    project_id: str, cue_id: str, request: PlainCaptionRequest, response: Response,
    if_match: Annotated[str | None, Header()] = None,
    store: ProjectStore = Depends(get_store), runner: JobRunner = Depends(get_runner),
) -> dict:
    """Return a Cue to an ordinary caption, discarding its manual choices once the user has seen them."""
    def plain(cue: dict, row: int) -> dict:
        count = highlights.manual_choices(cue)
        if request.confirmCount != count:
            raise highlights.ReviewRequired(f"Review the {count} manual choices first, then confirm that count")
        return {"highlights": [], "highlightStyle": {}, "plainCaption": True}

    return _edit_cue(project_id, cue_id, if_match, store, runner, plain, response)


@app.delete("/api/projects/{project_id}/cues/{cue_id}/plain-caption")
def restore_highlights(
    project_id: str, cue_id: str, response: Response,
    if_match: Annotated[str | None, Header()] = None,
    store: ProjectStore = Depends(get_store), runner: JobRunner = Depends(get_runner),
) -> dict:
    """Leave plain-caption mode so the automatic emphasis shows again."""
    return _edit_cue(project_id, cue_id, if_match, store, runner, lambda cue, row: {"plainCaption": False}, response)


class AlignmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    language: Literal["zh", "en", "ja", "ko"] | None = None


@app.get("/api/projects/{project_id}/alignment")
def read_alignment(
    project_id: str, store: ProjectStore = Depends(get_store), settings: Settings = Depends(get_settings),
) -> dict:
    """Per Cue: aligned, fallback or stale, and whether fine cuts may rely on it."""
    cues = store.read(project_id).get("cues") or []
    return {"cues": alignment.states(cues, providers.ProviderRegistry(settings).model("alignment"))}


@app.post("/api/projects/{project_id}/cues/{cue_id}/alignment")
def align_cue(
    project_id: str,
    cue_id: str,
    request: AlignmentRequest,
    if_match: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
    gateway: AIGateway = Depends(get_gateway),
) -> dict:
    """Ask for word times. A refusal, failure or unreliable reply leaves the
    static-only fallback: no word timing, and no automatic fine cuts."""
    project = store.read(project_id)
    _expected_revision(project, if_match)
    cue = next((c for c in project.get("cues") or [] if c["id"] == cue_id), None)
    if cue is None:
        raise HTTPException(404, "Cue not found")
    if not project["video"]["hasAudio"]:
        raise HTTPException(422, "This video has no audio track to align")
    model = providers.ProviderRegistry(settings).model("alignment")
    scoped = gateway.for_project(project_ai.ProjectAI(store.ai_database(project_id), settings)) \
        if isinstance(gateway, IAIGateway) else gateway
    result = alignment.request(settings, store, scoped, project_id, cue, request.language)
    if "error" in result:  # nothing was learned about this text; keep what is stored
        return alignment.fallback(result["error"])
    with runner.idle(project_id):
        current = store.read(project_id)
        expected = _expected_revision(current, if_match)
        cues = alignment.apply(current.get("cues") or [], cue_id, result, model)
        store.update(project_id, expected=expected, actor="system", kind="alignment", cues=cues)
    return result

@app.post("/api/projects/{project_id}/history/{direction}")
def move_history(
    project_id: str,
    direction: Literal["undo", "redo"],
    response: Response,
    if_match: Annotated[str | None, Header()] = None,
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    with runner.idle(project_id):
        expected = _expected_revision(store.read(project_id), if_match)
        return _with_etag(response, store.move_history(project_id, direction, expected))


@app.delete("/api/projects/{project_id}", status_code=204)
def delete_project(
    project_id: str,
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> None:
    with runner.idle(project_id, allow_draft_job=False):
        store.delete(project_id)


@app.post("/api/projects/{project_id}/polish/review")
def review_polish(
    project_id: str,
    decision: polish.Review,
    response: Response,
    if_match: Annotated[str | None, Header()] = None,
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    with runner.idle(project_id):
        expected = _expected_revision(store.read(project_id), if_match)
        return _with_etag(response, polish.review(store, project_id, decision, expected))


@app.get("/api/projects/{project_id}/runs")
def list_asr_runs(project_id: str, store: ProjectStore = Depends(get_store)) -> dict:
    return asr_runs.list_runs(store, project_id)


@app.get("/api/projects/{project_id}/runs/{run_id}/diff")
def compare_asr_run(
    project_id: str, run_id: str, revisionId: str, baseRunId: str | None = None,
    store: ProjectStore = Depends(get_store),
) -> dict:
    return asr_runs.comparison(store, project_id, run_id, revisionId, baseRunId)


@app.post("/api/projects/{project_id}/runs/{run_id}/apply")
def apply_asr_run(
    project_id: str,
    run_id: str,
    decision: asr_runs.Apply,
    response: Response,
    if_match: Annotated[str | None, Header()] = None,
    idempotency_key: Annotated[str | None, Header(max_length=128)] = None,
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    if not idempotency_key or not idempotency_key.strip():
        raise HTTPException(428, "Provide an Idempotency-Key for the ASR review")
    if not if_match or not (if_match.startswith('"') and if_match.endswith('"')):
        raise HTTPException(428, "Provide the reviewed revision in If-Match")
    with runner.idle(project_id):
        result = asr_runs.apply(store, project_id, run_id, if_match[1:-1], idempotency_key, decision)
        return _with_etag(response, result)


class ProjectJob(BaseModel):
    draftId: None = None


class GenerateJob(ProjectJob):
    type: Literal["generate"]
    params: generate.GenerateParams = generate.GenerateParams()


class TranslateJob(BaseModel):
    type: Literal["translate"]
    params: translate.TranslateParams
    draftId: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)] | None = None


class RenderJob(ProjectJob):
    type: Literal["render"]
    params: render.RenderParams = render.RenderParams()


class PolishParams(BaseModel):
    pass


class PolishJob(ProjectJob):
    type: Literal["polish"]
    params: PolishParams = PolishParams()


class AnalyzeVisualJob(ProjectJob):
    type: Literal["analyzeVisual"]
    params: frames.FrameParams = frames.FrameParams()


class CorrectJob(ProjectJob):
    type: Literal["correct"]
    params: corrections.CorrectParams = corrections.CorrectParams()


class SemanticsJob(ProjectJob):
    type: Literal["semantics"]
    params: semantics.SemanticsParams = semantics.SemanticsParams()


class LinkHighlightsJob(ProjectJob):
    type: Literal["linkHighlights"]
    params: bilingual.LinkParams = bilingual.LinkParams()


JobRequest = Annotated[GenerateJob | TranslateJob | RenderJob | PolishJob | AnalyzeVisualJob | CorrectJob | SemanticsJob | LinkHighlightsJob, Field(discriminator="type")]
_JOB_REQUEST = TypeAdapter(JobRequest)


def _job_steps(
    project_id: str, request: JobRequest, settings: Settings, store: ProjectStore, gateway: AIGateway,
    resume_step: str | None = None,
    scope: str | None = None,
) -> list[Step]:
    if not isinstance(request, RenderJob) and isinstance(gateway, IAIGateway):
        gateway = gateway.for_project(project_ai.ProjectAI(store.ai_database(project_id), settings))
    if isinstance(request, AnalyzeVisualJob):
        return frames.steps(settings, store, gateway, project_id, request.params)
    if isinstance(request, CorrectJob):
        return corrections.steps(store, gateway, project_id, request.params)
    if isinstance(request, SemanticsJob):
        return semantics.steps(store, gateway, project_id, request.params, settings.llm_model)
    if isinstance(request, LinkHighlightsJob):
        return bilingual.steps(store, gateway, project_id, request.params, settings.llm_model)
    if isinstance(request, GenerateJob):
        return generate.steps(settings, store, gateway, project_id, request.params, resume_step, scope)
    if isinstance(request, TranslateJob):
        return translate.steps(store, gateway, project_id, request.params, settings.llm_model)
    if isinstance(request, PolishJob):
        return polish.steps(store, gateway, project_id)
    return render.steps(settings, store, project_id, request.params)


def _job_dependency(request: JobRequest, settings: Settings) -> str:
    dependencies = []
    if isinstance(request, GenerateJob):
        dependencies.extend((settings.api_base_url, settings.asr_model))
    if isinstance(request, AnalyzeVisualJob) and request.params.observe:
        dependencies.extend((settings.api_base_url, settings.vision_model))
    if isinstance(request, (TranslateJob, PolishJob, CorrectJob, SemanticsJob, LinkHighlightsJob)) or (
        isinstance(request, GenerateJob) and (request.params.target or request.params.correct or request.params.semantics)
    ):
        dependencies.extend((settings.api_base_url, settings.llm_model))
    return hashlib.sha256(json.dumps(dependencies).encode()).hexdigest()


def _job_settings(settings: Settings, gateway: AIGateway) -> Settings:
    if isinstance(gateway, IAIGateway):
        return replace(
            settings, asr_model=gateway.asr_model, llm_model=gateway.translation_model, vision_model=gateway.vision_model,
        )
    registry = providers.ProviderRegistry(settings)
    return replace(
        settings, asr_model=registry.model("asr"), llm_model=registry.model("translation"),
        vision_model=registry.model("vision"),
    )


@app.post("/api/projects/{project_id}/jobs", status_code=202)
def start_job(
    project_id: str,
    request: JobRequest,
    settings: Settings = Depends(get_settings),
    store: ProjectStore = Depends(get_store),
    gateway: AIGateway = Depends(get_gateway),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    settings = _job_settings(settings, gateway)
    return {"jobId": runner.start(
        store, project_id, request.type, request.params.model_dump(),
        _job_dependency(request, settings),
        lambda scope: _job_steps(project_id, request, settings, store, gateway, scope=scope),
        draft_id=request.draftId if isinstance(request, TranslateJob) else None,
    )}


@app.post("/api/jobs/{job_id}/{action}")
def control_job(
    job_id: str,
    action: Literal["retry", "resume", "pause", "cancel", "discard"],
    response: Response,
    settings: Settings = Depends(get_settings),
    store: ProjectStore = Depends(get_store),
    gateway: AIGateway = Depends(get_gateway),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    if action in ("pause", "cancel", "discard"):
        return runner.control(store, job_id, action)

    settings = _job_settings(settings, gateway)

    def build(project: dict) -> tuple[list[Step], str]:
        job = project["lastJob"]
        try:
            request = _JOB_REQUEST.validate_python(job)
        except ValidationError:
            raise JobNotRetryable("The saved Job settings are no longer supported; start a new Job") from None
        steps = _job_steps(project["id"], request, settings, store, gateway, job["step"], job.get("_scope"))
        return steps, _job_dependency(request, settings)

    response.status_code = 202
    return {"jobId": runner.restart(store, job_id, action, build)}


@app.get("/api/jobs/active")
def read_active_job(runner: JobRunner = Depends(get_runner)) -> dict | None:
    return runner.active()


@app.get("/api/jobs/{job_id}")
def read_job(
    job_id: str,
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    return runner.find(store, job_id)


@app.get("/api/projects/{project_id}/frames")
def browse_frames(
    project_id: str,
    startUs: Annotated[int | None, Query(ge=0)] = None,
    endUs: Annotated[int | None, Query(ge=0)] = None,
    store: ProjectStore = Depends(get_store),
) -> dict:
    """Frames in the half-open Source Time range, with their slides and playback links."""
    return frames.browse(store, project_id, startUs, endUs)


@app.get("/api/projects/{project_id}/candidates")
def list_candidates(
    project_id: str,
    grade: Literal["Strong", "Moderate", "Weak", "Rejected"] | None = None,
    type: Literal["term", "name", "homophone", "number", "other"] | None = None,
    status: Literal["pending", "inspect", "accepted", "rejected", "blocked"] | None = None,
    startUs: Annotated[int | None, Query(ge=0)] = None,
    endUs: Annotated[int | None, Query(ge=0)] = None,
    store: ProjectStore = Depends(get_store),
) -> dict:
    """Correction Candidates for review. They are suggestions only; no Cue is changed."""
    return corrections.list_candidates(
        store, project_id, grade=grade, type=type, status=status, start_us=startUs, end_us=endUs,
    )


@app.get("/api/projects/{project_id}/annotations")
def list_annotations(
    project_id: str,
    settings: Settings = Depends(get_settings),
    store: ProjectStore = Depends(get_store),
    gateway: AIGateway = Depends(get_gateway),
) -> dict:
    """Cached semantic roles, priorities and ranked spans per Cue. Reading makes no model call."""
    return semantics.read(store, project_id, _job_settings(settings, gateway).llm_model)


@app.get("/api/projects/{project_id}/semantic-style")
def semantic_style(
    project_id: str,
    preset: str = style.DEFAULT_PRESET,
    semanticStyle: str = semantic_styles.DEFAULT_SEMANTIC_STYLE,
    intensity: str = semantic_styles.DEFAULT_INTENSITY,
    highlight: str | None = None,
    linked: bool = True,
    settings: Settings = Depends(get_settings),
    store: ProjectStore = Depends(get_store),
    gateway: AIGateway = Depends(get_gateway),
) -> dict:
    """Emphasis spans per Cue for a Preset, Semantic Style and intensity. Reads cached annotations; no model call."""
    model = _job_settings(settings, gateway).llm_model
    # Left out, the highlighted rows follow the Project's saved Display Mode.
    mode = highlight or store.read(project_id).get("displayMode") or "original"
    return semantic_styles.apply(store, project_id, model, preset, semanticStyle, intensity, mode, linked)


@app.get("/api/projects/{project_id}/effects")
def word_effects(
    project_id: str,
    request: Request,
    preset: str = style.DEFAULT_PRESET,
    semanticStyle: str = semantic_styles.DEFAULT_SEMANTIC_STYLE,
    intensity: str = semantic_styles.DEFAULT_INTENSITY,
    effect: str = effects.DEFAULT_EFFECT,
    animate: bool = True,
    at: float | None = None,
    settings: Settings = Depends(get_settings),
    store: ProjectStore = Depends(get_store),
    gateway: AIGateway = Depends(get_gateway),
) -> dict:
    """Emphasis spans with a named effect and its word timing. Reads cached data; no model call, no render code."""
    effects.validate(effect, {name.lower() for name in request.query_params})
    model = _job_settings(settings, gateway).llm_model
    aligner = providers.ProviderRegistry(settings).model("alignment")
    return effects.plan(store, project_id, model, aligner, preset, semanticStyle, intensity, effect, animate, at)


@app.post("/api/projects/{project_id}/segmentation/preview")
def preview_segmentation(
    project_id: str, request: segmentation.Request, store: ProjectStore = Depends(get_store),
) -> dict:
    """Proposed Cue boundaries within the reading limits. Nothing changes until applied."""
    return segmentation.preview(store, project_id, request)


@app.post("/api/projects/{project_id}/segmentation/apply")
def apply_segmentation(
    project_id: str,
    decision: segmentation.Apply,
    response: Response,
    if_match: Annotated[str | None, Header()] = None,
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    """Commit the chosen boundaries of a preview as one Undo."""
    with runner.idle(project_id):
        expected = _expected_revision(store.read(project_id), if_match)
        return _with_etag(response, segmentation.apply(store, project_id, decision, expected))


@app.post("/api/projects/{project_id}/candidates/review")
def review_candidates(
    project_id: str,
    decision: corrections.Review,
    response: Response,
    if_match: Annotated[str | None, Header()] = None,
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    """Accept (after exact-count confirmation) or reject chosen candidates. Accepting is one Undo."""
    with runner.idle(project_id):
        expected = _expected_revision(store.read(project_id), if_match)
        return _with_etag(response, corrections.review(store, project_id, decision, expected))


@app.post("/api/projects/{project_id}/candidates/{candidate_id}/undo")
def undo_candidate(
    project_id: str,
    candidate_id: str,
    response: Response,
    if_match: Annotated[str | None, Header()] = None,
    store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    """Restore the original words of one accepted correction without touching later edits."""
    with runner.idle(project_id):
        expected = _expected_revision(store.read(project_id), if_match)
        return _with_etag(response, corrections.undo(store, project_id, candidate_id, expected))


class GlossaryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    entries: list | None = None
    csv: str | None = None
    expectedVersion: int | None = None

    @model_validator(mode="after")
    def _one_source(self) -> "GlossaryBody":
        if (self.entries is None) == (self.csv is None):
            raise ValueError("Send exactly one of entries or csv")
        return self


@app.get("/api/projects/{project_id}/glossary")
def read_glossary(
    project_id: str, format: Literal["json", "csv"] = "json", store: ProjectStore = Depends(get_store),
):
    document = glossary.read(store, project_id)
    if format == "csv":
        return Response(glossary.to_csv(document["items"]), media_type="text/csv; charset=utf-8")
    return document


@app.put("/api/projects/{project_id}/glossary")
def replace_glossary(project_id: str, body: GlossaryBody, store: ProjectStore = Depends(get_store)) -> dict:
    entries = glossary.parse_csv(body.csv) if body.csv is not None else body.entries
    return glossary.replace(store, project_id, entries, body.expectedVersion)


class ConversationBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(default="", max_length=200)


@app.get("/api/projects/{project_id}/conversations")
def list_conversations(project_id: str, store: ProjectStore = Depends(get_store)) -> dict:
    return assistant.list_conversations(store, project_id)


@app.post("/api/projects/{project_id}/conversations", status_code=201)
def create_conversation(
    project_id: str, body: ConversationBody | None = None, store: ProjectStore = Depends(get_store),
) -> dict:
    return assistant.create_conversation(store, project_id, body.title if body else "")


@app.get("/api/projects/{project_id}/conversations/{conversation_id}/messages")
def read_messages(
    project_id: str, conversation_id: str, after: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100),
    store: ProjectStore = Depends(get_store),
) -> dict:
    return assistant.read_messages(store, project_id, conversation_id, after, limit)


@app.get("/api/projects/{project_id}/conversations/{conversation_id}/target")
def read_target(
    project_id: str, conversation_id: str, after: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100),
    store: ProjectStore = Depends(get_store),
) -> dict:
    return assistant.target_page(store, project_id, conversation_id, after, limit)


@app.post("/api/projects/{project_id}/conversations/{conversation_id}/messages", status_code=201)
def send_message(
    project_id: str, conversation_id: str, body: assistant.MessageBody, store: ProjectStore = Depends(get_store),
    settings: Settings = Depends(get_settings), gateway: AIGateway = Depends(get_gateway),
) -> dict:
    if body.edit and not body.search:
        return agent.converse(store, settings, gateway, project_id, conversation_id, body)
    return assistant.send_message(store, project_id, conversation_id, body)


@app.post("/api/projects/{project_id}/conversations/{conversation_id}/tool-calls", status_code=201)
def run_tool_call(
    project_id: str, conversation_id: str, body: agent.ToolRequest, store: ProjectStore = Depends(get_store),
    settings: Settings = Depends(get_settings), runner: JobRunner = Depends(get_runner),
) -> dict:
    """One model tool call, native (`call`) or JSON fallback (`raw`), through the one registry."""
    with runner.idle(project_id):
        return agent.invoke(store, settings, project_id, conversation_id, body)


@app.post("/api/projects/{project_id}/conversations/{conversation_id}/approvals")
def approve_subtitle_edit(
    project_id: str, conversation_id: str, body: agent.Approval, store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    with runner.idle(project_id):
        return agent.approve(store, project_id, conversation_id, body)


def _plan_context(
    store: ProjectStore, settings: Settings, gateway: AIGateway, project_id: str, conversation_id: str,
) -> agent_plan.Context:
    assistant.read_messages(store, project_id, conversation_id, 0, 1)  # 404 for another Project's conversation
    return agent_plan.Context(store, settings, agent_plan.scoped_gateway(store, settings, project_id, gateway),
                              project_id, conversation_id)


@app.post("/api/projects/{project_id}/conversations/{conversation_id}/plans", status_code=201)
def create_plan(
    project_id: str, conversation_id: str, body: agent_plan.PlanRequest, store: ProjectStore = Depends(get_store),
    settings: Settings = Depends(get_settings), gateway: AIGateway = Depends(get_gateway),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    """Stage a compound edit from typed steps. Nothing is written until the user approves the plan."""
    ctx = _plan_context(store, settings, gateway, project_id, conversation_id)
    message = assistant.MessageBody(
        text="plan", revisionId=body.revisionId, draftId=body.draftId, target=body.target, scope=body.scope,
        playheadUs=body.playheadUs,
    )
    with runner.idle(project_id):
        state = assistant.turn_state(store, project_id, conversation_id, message)
        resolved = assistant.resolve_target(state["project"], message, state["prior"], state["draftChanged"])
        if resolved["status"] != "resolved":
            raise agent_plan.InvalidPlan("NEEDS_INPUT", f"Say which Cues the plan covers ({resolved['reason']})")
        return agent_plan.create(
            ctx, state["project"], request=body.request, scope=resolved.get("scope"),
            cue_ids=[cue["id"] for cue in resolved["cues"]], specs=body.steps, draft=state["context"]["draft"],
            draft_id=state["draftId"],
        )


@app.get("/api/projects/{project_id}/conversations/{conversation_id}/plans/{plan_id}")
def read_plan(
    project_id: str, conversation_id: str, plan_id: str, store: ProjectStore = Depends(get_store),
    settings: Settings = Depends(get_settings), gateway: AIGateway = Depends(get_gateway),
) -> dict:
    return agent_plan.read(_plan_context(store, settings, gateway, project_id, conversation_id), plan_id)


@app.post("/api/projects/{project_id}/conversations/{conversation_id}/plans/{plan_id}/actions")
def act_on_plan(
    project_id: str, conversation_id: str, plan_id: str, body: agent_plan.ActionRequest,
    store: ProjectStore = Depends(get_store), settings: Settings = Depends(get_settings),
    gateway: AIGateway = Depends(get_gateway), runner: JobRunner = Depends(get_runner),
) -> dict:
    """Select cuts, retry, resume, remove a step, revalidate, discard or commit. Only the user approves."""
    ctx = _plan_context(store, settings, gateway, project_id, conversation_id)
    with runner.idle(project_id):
        return agent_plan.act(ctx, plan_id, body.do)


@app.get("/api/projects/{project_id}/conversations/{conversation_id}/plans/{plan_id}/reversal")
def preview_reversal(
    project_id: str, conversation_id: str, plan_id: str, stepIds: Annotated[list[str] | None, Query()] = None,
    store: ProjectStore = Depends(get_store), settings: Settings = Depends(get_settings),
    gateway: AIGateway = Depends(get_gateway),
) -> dict:
    """The steps of a committed plan and, for chosen steps, what reversing them would change."""
    ctx = _plan_context(store, settings, gateway, project_id, conversation_id)
    return agent_reversal.public(agent_reversal.preview(ctx, plan_id, stepIds))


@app.post("/api/projects/{project_id}/conversations/{conversation_id}/plans/{plan_id}/reversal")
def reverse_plan_steps(
    project_id: str, conversation_id: str, plan_id: str, body: agent_reversal.ReversalRequest,
    store: ProjectStore = Depends(get_store), settings: Settings = Depends(get_settings),
    gateway: AIGateway = Depends(get_gateway), runner: JobRunner = Depends(get_runner),
) -> dict:
    """Reverse chosen steps (or all of them) as one new revision. Only the user approves."""
    ctx = _plan_context(store, settings, gateway, project_id, conversation_id)
    with runner.idle(project_id):
        return agent_reversal.reverse(ctx, plan_id, body)


@app.post("/api/projects/{project_id}/conversations/{conversation_id}/exports", status_code=201)
def propose_export(
    project_id: str, conversation_id: str, body: agent_export.ExportRequest, store: ProjectStore = Depends(get_store),
) -> dict:
    """Show what an export would produce. Nothing is written until the user approves the card."""
    assistant.read_messages(store, project_id, conversation_id, 0, 1)
    return agent_export.propose(store, project_id, conversation_id, body)


@app.post("/api/projects/{project_id}/conversations/{conversation_id}/exports/approve")
def approve_export(
    project_id: str, conversation_id: str, body: agent_export.ExportApproval, store: ProjectStore = Depends(get_store),
    settings: Settings = Depends(get_settings), gateway: AIGateway = Depends(get_gateway),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    assistant.read_messages(store, project_id, conversation_id, 0, 1)
    job_settings = _job_settings(settings, gateway)

    def start_render(mode: str) -> str:
        request = RenderJob(type="render", params=render.RenderParams(displayMode=cast(subtitles.DisplayMode, mode)))
        return runner.start(
            store, project_id, request.type, request.params.model_dump(), _job_dependency(request, job_settings),
            lambda scope: _job_steps(project_id, request, job_settings, store, gateway, scope=scope),
        )

    return agent_export.approve(store, job_settings, project_id, conversation_id, body, start_render)


@app.get("/api/projects/{project_id}/conversations/{conversation_id}/exports/{message_id}")
def read_export(
    project_id: str, conversation_id: str, message_id: str, store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> dict:
    assistant.read_messages(store, project_id, conversation_id, 0, 1)
    return agent_export.read(store, project_id, conversation_id, message_id, lambda job: runner.find(store, job))


@app.get("/api/projects/{project_id}/conversations/{conversation_id}/exports/{message_id}/download")
def download_export(
    project_id: str, conversation_id: str, message_id: str, store: ProjectStore = Depends(get_store),
    runner: JobRunner = Depends(get_runner),
) -> Response:
    assistant.read_messages(store, project_id, conversation_id, 0, 1)
    done = agent_export.download(store, project_id, conversation_id, message_id, lambda job: runner.find(store, job))
    headers = _attachment(done["filename"])
    if "content" in done:
        return Response(done["content"], media_type=done["mediaType"], headers=headers)
    path, _ = render.video(store, project_id)
    return FileResponse(path, media_type="video/mp4", headers=headers)


@app.delete("/api/projects/{project_id}/conversations/{conversation_id}", status_code=204)
def delete_conversation(project_id: str, conversation_id: str, store: ProjectStore = Depends(get_store)) -> Response:
    assistant.delete_conversation(store, project_id, conversation_id)
    return Response(status_code=204)


@app.get("/api/projects/{project_id}/frames/{frame_id}/image")
def frame_image(project_id: str, frame_id: str, store: ProjectStore = Depends(get_store)) -> FileResponse:
    return FileResponse(frames.image(store, project_id, frame_id), media_type="image/jpeg")


@app.get("/api/projects/{project_id}/evidence/{evidence_id}")
def read_evidence(
    project_id: str, evidence_id: str,
    settings: Settings = Depends(get_settings), store: ProjectStore = Depends(get_store),
) -> dict:
    """Text and context read from one slide, with regions only where reported and the fallback used, if any."""
    return frames.read_evidence(settings, store, project_id, evidence_id)


@app.get("/api/projects/{project_id}/video")
def stream_video(project_id: str, store: ProjectStore = Depends(get_store)) -> FileResponse:
    path, media_type = store.video(project_id)
    return FileResponse(path, media_type=media_type)


def _attachment(filename: str) -> dict:
    # Percent-encoded so non-ASCII Project names survive the latin-1 header.
    name = quote(filename)
    return {"Content-Disposition": f"attachment; filename=\"{name}\"; filename*=UTF-8''{name}"}


@app.get("/api/projects/{project_id}/export/{kind}")
def export_subtitles(
    project_id: str,
    kind: Literal["srt", "vtt", "ass"],
    mode: subtitles.DisplayMode = "original",
    options: render.CaptionOptions = Depends(),
    store: ProjectStore = Depends(get_store),
    settings: Settings = Depends(get_settings),
    gateway: AIGateway = Depends(get_gateway),
) -> Response:
    project = store.read(project_id)
    if kind == "ass":
        content = render.captions(_job_settings(settings, gateway), store, project_id, project, mode, options)
        media_type = ass.MEDIA_TYPE
    else:
        content = subtitles.render(project.get("cues") or [], kind, mode, project["style"]["order"])
        media_type = subtitles.MEDIA_TYPES[kind]
    return Response(content, media_type=media_type, headers=_attachment(subtitles.filename(project, kind, mode)))


class PrecisePreviewQuery(render.RenderParams):
    at: float = Field(ge=0, allow_inf_nan=False)


@app.get("/api/projects/{project_id}/caption-spans")
def caption_spans(
    project_id: str, params: Annotated[render.RenderParams, Query()],
    store: ProjectStore = Depends(get_store), settings: Settings = Depends(get_settings),
    gateway: AIGateway = Depends(get_gateway),
) -> dict:
    project = store.read(project_id)
    mode = params.displayMode or project.get("displayMode") or "original"
    return render.caption_spans(_job_settings(settings, gateway), store, project_id, project, mode, params)


@app.get("/api/projects/{project_id}/precise-preview")
def precise_caption_preview(
    project_id: str, params: Annotated[PrecisePreviewQuery, Query()],
    store: ProjectStore = Depends(get_store), settings: Settings = Depends(get_settings),
    gateway: AIGateway = Depends(get_gateway),
) -> Response:
    content, start = render.precise_preview(_job_settings(settings, gateway), store, project_id, params.at, params)
    return Response(content, media_type="video/mp4", headers={"X-Preview-Start": str(start), "Cache-Control": "no-store"})


class EditProxyQuery(render.RenderParams):
    # Preview Time window in µs; left out, the whole edit.
    startUs: int | None = Field(default=None, ge=0, le=2**53 - 1)
    endUs: int | None = Field(default=None, ge=0, le=2**53 - 1)

    @model_validator(mode="after")
    def window_is_whole(self) -> "EditProxyQuery":
        if (self.startUs is None) != (self.endUs is None):
            raise ValueError("Give both startUs and endUs, or neither")
        return self


@app.get("/api/projects/{project_id}/timeline/joins")
def read_joins(project_id: str, response: Response, store: ProjectStore = Depends(get_store)) -> dict:
    project = store.read(project_id)
    edl = timeline.Timeline.from_project(project)
    return _with_etag(response, {
        "joins": edl.joins(), "previewDurationSec": edl.preview_us / timeline.MICROSECONDS,
        "revisionId": project.get("revisionId"),
    })


@app.get("/api/projects/{project_id}/timeline/proxy")
def edit_proxy(
    project_id: str, params: Annotated[EditProxyQuery, Query()],
    store: ProjectStore = Depends(get_store), settings: Settings = Depends(get_settings),
    gateway: AIGateway = Depends(get_gateway),
) -> Response:
    window = None if params.startUs is None or params.endUs is None else (params.startUs, params.endUs)
    content, start = render.edit_proxy(_job_settings(settings, gateway), store, project_id, window, params)
    return Response(content, media_type="video/mp4", headers={"X-Preview-Start-Us": str(start), "Cache-Control": "no-store"})


@app.get("/api/projects/{project_id}/render")
def download_render(project_id: str, store: ProjectStore = Depends(get_store)) -> FileResponse:
    path, mode = render.video(store, project_id)
    name = subtitles.filename(store.read(project_id), "mp4", mode)
    return FileResponse(path, media_type="video/mp4", headers=_attachment(name))


# Mounted last so every /api route above wins. Present in the container image
# (built frontend); absent in local dev, where Vite serves the UI.
_FRONTEND = REPO_ROOT / "frontend" / "dist"
if _FRONTEND.is_dir():
    app.mount("/", StaticFiles(directory=_FRONTEND, html=True), name="frontend")
