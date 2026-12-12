"""In-process background Jobs: one at a time, each an ordered list of named steps."""

import logging
import secrets
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache

from app.projects import ProjectStore

log = logging.getLogger(__name__)


class JobBusy(Exception):
    pass


class JobNotFound(Exception):
    pass


class JobNotRetryable(Exception):
    pass


class JobError(Exception):
    """A step failed for a reason the user can act on; the message is shown to them."""


Report = Callable[[float, str], None]
"""A step's way to publish the Job's progress (0 to 1) and what it is doing."""


@dataclass(frozen=True)
class StepResult:
    project_fields: dict
    message: str | None = None


@dataclass(frozen=True)
class Step:
    name: str
    message: str
    run: Callable[[Report], str | StepResult | None]
    """May return a closing message or Project fields to save with Job progress."""


class JobRunner:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active: tuple[str, str] | None = None  # (job id, project id)

    def start(
        self, store: ProjectStore, project_id: str, kind: str, params: dict,
        build: Callable[[], list[Step]],
    ) -> str:
        with self._lock:
            self._require_available()
            steps = build()
            job = {
                "id": f"j_{secrets.token_hex(6)}",
                "type": kind,
                "params": params,
            }
            self._launch(store, project_id, job, steps)
        return job["id"]

    def retry(
        self, store: ProjectStore, job_id: str,
        build: Callable[[dict], list[Step]],
    ) -> str:
        with self._lock:
            self._require_available()
            project = self._settle(self._project_for_job(store, job_id))
            job = project["lastJob"]
            if job["status"] != "failed" or "params" not in job:
                raise JobNotRetryable("Only a failed Job with saved settings can be retried")
            steps = build(project)
            for index, step in enumerate(steps):
                if step.name == job["step"]:
                    self._launch(store, project["id"], job, steps[index:])
                    return job_id
            raise JobNotRetryable("The failed step is no longer available; start a new Job")

    def _require_available(self) -> None:
        if self._active:
            raise JobBusy("Another Job is still running; wait for it to finish")

    def _launch(self, store: ProjectStore, project_id: str, job: dict, steps: list[Step]) -> None:
        job.update(status="running", step=steps[0].name, progress=0.0, message=steps[0].message, error=None)
        self._active = (job["id"], project_id)
        try:
            store.update(project_id, lastJob=job)
            threading.Thread(target=self._run, args=(store, project_id, job, steps), daemon=True).start()
        except BaseException:
            self._active = None
            raise

    @contextmanager
    def idle(self, project_id: str) -> Iterator[None]:
        """Hold off new Jobs while the caller changes a Project that has none running."""
        with self._lock:
            if self._active and self._active[1] == project_id:
                raise JobBusy("A Job is running on this Project; wait for it to finish")
            yield

    def settle(self, store: ProjectStore, project: dict) -> dict:
        """Report a Job that was cut off by a backend restart as failed."""
        if (project.get("lastJob") or {}).get("status") != "running":
            return project
        with self._lock:
            return self._settle(store.read(project["id"]))

    def _settle(self, project: dict) -> dict:
        job = project.get("lastJob") or {}
        if job.get("status") == "running" and self._active != (job["id"], project["id"]):
            action = "retry it" if "params" in job else "start it again"
            job |= {
                "status": "failed",
                "error": f"The backend stopped while this Job was running; {action}",
            }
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
        def report(progress: float, message: str) -> None:
            job.update(progress=progress, message=message)
            store.update(project_id, lastJob=job)

        try:
            for index, step in enumerate(steps):
                result = step.run(report)
                fields = result.project_fields if isinstance(result, StepResult) else {}
                closing = result.message if isinstance(result, StepResult) else result
                next_job = dict(job)
                if closing:
                    next_job["completionMessage"] = closing
                if index + 1 < len(steps):
                    following = steps[index + 1]
                    next_job.update(step=following.name, message=following.message)
                    store.update(project_id, kind=job["type"], lastJob=next_job, **fields)
                    job.update(next_job)
                else:
                    next_job.update(status="done", progress=1, message=next_job.pop("completionMessage", "Done"))
                    with self._lock:
                        store.update(project_id, kind=job["type"], lastJob=next_job, **fields)
                        self._active = None
                    return
        except JobError as error:
            job.update(status="failed", error=str(error))
        except Exception:
            log.exception("Job %s failed in step %s", job["id"], job["step"])
            job.update(status="failed", error="An unexpected error occurred; check the backend logs for details")
        with self._lock:
            try:
                store.update(project_id, lastJob=job)
            finally:
                self._active = None


@lru_cache
def get_runner() -> JobRunner:
    return JobRunner()
