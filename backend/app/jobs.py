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


class JobError(Exception):
    """A step failed for a reason the user can act on; the message is shown to them."""


Report = Callable[[float, str], None]
"""A step's way to publish the Job's progress (0 to 1) and what it is doing."""


@dataclass(frozen=True)
class Step:
    name: str
    message: str
    run: Callable[[Report], str | None]
    """May return a closing message that replaces "Done"."""


class JobRunner:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active: tuple[str, str] | None = None  # (job id, project id)

    def start(self, store: ProjectStore, project_id: str, type: str, steps: list[Step]) -> str:
        store.read(project_id)
        with self._lock:
            if self._active:
                raise JobBusy("Another Job is still running; wait for it to finish")
            job = {
                "id": f"j_{secrets.token_hex(6)}",
                "type": type,
                "status": "running",
                "step": steps[0].name,
                "progress": 0.0,
                "message": steps[0].message,
                "error": None,
            }
            # Claimed before it is saved, so no reader sees it as cut off.
            self._active = (job["id"], project_id)
            try:
                store.update(project_id, lastJob=job)
            except BaseException:
                self._active = None
                raise
        threading.Thread(target=self._run, args=(store, project_id, job, steps), daemon=True).start()
        return job["id"]

    @contextmanager
    def idle(self, project_id: str) -> Iterator[None]:
        """Hold off new Jobs while the caller changes a Project that has none running."""
        with self._lock:
            if self._active and self._active[1] == project_id:
                raise JobBusy("A Job is running on this Project; wait for it to finish")
            yield

    def settle(self, store: ProjectStore, project: dict) -> dict:
        """Report a Job that was cut off by a backend restart as failed."""
        job = project.get("lastJob")
        if not job or job["status"] != "running":
            return project
        # Ownership is taken before reading again: a Job saves its result before
        # letting go, so a finished one can never look cut off.
        active = self._active
        project = store.read(project["id"])
        job = project["lastJob"]
        if job["status"] == "running" and (active is None or active[0] != job["id"]):
            job |= {
                "status": "failed",
                "error": "The backend stopped while this Job was running; start it again",
            }
        return project

    def find(self, store: ProjectStore, job_id: str) -> dict:
        for project in store.list():
            if (project.get("lastJob") or {}).get("id") == job_id:
                return self.settle(store, project)["lastJob"]
        raise JobNotFound(f"Unknown Job {job_id}")

    def _run(self, store: ProjectStore, project_id: str, job: dict, steps: list[Step]) -> None:
        closing = "Done"

        def report(progress: float, message: str) -> None:
            job.update(progress=progress, message=message)
            store.update(project_id, lastJob=job)

        try:
            for step in steps:
                job.update(step=step.name, message=step.message)
                store.update(project_id, lastJob=job)
                closing = step.run(report) or closing
            job.update(status="done", progress=1, message=closing)
        except JobError as error:
            job.update(status="failed", error=str(error))
        except Exception as error:
            log.exception("Job %s failed in step %s", job["id"], job["step"])
            job.update(status="failed", error=f"Unexpected error: {error}")
        finally:
            try:
                store.update(project_id, lastJob=job)
            finally:
                self._active = None


@lru_cache
def get_runner() -> JobRunner:
    return JobRunner()
