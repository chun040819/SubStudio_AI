"""Key frames of the source video, linked to Source Time (p1-expansion #17).

A frame is sampled every few seconds, where the picture cuts to something else
and around Cues someone wants checked. Frames showing the same slide share one
stored image, but each keeps its own time. The index lives beside the Project in
`project.db`; a frame is never analysed twice, so a resumed Job or a repeated
request only does the work still missing.
"""

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app import evidence, media, migration, providers
from app.config import Settings
from app.gateway import AIGateway
from app.jobs import JobError, Report, Step, StepResult
from app.projects import HistoryUnavailable, ProjectNotFound, ProjectStore
from app.project_paths import project_path, source_path

DEFAULT_INTERVAL_US = 5_000_000
DEFAULT_WINDOW_US = 2_000_000
BATCH = 10
"""Frames analysed between saved checkpoints."""
SAME_SLIDE = 6.0
"""Largest mean colour difference (0–255) between two fingerprints of one slide."""
_END_MARGIN_US = 100_000
_ORDER = ("sample", "scene", "suspect")

_SCHEMA = (
    "create table if not exists slide (id text primary key, signature blob not null, image text not null)",
    """create table if not exists frame (
        id text primary key, sourceUs integer not null unique, reasons text not null,
        cueIds text not null, slideId text not null references slide(id)
    )""",
    *evidence.SCHEMA,
)


class FrameParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    startUs: Annotated[int, Field(ge=0)] = 0
    endUs: Annotated[int, Field(gt=0)] | None = None
    samplingIntervalUs: Annotated[int, Field(ge=500_000)] = DEFAULT_INTERVAL_US
    supplementalWindowUs: Annotated[int, Field(ge=0, le=30_000_000)] = DEFAULT_WINDOW_US
    cueIds: list[str] = []
    """Cues to check closely; frames are added just before, at and after each."""
    observe: bool = False
    """Also have the vision model read each distinct slide (sends images; needs the Project's consent)."""

    @model_validator(mode="after")
    def _ordered(self) -> "FrameParams":
        if self.endUs is not None and self.endUs <= self.startUs:
            raise ValueError("endUs must be after startUs")
        return self


class InvalidFrameRequest(Exception):
    pass


class FrameNotFound(Exception):
    pass


def database(store: ProjectStore, project_id: str) -> Path:
    folder = store.folder(project_id)
    path = project_path(folder, migration.DATABASE)
    if not path.is_file():
        raise HistoryUnavailable("Open the Project before browsing frames")
    return path


def connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    for statement in _SCHEMA:
        db.execute(statement)
    return db


def signature(ffmpeg_bin: str, source: Path, us: int) -> bytes:
    return media.frame_signature(ffmpeg_bin, source, us / 1_000_000)


def _distance(a: bytes, b: bytes) -> float:
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def plan(
    settings: Settings, source: Path, project: dict, params: FrameParams,
) -> dict[int, tuple[set[str], set[str]]]:
    """Source times to inspect, each with why and, for suspect ones, which Cues."""
    duration_us = round(project["video"]["durationSec"] * 1_000_000)
    start = min(params.startUs, duration_us)
    end = min(params.endUs or duration_us, duration_us)
    limit = duration_us - _END_MARGIN_US

    found: dict[int, tuple[set[str], set[str]]] = {}

    def add(us: int, reason: str, cue_id: str | None = None) -> None:
        if start <= us < end and (us < limit or us == 0):
            reasons, cues = found.setdefault(us, (set(), set()))
            reasons.add(reason)
            if cue_id:
                cues.add(cue_id)

    for us in range(start, end, params.samplingIntervalUs):
        add(us, "sample")
    scenes = media.scene_changes(settings.ffmpeg_bin, source, start / 1e6, end / 1e6)
    for at in scenes:
        if (us := round(at * 1_000_000)) > start:
            add(us, "scene")
    by_id = {cue["id"]: cue for cue in project.get("cues") or []}
    for cue_id in params.cueIds:
        if (cue := by_id.get(cue_id)) is None:  # edited away since the request was checked
            continue
        first, last = round(cue["start"] * 1_000_000), round(cue["end"] * 1_000_000)
        for us in (first - params.supplementalWindowUs, first, last, last + params.supplementalWindowUs):
            add(us, "suspect", cue_id)
    return found


def _check_cues(project: dict, params: FrameParams) -> None:
    known = {cue["id"] for cue in project.get("cues") or []}
    if missing := [cue_id for cue_id in params.cueIds if cue_id not in known]:
        raise InvalidFrameRequest(f"Unknown Cue {', '.join(missing)}")


def steps(
    settings: Settings, store: ProjectStore, gateway: AIGateway, project_id: str, params: FrameParams,
) -> list[Step]:
    project = store.read(project_id)
    _check_cues(project, params)
    folder = store.folder(project_id)
    source = source_path(folder, project["video"]["file"])
    db_path = database(store, project_id)

    def plan_step(report: Report) -> None:
        if report.saved("plan") is not None:
            return
        found = plan(settings, source, report.project(), params)
        encoded = {str(us): {"r": sorted(r), "c": sorted(c)} for us, (r, c) in sorted(found.items())}
        report.checkpoint("plan", {"times": json.dumps(encoded)}, progress=1.0, message="Planned frames")

    def extract_step(report: Report) -> StepResult:
        saved = report.saved("plan")
        if not isinstance(saved, dict):
            raise RuntimeError("The frame plan is missing")
        times = [(int(us), item["r"], item["c"]) for us, item in json.loads(saved["times"]).items()]
        batches = [times[i : i + BATCH] for i in range(0, len(times), BATCH)]
        images = project_path(folder, "frames")
        images.mkdir(exist_ok=True)
        with closing(connect(db_path)) as db:
            for done, batch in enumerate(batches, start=1):
                report.check()
                key = f"batch:{done}"
                if report.saved(key) is True:
                    continue
                _store_batch(settings, db, source, images, batch)
                report.checkpoint(key, True, progress=done / len(batches), message=f"Frames ({done}/{len(batches)} batches)")
        return StepResult({}, f"{len(times)} frames")

    def observe_step(report: Report) -> StepResult:
        registry = providers.ProviderRegistry(settings)
        model = registry.model("vision")
        verified = registry.describe("vision")["capabilities"].get("images", {}).get("status")
        skipped = f"{model} is verified not to accept images" if verified == "unsupported" else ""
        with closing(connect(db_path)) as db:
            todo = evidence.pending(db, params.startUs, params.endUs or 2**62)
            failures: list[str] = []
            for done, (slide_id, image_name) in enumerate(todo, start=1):
                report.check()
                record = evidence.observe(
                    gateway, project_path(project_path(folder, "frames"), image_name), model, report.check,
                    vision=not skipped, skipped=skipped,
                )
                report.check()  # nothing is published once the Job is cancelled or paused
                evidence.save(db, slide_id, record)
                if record["status"] == "failed":
                    failures.append(record["error"])
                report(done / len(todo), f"Reading slides ({done}/{len(todo)})")
        if todo and len(failures) == len(todo):
            raise JobError(failures[0])
        return StepResult({}, f"{len(todo) - len(failures)} of {len(todo)} slides read")

    found = [Step("plan", "Planning frames", plan_step), Step("extract", "Extracting frames", extract_step)]
    return [*found, Step("observe", "Reading slides", observe_step)] if params.observe else found


def _store_batch(
    settings: Settings, db: sqlite3.Connection, source: Path, images: Path,
    batch: list[tuple[int, list[str], list[str]]],
) -> None:
    """Analyse the frames not yet known, then record the whole batch in one short transaction.

    ffmpeg runs before the write lock is taken so a slow frame never blocks other writers.
    """
    slides = [(row[0], row[1]) for row in db.execute("select id, signature from slide")]
    known = {
        row[0]: row for row in db.execute(
            f"select sourceUs, reasons, cueIds from frame where sourceUs in ({','.join('?' * len(batch))})",
            [us for us, _, _ in batch],
        )
    }
    new_slides: list[tuple[str, bytes, str]] = []
    placed: dict[int, str] = {}
    for us, _, _ in batch:
        if us in known:
            continue
        fingerprint = signature(settings.ffmpeg_bin, source, us)
        slide_id = next((sid for sid, seen in slides if _distance(seen, fingerprint) <= SAME_SLIDE), None)
        if slide_id is None:
            slide_id = f"s_{us}"
            image = f"{slide_id}.jpg"
            partial = project_path(images, f"{slide_id}.part.jpg")
            media.save_frame(settings.ffmpeg_bin, source, us / 1_000_000, partial)
            partial.replace(project_path(images, image))
            new_slides.append((slide_id, fingerprint, image))
            slides.append((slide_id, fingerprint))
        placed[us] = slide_id
    db.execute("begin immediate")
    try:
        db.executemany("insert or ignore into slide values (?, ?, ?)", new_slides)
        for us, reasons, cue_ids in batch:
            if us in placed:
                db.execute(
                    "insert or ignore into frame values (?, ?, ?, ?, ?)",
                    (f"f_{us}", us, json.dumps(_sorted_reasons(set(reasons))), json.dumps(sorted(cue_ids)), placed[us]),
                )
                continue
            # Already analysed: only note why it matters now.
            row = known[us]
            merged_reasons = set(json.loads(row[1])) | set(reasons)
            merged_cues = set(json.loads(row[2])) | set(cue_ids)
            db.execute(
                "update frame set reasons = ?, cueIds = ? where sourceUs = ?",
                (json.dumps(_sorted_reasons(merged_reasons)), json.dumps(sorted(merged_cues)), us),
            )
        db.execute("commit")
    except BaseException:
        if db.in_transaction:
            db.execute("rollback")
        raise


def _sorted_reasons(reasons: set[str]) -> list[str]:
    return sorted(reasons, key=_ORDER.index)


def playback_link(project_id: str, us: int) -> dict:
    return {"url": f"/api/projects/{project_id}/video", "startUs": us, "fragment": f"t={us / 1_000_000:g}"}


def browse(store: ProjectStore, project_id: str, start_us: int | None, end_us: int | None) -> dict:
    """Frames with Source Time in [start_us, end_us), their slides, and links to play the source."""
    if start_us is not None and end_us is not None and end_us <= start_us:
        raise InvalidFrameRequest("endUs must be after startUs")
    db_path = database(store, project_id)
    with closing(connect(db_path)) as db:
        rows = db.execute(
            "select id, sourceUs, reasons, cueIds, slideId from frame "
            "where sourceUs >= ? and sourceUs < ? order by sourceUs",
            (start_us or 0, end_us if end_us is not None else 2**62),
        ).fetchall()
    base = f"/api/projects/{project_id}"
    items = [
        {
            "id": frame_id, "sourceUs": us, "reasons": json.loads(reasons), "cueIds": json.loads(cue_ids),
            "slideId": slide_id, "imageUrl": f"{base}/frames/{frame_id}/image", "playback": playback_link(project_id, us),
        }
        for frame_id, us, reasons, cue_ids, slide_id in rows
    ]
    slides: dict[str, dict] = {}
    for item in items:
        slide = slides.setdefault(item["slideId"], {
            "id": item["slideId"], "evidenceId": evidence.evidence_id(item["slideId"]),
            "imageUrl": item["imageUrl"], "occurrences": [],
        })
        slide["occurrences"].append({"frameId": item["id"], "sourceUs": item["sourceUs"], "playback": item["playback"]})
    return {"items": items, "slides": list(slides.values())}


def image(store: ProjectStore, project_id: str, frame_id: str) -> Path:
    db_path = database(store, project_id)
    with closing(connect(db_path)) as db:
        row = db.execute(
            "select slide.image from frame join slide on slide.id = frame.slideId where frame.id = ?", (frame_id,),
        ).fetchone()
    if row is None:
        raise FrameNotFound(f"Unknown frame {frame_id}")
    path = project_path(project_path(store.folder(project_id), "frames"), row[0])
    if not path.is_file():
        raise FrameNotFound(f"The image for frame {frame_id} is missing")
    return path


def read_evidence(settings: Settings, store: ProjectStore, project_id: str, evidence_id: str) -> dict:
    """What was read from one slide, every time it was shown, and how far to trust the reading."""
    slide_id = evidence.slide_of(evidence_id)
    db_path = database(store, project_id)
    with closing(connect(db_path)) as db:
        observation = evidence.read(db, slide_id) if slide_id else None
        rows = db.execute(
            "select id, sourceUs from frame where slideId = ? order by sourceUs", (slide_id,),
        ).fetchall() if observation else []
    if observation is None:
        raise FrameNotFound(f"No evidence {evidence_id}")
    base = f"/api/projects/{project_id}"
    images = providers.ProviderRegistry(settings).describe("vision")["capabilities"].get("images", providers.UNKNOWN)
    return {
        "id": evidence_id, "slideId": slide_id, **observation,
        "texts": [
            {**item, "regionStatus": "reported" if item["region"] else "unavailable"} for item in observation["texts"]
        ],
        "visionImages": images,
        "imageUrl": f"{base}/frames/{rows[0][0]}/image",
        "occurrences": [
            {"frameId": frame_id, "sourceUs": us, "playback": playback_link(project_id, us)} for frame_id, us in rows
        ],
    }
