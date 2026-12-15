"""Run one background Job at a time and persist progress at safe boundaries."""

import hashlib
import json
import logging
import secrets
import shutil
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from app import diagnostics, projectdb
from app.projects import ProjectStore, RevisionConflict
from app.media import MediaError
from app.project_paths import job_scratch, project_path, render_outputs

log = logging.getLogger(__name__)


class JobBusy(Exception):
    pass


class JobNotFound(Exception):
    pass


class JobNotRetryable(Exception):
    pass


class JobError(Exception):
    """A step failed for a reason the user can act on; the message is shown to them."""


class _Stopped(Exception):
    """The worker reached a pause or cancellation boundary."""


def public_job(job: dict) -> dict:
    return {key: value for key, value in job.items() if not key.startswith("_")}


def _inputs(project: dict, kind: str) -> str:
    extra = {
        "generate": ("sourceLang", "originalAsrFile", "nextCueNumber", "targetLang"),
        "translate": ("targetLang",),
        "polish": (),
        "render": ("style", "displayMode", "targetLang", "cutIntervals"),
    }.get(kind, ())
    content = [project.get(key) for key in ("video", "cues", *extra)]
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


class BatchCheckpoint(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    version: Literal[1]
    value: dict[str, str] | Literal[True]


class Report:
    """Report progress and save work before dispatching the next batch."""

    def __init__(self, store: ProjectStore, project_id: str, job: dict, lock: threading.Lock) -> None:
        self._store = store
        self._project_id = project_id
        self._job = job
        self._lock = lock

    def project(self) -> dict:
        if self._job.get("draftId"):
            return projectdb.read_revision(
                self._store.drafts(self._project_id).path, self._job["baseRevisionId"],
            )
        return self._store.read(self._project_id)

    @property
    def scope(self) -> str | None:
        return self._job.get("_scope")

    @property
    def fields(self) -> dict:
        return self._job.get("_fields", {})

    def saved(self, key: str) -> dict[str, str] | Literal[True] | None:
        raw = self._job.get("_checkpoints", {}).get(key)
        if raw is None:
            return None
        try:
            return BatchCheckpoint.model_validate(raw).value
        except ValidationError:
            return None

    def check(self) -> None:
        with self._lock:
            if self._job["status"] != "running":
                raise _Stopped

    def __call__(self, progress: float, message: str) -> None:
        self._save(progress, message)

    def checkpoint(self, key: str, value: dict[str, str] | Literal[True], *, progress: float, message: str) -> None:
        self._save(progress, message, key, BatchCheckpoint(version=1, value=value))

    def _save(self, progress: float, message: str, key: str = "", checkpoint: BatchCheckpoint | None = None) -> None:
        with self._lock:
            if self._job["status"] == "cancelled":
                raise _Stopped
            if checkpoint is not None:
                self._job.setdefault("_checkpoints", {})[key] = checkpoint.model_dump()
            self._job.update(progress=progress, message=message)
            self._store.update(self._project_id, lastJob=self._job)


@dataclass(frozen=True)
class StepResult:
    project_fields: dict
    message: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class Step:
    name: str
    message: str
    run: Callable[[Report], str | StepResult | None]


class JobRunner:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active: tuple[str, dict] | None = None

    def start(
        self, store: ProjectStore, project_id: str, kind: str, params: dict,
        dependency: str, build: Callable[[str], list[Step]], *, draft_id: str | None = None,
    ) -> str:
        with self._lock:
            self._require_available()
            project = self._settle(store, store.read(project_id))
            previous = project.get("lastJob") or {}
            if previous.get("status") in ("paused", "interrupted"):
                raise JobBusy("Resume or discard this Project's saved Job first")
            job_id = f"j_{secrets.token_hex(6)}"
            steps = build(job_id)
            job = {
                "id": job_id,
                "type": kind,
                "params": params,
                "_scope": job_id,
                "_revision": project.get("revisionId"),
                "_inputs": _inputs(project, kind),
                "_dependency": dependency,
                "progress": 0.0,
                "message": steps[0].message,
            }
            if draft_id is not None:
                job["draftId"] = draft_id
            self._launch(store, project_id, job, steps)
            self._remove_scratch(store, project_id, previous)
            return job_id

    def restart(
        self, store: ProjectStore, job_id: str, action: Literal["retry", "resume"],
        build: Callable[[dict], tuple[list[Step], str]],
    ) -> str:
        with self._lock:
            self._require_available()
            project = self._settle(store, self._project_for_job(store, job_id))
            job = project["lastJob"]
            allowed = ("failed",) if action == "retry" else ("paused", "interrupted")
            if job["status"] not in allowed or "params" not in job:
                raise JobNotRetryable(f"This Job cannot {action}")
            inputs = _inputs(project, job["type"])
            if (not job.get("draftId") and action == "resume" and "_revision" in job and job["_revision"] != project.get("revisionId")
                    and job.get("_inputs") != inputs):
                raise JobNotRetryable("The Project changed since this Job started. Discard it and start a new Job.")
            steps, dependency = build(project)
            if "_dependency" in job and job["_dependency"] != dependency:
                raise JobNotRetryable("The processing settings changed. Start a new Job with the current settings.")
            for index, step in enumerate(steps):
                if step.name == job["step"]:
                    if not job.get("draftId") and action == "retry" and job.get("_revision") != project.get("revisionId"):
                        if step.name not in ("translate", "polish", "render", "correct_summary", "correct", "semantics"):
                            raise JobNotRetryable("The Project changed since this Job started. Start a new Job.")
                        job.pop("_checkpoints", None)
                    if not job.get("draftId"):
                        job["_revision"] = project.get("revisionId")
                        job["_inputs"] = inputs
                    self._launch(store, project["id"], job, steps[index:], restarting=True)
                    return job_id
            raise JobNotRetryable("The saved step is no longer available. Start a new Job.")

    def control(
        self, store: ProjectStore, job_id: str, action: Literal["pause", "cancel", "discard"],
    ) -> dict:
        with self._lock:
            project = self._settle(store, self._project_for_job(store, job_id))
            project_id = project["id"]
            job = project["lastJob"]
            active = self._active
            if active and active[0] == project_id and active[1]["id"] == job_id:
                job = active[1]
            allowed, status = {
                "pause": (("running",), "pausing"),
                "cancel": (("running", "pausing", "paused"), "cancelled"),
                "discard": (("paused", "interrupted"), "cancelled"),
            }[action]
            if job["status"] not in allowed:
                raise JobNotRetryable(f"This Job cannot {action}")
            updated = {**job, "status": status}
            if status == "cancelled":
                updated = {**public_job(updated), "message": "Cancelled"}
            store.update(project_id, lastJob=updated)
            job.update(status=status)
            if status == "cancelled" and (not active or job is not active[1]):
                self._remove_scratch(store, project_id, job, remove_render=True)
            return public_job(updated)

    def _require_available(self) -> None:
        if self._active:
            raise JobBusy("Another Job is still running; wait for it to finish")

    def active(self) -> dict | None:
        with self._lock:
            if self._active and self._active[1]["status"] in ("running", "pausing"):
                project_id, job = self._active
                return {"projectId": project_id, "job": public_job(job)}
        return None

    def _launch(
        self, store: ProjectStore, project_id: str, job: dict, steps: list[Step], *, restarting: bool = False,
    ) -> None:
        job.update(status="running", step=steps[0].name, error=None)
        if job.get("draftId"):
            store.drafts(project_id).begin_job(job, restarting=restarting)
        else:
            store.update(project_id, lastJob=job)
        self._active = (project_id, job)
        try:
            threading.Thread(target=self._run, args=(store, project_id, job, steps), daemon=True).start()
        except BaseException:
            self._active = None
            raise

    @contextmanager
    def idle(self, project_id: str, *, allow_draft_job: bool = True) -> Iterator[None]:
        """Hold off new Jobs while the caller changes a Project that has none running."""
        with self._lock:
            if (self._active and self._active[0] == project_id
                    and (not allow_draft_job or not self._active[1].get("draftId"))):
                raise JobBusy("A Job is running on this Project; wait for it to finish")
            yield

    def settle(self, store: ProjectStore, project: dict) -> dict:
        """Persist interruption when a saved Job has no worker after a restart."""
        if (project.get("lastJob") or {}).get("status") in ("running", "pausing"):
            with self._lock:
                project = self._settle(store, store.read(project["id"]))
        if job := project.get("lastJob"):
            return {**project, "lastJob": public_job(job)}
        return project

    def _settle(self, store: ProjectStore, project: dict) -> dict:
        job = project.get("lastJob") or {}
        if job.get("status") in ("running", "pausing"):
            if self._active and self._active[1]["id"] == job["id"]:
                return project
            job.update(status="interrupted", error=None)
            store.update(project["id"], lastJob=job)
        return project

    def find(self, store: ProjectStore, job_id: str) -> dict:
        job = self.settle(store, self._project_for_job(store, job_id))["lastJob"]
        if job["id"] != job_id:
            raise JobNotFound(f"Unknown Job {job_id}")
        return job

    def _project_for_job(self, store: ProjectStore, job_id: str) -> dict:
        for project in store.list():
            if (project.get("lastJob") or {}).get("id") == job_id:
                return project
        raise JobNotFound(f"Unknown Job {job_id}")

    def _run(self, store: ProjectStore, project_id: str, job: dict, steps: list[Step]) -> None:
        report = Report(store, project_id, job, self._lock)
        try:
            for index, step in enumerate(steps):
                report.check()
                result = step.run(report)
                fields = result.project_fields if isinstance(result, StepResult) else {}
                error = result.error if isinstance(result, StepResult) else None
                closing = result.message if isinstance(result, StepResult) else result
                with self._lock:
                    if job["status"] == "cancelled":
                        return
                    if job["status"] == "pausing" and (index + 1 == len(steps) or error):
                        raise _Stopped
                    if closing:
                        job["completionMessage"] = closing
                    combined = {**report.fields, **fields}
                    if index + 1 < len(steps) and not error:
                        following = steps[index + 1]
                        job.update(step=following.name, progress=0.0, message=following.message, _fields=combined)
                        store.update(project_id, lastJob=job)
                    else:
                        self._finish(store, project_id, job, combined, error)
                        return
        except _Stopped:
            with self._lock:
                if job["status"] == "pausing":
                    store.update(project_id, lastJob={**job, "status": "paused"})
                    self._active = None
        except Exception as error:
            detail = str(error)
            if not isinstance(error, JobError):
                log.exception("Job %s failed in step %s", job["id"], job["step"])
                detail = "An unexpected error occurred; check the backend logs for details"
            with self._lock:
                if job["status"] == "pausing":
                    store.update(project_id, lastJob={**job, "status": "paused"})
                    self._active = None
                elif job["status"] == "running":
                    self._finish(store, project_id, job, report.fields, detail)
        finally:
            with self._lock:
                if self._active and self._active[1] is job:
                    if job["status"] == "cancelled":
                        self._remove_scratch(store, project_id, job, remove_render=True)
                    self._active = None

    def _finish(self, store: ProjectStore, project_id: str, job: dict, fields: dict, error: str | None) -> None:
        next_job = dict(job) if error else public_job(job)
        next_job.pop("_fields", None)
        if error:
            next_job.update(status="failed", error=error)
        else:
            next_job.update(status="done", progress=1, message=next_job.pop("completionMessage", "Done"))
        if job.get("draftId"):
            store.drafts(project_id).finish_job(job, next_job, fields if not error else None)
            if error:
                diagnostics.record_failure(store.data_dir, next_job)
            self._active = None
            return
        previous_render = (store.read(project_id).get("render") or {}).get("file") if fields.get("render") else None
        try:
            store.update(project_id, kind=job["type"], expected=job.get("_revision"), lastJob=next_job, **fields)
        except RevisionConflict:
            next_job = public_job(job)
            next_job.update(status="failed", error="The Project changed while this Job was running. Start a new Job.")
            next_job.pop("params", None)
            store.update(project_id, lastJob=next_job)
        else:
            if previous_render and previous_render != fields["render"]["file"]:
                try:
                    project_path(store.folder(project_id), previous_render).unlink(missing_ok=True)
                except (OSError, MediaError):
                    log.exception("Could not remove the previous render for Project %s", project_id)
        if next_job["status"] == "done" or "params" not in next_job:
            self._remove_scratch(store, project_id, job, remove_render=next_job["status"] != "done")
        if next_job["status"] == "failed":
            diagnostics.record_failure(store.data_dir, next_job)
        self._active = None

    @staticmethod
    def _remove_scratch(store: ProjectStore, project_id: str, job: dict, *, remove_render: bool = False) -> None:
        if not (scope := job.get("_scope")):
            return
        try:
            folder = store.folder(project_id)
            if job["type"] == "generate":
                shutil.rmtree(job_scratch(folder, scope), ignore_errors=True)
            if job["type"] == "render" and remove_render:
                for path in render_outputs(folder, scope):
                    path.unlink(missing_ok=True)
        except Exception:
            log.exception("Could not remove scratch files for Job %s", job["id"])


@lru_cache
def get_runner() -> JobRunner:
    return JobRunner()
