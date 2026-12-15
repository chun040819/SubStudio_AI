"""One SQLite database per Project: `project.db` beside its media.

Callers see the same Project document the JSON store used to hold. Revisions,
operations and the history cursor are stored together. Edits and history moves
append immutable revisions inside a single transaction.
"""

import hashlib
import json
import secrets
import sqlite3
from collections.abc import Callable
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from app import cuesync, fillers, timeline
from app.project_paths import project_path
from app import style as styles

SCHEMA_VERSION = 2
SOURCE_ASSET = "a_source"
ORIGINAL_ASR_ASSET = "a_original_asr"

_SCHEMA = """
create table project (
    id text primary key, name text not null, sourceAssetId text not null references asset(id),
    headRevision text not null references revision(id), activeDraftId text,
    createdAt text not null, updatedAt text not null, settings text not null
);
create table asset (
    id text primary key, kind text not null, relativePath text not null unique, digest text not null,
    byteSize integer not null, media text not null, state text not null, createdAt text not null
);
create table revision (
    id text primary key, previousId text references revision(id), sequence integer not null unique,
    operationId text not null, snapshot text not null, createdAt text not null
);
create table operation (
    id text primary key, groupId text not null, actor text not null, kind text not null,
    beforeRevision text, afterRevision text not null, requestText text, validatedSteps text not null,
    result text not null, compensatesId text, createdAt text not null
);
create table history_cursor (projectId text primary key, undoIds text not null, redoIds text not null);
create table cue (
    revisionId text not null references revision(id), cueId text not null, ordinal integer not null,
    runId text, parentCueIds text not null, startUs integer not null, endUs integer not null,
    originalText text, text text not null, textVersion integer not null, importance text,
    semanticType text, manualFlags text not null, extra text not null,
    primary key (revisionId, cueId)
);
create index cue_times on cue (revisionId, startUs);
create table translation (
    revisionId text not null, cueId text not null, target text, text text,
    stale integer not null, edited integer not null, sourceTextHash text not null,
    primary key (revisionId, cueId), foreign key (revisionId, cueId) references cue(revisionId, cueId)
);
"""

_AI_SCHEMA = (
    """create table ai_grant (
        destinationId text not null, dataType text not null,
        primary key (destinationId, dataType)
    )""",
    """create table ai_usage (
        destinationId text not null, model text not null, endpoint text not null,
        counters text not null
    )""",
)


def _upgrade(db: sqlite3.Connection) -> None:
    # Recheck under the write lock in case another request already upgraded it.
    with db:
        db.execute("begin immediate")
        if db.execute("pragma user_version").fetchone()[0] == 1:
            for statement in _AI_SCHEMA:
                db.execute(statement)
            db.execute(f"pragma user_version = {SCHEMA_VERSION}")


# Top-level document fields with their own home; everything else rides in project.settings.
_MODELED = {"id", "name", "createdAt", "updatedAt", "video", "style", "displayMode", "cues"}
_REVISION_FIELDS = {"name", "style", "displayMode", "sourceLang", "targetLang", "polishSuggestions", "cutIntervals"}
_CUE_KEYS = {"id", "start", "end", "text", "translation", "translationStale", "translationEdited", "asrRunId", "parentCueIds"}


class ProjectUnreadable(Exception):
    pass


class RevisionConflict(Exception):
    pass


class HistoryUnavailable(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(6)}"


def _us(seconds: float) -> int:
    return round(seconds * 1_000_000)


def _connect(path: Path, timeout: float = 30) -> sqlite3.Connection:
    for suffix in ("", "-journal", "-wal", "-shm"):
        project_path(path.parent, path.name + suffix)
    db = sqlite3.connect(path, timeout=timeout, isolation_level=None)
    db.execute("pragma foreign_keys = on")
    return db


@contextmanager
def _open(path: Path, write: bool = False, *, timeout: float = 30) -> Iterator[sqlite3.Connection]:
    try:
        with closing(_connect(path, timeout)) as db:
            version = db.execute("pragma user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise ProjectUnreadable("This Project was saved by a newer version of SubStudio AI")
            if version == 1:
                _upgrade(db)
                version = db.execute("pragma user_version").fetchone()[0]
            if version != SCHEMA_VERSION:
                raise ProjectUnreadable("This Project's database has no recognised schema")
            db.execute("begin immediate" if write else "begin")
            try:
                yield db
            except BaseException:
                if db.in_transaction:
                    db.execute("rollback")
                raise
            if db.in_transaction:
                db.execute("commit")
    except sqlite3.DatabaseError as error:
        raise ProjectUnreadable(f"This Project's database cannot be read ({error})") from None


def digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as handle:
        while block := handle.read(1024 * 1024):
            sha.update(block)
    return sha.hexdigest()


def normalize(document: dict) -> dict:
    """The document with defaults filled and times held to microseconds, as stored."""
    result = {**document, "style": document.get("style") or styles.default()}
    if "cues" in document:
        result["cues"] = [_cue_document(cue) for cue in document["cues"] or []]
    return result


def _cue_document(cue: dict) -> dict:
    return {
        **cue,
        "start": _us(cue["start"]) / 1_000_000,
        "end": _us(cue["end"]) / 1_000_000,
        "translation": cue.get("translation"),
        "translationStale": bool(cue.get("translationStale", False)),
        "translationEdited": bool(cue.get("translationEdited", False)),
    }


def create(path: Path, document: dict, *, kind: str, original_asr: str | None = None) -> None:
    """Write a complete database holding `document` as its first revision."""
    document = normalize(document)
    folder = path.parent
    source = folder / document["video"]["file"]
    media = {k: v for k, v in document["video"].items() if k != "file"}
    now = _now()
    revision, operation = _new_id("rev"), _new_id("op")
    snapshot = {"style": document["style"]}
    if "displayMode" in document:
        snapshot["displayMode"] = document["displayMode"]
    if "cues" in document:
        snapshot["hasCues"] = True
    if original_asr:
        snapshot["originalAsr"] = original_asr
    settings = {k: v for k, v in document.items() if k not in _MODELED}
    with closing(_connect(path)) as db:
        db.execute("begin")
        for statement in (*filter(str.strip, _SCHEMA.split(";")), *_AI_SCHEMA):
            db.execute(statement)
        db.execute(
            "insert into asset values (?, 'source', ?, ?, ?, ?, 'ready', ?)",
            (SOURCE_ASSET, source.name, digest(source), source.stat().st_size, json.dumps(media), now),
        )
        # The head revision is inserted without a project row; project points at it afterwards.
        db.execute("pragma defer_foreign_keys = on")
        db.execute(
            "insert into project values (?, ?, ?, ?, null, ?, ?, ?)",
            (document["id"], document["name"], SOURCE_ASSET, revision,
             document.get("createdAt", now), document.get("updatedAt", now), json.dumps(settings)),
        )
        db.execute(
            "insert into revision values (?, null, 1, ?, ?, ?)", (revision, operation, json.dumps(snapshot), now)
        )
        db.execute(
            "insert into operation values (?, ?, 'system', ?, null, ?, null, '[]', 'committed', null, ?)",
            (operation, operation, kind, revision, now),
        )
        db.execute("insert into history_cursor values (?, '[]', '[]')", (document["id"],))
        _write_cues(db, revision, document, document.get("cues") or [])
        db.execute(f"pragma user_version = {SCHEMA_VERSION}")
        db.execute("commit")


def _write_cues(db: sqlite3.Connection, revision: str, document: dict, cues: list[dict]) -> None:
    target = document.get("targetLang")
    for ordinal, raw in enumerate(cues):
        cue = _cue_document(raw)
        extra = {k: v for k, v in cue.items() if k not in _CUE_KEYS}
        if extra.get("protectedRanges"):
            # A protection names the row it sits in, so every write keeps that current.
            extra["protectedRanges"] = [{**p, "row": ordinal} for p in extra["protectedRanges"]]
        db.execute(
            "insert into cue values (?, ?, ?, ?, ?, ?, ?, null, ?, 1, null, null, '{}', ?)",
            (revision, cue["id"], ordinal, cue.get("asrRunId"), json.dumps(cue.get("parentCueIds", [])),
             _us(cue["start"]), _us(cue["end"]), cue["text"], json.dumps(extra)),
        )
        if cue["translation"] is not None or cue["translationStale"] or cue["translationEdited"]:
            db.execute(
                "insert into translation values (?, ?, ?, ?, ?, ?, ?)",
                (revision, cue["id"], target, cue["translation"], cue["translationStale"],
                 cue["translationEdited"], hashlib.sha256(cue["text"].encode()).hexdigest()),
            )


def read(path: Path) -> dict:
    with _open(path) as db:
        return _document(db)


def _document(db: sqlite3.Connection) -> dict:
    row = db.execute(
        "select id, name, headRevision, createdAt, updatedAt, settings, sourceAssetId from project"
    ).fetchone()
    if row is None:
        raise ProjectUnreadable("This Project's database holds no Project")
    project_id, name, head, created, updated, settings, asset_id = row
    path, media = db.execute("select relativePath, media from asset where id = ?", (asset_id,)).fetchone()
    snapshot = _snapshot(db, head)
    undo, redo = _history(db, project_id)
    document: dict[str, Any] = {
        **json.loads(settings),
        "id": project_id, "name": name, "createdAt": created, "updatedAt": updated,
        "video": {"file": path, **json.loads(media)},
        "style": snapshot["style"],
        **{key: snapshot[key] for key in _REVISION_FIELDS if key in snapshot},
    }
    original = db.execute("select relativePath from asset where id = ?", (ORIGINAL_ASR_ASSET,)).fetchone()
    if original:
        document["originalAsrFile"] = original[0]
    if original or db.execute("select 1 from asset where kind = 'asr-run' limit 1").fetchone():
        document["hasAsrRuns"] = True
    if snapshot.get("originalAsr") == "unavailable":
        document["originalAsr"] = "unavailable"
    # A Project that never had Cues omits the field, as the JSON store did.
    if snapshot.get("hasCues"):
        document["cues"] = _read_cues(db, head)
    return {**document, "schemaVersion": SCHEMA_VERSION, "revisionId": head,
            "canUndo": bool(undo), "canRedo": bool(redo)}


def asr_assets(path: Path) -> list[dict]:
    with _open(path) as db:
        return [
            {"id": run_id, "file": file, "createdAt": created, **json.loads(metadata)}
            for run_id, file, created, metadata in db.execute(
                "select id, relativePath, createdAt, media from asset "
                "where kind in ('original-asr', 'asr-run') and state = 'ready' order by rowid"
            )
        ]


def first_operation_cues(path: Path, kind: str) -> list[dict]:
    with _open(path) as db:
        row = db.execute(
            "select r.id from revision r join operation o on r.operationId = o.id "
            "where o.kind = ? order by r.sequence limit 1", (kind,),
        ).fetchone()
        return _read_cues(db, row[0]) if row else []


def read_revision(path: Path, revision: str) -> dict:
    with _open(path) as db:
        return {"targetLang": _translation_target(db, revision), "cues": _read_cues(db, revision)}


def _read_cues(db: sqlite3.Connection, revision: str) -> list[dict]:
    cues = []
    for cue_id, start, end, text, extra, translation, run_id, parents in db.execute(
        "select c.cueId, c.startUs, c.endUs, c.text, c.extra, "
        "json_array(t.text, t.stale, t.edited), c.runId, c.parentCueIds from cue c "
        "left join translation t on t.revisionId = c.revisionId and t.cueId = c.cueId "
        "where c.revisionId = ? order by c.ordinal",
        (revision,),
    ):
        shown, stale, edited = json.loads(translation)
        metadata = json.loads(extra)
        if run_id:
            metadata["asrRunId"] = run_id
        if parents != "[]":
            metadata["parentCueIds"] = json.loads(parents)
        cues.append({
            **metadata, "id": cue_id, "start": start / 1_000_000, "end": end / 1_000_000,
            "text": text, "translation": shown,
            "translationStale": bool(stale), "translationEdited": bool(edited),
        })
    return cues


def _snapshot(db: sqlite3.Connection, revision: str) -> dict:
    row = db.execute("select snapshot from revision where id = ?", (revision,)).fetchone()
    try:
        snapshot = json.loads(row[0]) if row else None
        if (isinstance(snapshot, dict) and snapshot.get("version", 1) == 1
                and isinstance(snapshot.get("style"), dict)
                and isinstance(snapshot.get("hasCues", False), bool)):
            return snapshot
    except ValueError:
        pass
    raise ProjectUnreadable("The Project has an unreadable revision snapshot")


def _history(db: sqlite3.Connection, project_id: str) -> tuple[list[str], list[str]]:
    row = db.execute(
        "select undoIds, redoIds from history_cursor where projectId = ?", (project_id,)
    ).fetchone()
    try:
        if row:
            undo, redo = map(json.loads, row)
            if all(isinstance(ids, list) and all(isinstance(item, str) for item in ids) for ids in (undo, redo)):
                return undo, redo
    except ValueError:
        pass
    raise ProjectUnreadable("The Project has an unreadable Edit History")


def _set_history(db: sqlite3.Connection, project_id: str, undo: list[str], redo: list[str]) -> None:
    db.execute(
        "update history_cursor set undoIds = ?, redoIds = ? where projectId = ?",
        (json.dumps(undo), json.dumps(redo), project_id),
    )


def _require_head(head: str, expected: str | None) -> None:
    if expected is not None and expected != head:
        raise RevisionConflict("The Project changed. Reopen it before trying again")


def _append_revision(
    db: sqlite3.Connection, head: str, snapshot: dict, *,
    actor: str, kind: str, group: str | None = None, compensates: str | None = None,
    steps: list[dict] | None = None,
) -> tuple[str, str]:
    revision, operation = _new_id("rev"), _new_id("op")
    now = _now()
    db.execute(
        "insert into revision select ?, id, sequence + 1, ?, ?, ? from revision where id = ?",
        (revision, operation, json.dumps({**snapshot, "version": 1}), now, head),
    )
    db.execute(
        "insert into operation values (?, ?, ?, ?, ?, ?, null, ?, 'committed', ?, ?)",
        (operation, group or operation, actor, kind, head, revision, json.dumps(steps or []), compensates, now),
    )
    db.execute("update project set headRevision = ?, updatedAt = ?", (revision, now))
    return revision, operation


def _copy_cues(db: sqlite3.Connection, source: str, target: str) -> None:
    db.execute(
        "insert into cue select ?, cueId, ordinal, runId, parentCueIds, startUs, endUs, "
        "originalText, text, textVersion, importance, semanticType, manualFlags, extra "
        "from cue where revisionId = ?", (target, source),
    )
    db.execute(
        "insert into translation select ?, cueId, target, text, stale, edited, sourceTextHash "
        "from translation where revisionId = ?", (target, source),
    )


def write_fields(
    path: Path, fields: dict, *, expected: str | None = None, actor: str = "system", kind: str = "edit",
    within: Callable[[sqlite3.Connection], None] | None = None,
) -> None:
    """Commit one grouped edit or update only non-revision metadata.

    `within` runs in the same transaction after the edit, so its writes commit or roll back with it.
    """
    with _open(path, write=True) as db:
        _write_fields(db, fields, expected=expected, actor=actor, kind=kind)
        if within is not None:
            within(db)


def _write_fields(
    db: sqlite3.Connection, fields: dict, *, expected: str | None, actor: str, kind: str,
) -> None:
    project_id, head, raw = db.execute("select id, headRevision, settings from project").fetchone()
    _require_head(head, expected)
    settings = json.loads(raw)
    versioned = {key: value for key, value in fields.items() if key in _REVISION_FIELDS or key == "cues"}
    if versioned:
        current = _document(db)
        if "cues" in versioned and versioned["cues"] is not None:
            versioned["cues"] = [_cue_document(cue) for cue in versioned["cues"]]
        changes = {key: value for key, value in versioned.items() if current.get(key) != value}
        if changes:
            snapshot = _snapshot(db, head)
            snapshot.update({key: value for key, value in changes.items() if key != "cues"})
            if "cues" in changes:
                snapshot["hasCues"] = changes["cues"] is not None
            revision, operation = _append_revision(db, head, snapshot, actor=actor, kind=kind)
            if "cues" in changes:
                _write_cues(db, revision, {**current, **changes}, changes["cues"] or [])
            else:
                _copy_cues(db, head, revision)
                if "targetLang" in changes:
                    db.execute("update translation set target = ? where revisionId = ?",
                               (changes["targetLang"], revision))
            undo, _ = _history(db, project_id)
            _set_history(db, project_id, [*undo, operation], [])
    if run := fields.get("asrRunAsset"):
        db.execute(
            "insert into asset values (:id, :kind, :file, :checksum, :size, :media, 'ready', :createdAt)",
            {**run, "media": json.dumps(run["media"]), "createdAt": _now()},
        )
    if asset := fields.get("originalAsrAsset"):
        db.execute(
            "insert or ignore into asset values (?, 'original-asr', ?, ?, ?, '{}', 'ready', ?)",
            (ORIGINAL_ASR_ASSET, *asset, _now()),
        )
    metadata = {key: value for key, value in fields.items()
                if key not in {"originalAsrAsset", "asrRunAsset"} and key not in _MODELED
                and key not in _REVISION_FIELDS and settings.get(key) != value}
    if metadata:
        db.execute(
            "update project set settings = ?, updatedAt = ?",
            (json.dumps({**settings, **metadata}), _now()),
        )


def move_history(path: Path, direction: str, expected: str) -> None:
    with _open(path, write=True) as db:
        project_id, head = db.execute("select id, headRevision from project").fetchone()
        _require_head(head, expected)
        undo, redo = _history(db, project_id)
        source, destination = (undo, redo) if direction == "undo" else (redo, undo)
        if not source:
            raise HistoryUnavailable(f"No edits to {direction}")
        operation = source.pop()
        before, after, group = db.execute(
            "select beforeRevision, afterRevision, groupId from operation where id = ?", (operation,)
        ).fetchone()
        target = before if direction == "undo" else after
        revision, _ = _append_revision(
            db, head, _snapshot(db, target), actor="user", kind=direction, group=group, compensates=operation,
        )
        _copy_cues(db, target, revision)
        destination.append(operation)
        _set_history(db, project_id, undo, redo)


def check(path: Path) -> None:
    """Raise unless the database passes SQLite's own integrity and foreign-key checks."""
    with _open(path) as db:
        if db.execute("pragma integrity_check").fetchall() != [("ok",)]:
            raise ProjectUnreadable("The database failed its integrity check")
        if db.execute("pragma foreign_key_check").fetchall():
            raise ProjectUnreadable("The database has dangling references")


class DraftNotFound(Exception):
    pass


class DraftConflict(Exception):
    pass


class InvalidDraft(Exception):
    pass


_DRAFT_SCHEMA = """
create table if not exists draft_edit_plan (
    id text primary key, baseRevisionId text not null references revision(id),
    name text not null, version integer not null,
    retainedPauseSec real not null, cutIntervals text not null, evidenceIds text not null
)
"""

_DRAFT_REVIEW_SCHEMA = """
create table if not exists draft_review (
    draftId text primary key references draft_edit_plan(id) on delete cascade,
    selectedCuts text, includeTranslations integer, translationProposal text
)
"""

_DRAFT_TIMELINE_SCHEMA = """
create table if not exists draft_timeline (
    draftId text primary key references draft_edit_plan(id) on delete cascade,
    step text not null
)
"""

_TIMELINE_CHANGE = "timeline"

_DRAFT_APPROVAL_SCHEMA = """
create table if not exists draft_approval (
    id text primary key, projectId text not null, draftId text not null,
    draftVersion integer not null, baseRevision text not null references revision(id),
    digest text not null, selection text not null,
    consumedAt text, requestKey text, response text,
    unique (draftId, requestKey)
)
"""

_REQUEST_RESULT_SCHEMA = """
create table if not exists request_result (
    route text not null, idempotencyKey text not null, requestHash text not null,
    response text not null, createdAt text not null,
    primary key (route, idempotencyKey)
)
"""


def _preview_digest(project_id: str, identity: dict, preview: dict) -> str:
    payload = json.dumps(
        ["commit-draft", project_id, identity, preview], sort_keys=True, separators=(",", ":"),
    )
    return "sha256:" + hashlib.sha256(payload.encode()).hexdigest()


def _approval_binding(draft_id: str, version: int, base: str) -> dict:
    return {"draftId": draft_id, "draftVersion": version, "baseRevision": base}


def _replay_request(
    db: sqlite3.Connection, route: str, request_key: str, request_hash: str,
) -> dict | None:
    db.execute(_REQUEST_RESULT_SCHEMA)
    saved = db.execute(
        "select requestHash, response from request_result where route = ? and idempotencyKey = ?",
        (route, request_key),
    ).fetchone()
    if saved:
        if saved[0] != request_hash:
            raise DraftConflict("Idempotency key was already used with a different request")
        return json.loads(saved[1])
    return None


def _save_request_result(
    db: sqlite3.Connection, route: str, request_key: str, request_hash: str, result: dict,
) -> None:
    db.execute(
        "insert into request_result values (?, ?, ?, ?, ?)",
        (route, request_key, request_hash, json.dumps(result), _now()),
    )


def apply_asr_review(
    path: Path, run_id: str, expected: str, request_key: str, decision: dict,
    build_fields: Callable[[dict], dict],
) -> dict:
    route = f"runs/{run_id}/apply"
    request_hash = hashlib.sha256(json.dumps([expected, decision], sort_keys=True).encode()).hexdigest()
    with _open(path, write=True) as db:
        replay = _replay_request(db, route, request_key, request_hash)
        if replay is not None:
            return replay
        project = _document(db)
        _require_head(project["revisionId"], expected)
        _write_fields(db, build_fields(project), expected=expected, actor="user", kind="asr-apply")
        result = _document(db)
        _save_request_result(db, route, request_key, request_hash, result)
        return result


class Drafts:
    """Alternative plans live beside the immutable history and share Project assets."""

    def __init__(self, path: Path) -> None:
        self.path = path

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        with _open(self.path, write=True) as db:
            # Schema v1 Projects predate drafts. Install the additive table on first use.
            db.execute(_DRAFT_SCHEMA)
            db.execute(_DRAFT_REVIEW_SCHEMA)
            db.execute(_DRAFT_TIMELINE_SCHEMA)
            yield db

    @staticmethod
    def _state(db: sqlite3.Connection) -> dict:
        active, = db.execute("select activeDraftId from project").fetchone()
        assets = {
            asset_id: {"id": asset_id, "kind": kind, "file": path}
            for asset_id, kind, path in db.execute("select id, kind, relativePath from asset")
        }
        drafts = [
            {
                "id": draft_id, "baseRevisionId": base, "name": name, "version": version,
                "retainedPauseSec": retained, "cutIntervals": json.loads(cuts),
                "evidence": [assets[asset_id] for asset_id in json.loads(evidence)],
            }
            for draft_id, base, name, version, retained, cuts, evidence in db.execute(
                "select id, baseRevisionId, name, version, retainedPauseSec, cutIntervals, evidenceIds "
                "from draft_edit_plan order by rowid"
            )
        ]
        if db.execute("select 1 from sqlite_schema where name = 'draft_review'").fetchone():
            reviews = {row[0]: row[1:] for row in db.execute(
                "select draftId, selectedCuts, includeTranslations, translationProposal from draft_review"
            )}
            for draft in drafts:
                selected, include, proposal = reviews.get(draft["id"], (None, None, None))
                if selected is not None:
                    draft["selectedCutIds"] = json.loads(selected)
                if include is not None:
                    draft["includeTranslations"] = bool(include)
                if proposal is not None:
                    draft["translationProposal"] = json.loads(proposal)
        if db.execute("select 1 from sqlite_schema where name = 'draft_timeline'").fetchone():
            steps = dict(db.execute("select draftId, step from draft_timeline"))
            for draft in drafts:
                if step := steps.get(draft["id"]):
                    draft["timelineStep"] = json.loads(step)
        return {"activeDraftId": active, "drafts": drafts}

    @staticmethod
    def _require_draft(db: sqlite3.Connection, draft_id: str) -> None:
        if db.execute("select 1 from draft_edit_plan where id = ?", (draft_id,)).fetchone() is None:
            raise DraftNotFound("Draft not found")

    @staticmethod
    def _running_draft(db: sqlite3.Connection) -> str | None:
        job = json.loads(db.execute("select settings from project").fetchone()[0]).get("lastJob") or {}
        return job.get("draftId") if job.get("status") in ("running", "pausing") else None

    @classmethod
    def _require_unlocked(cls, db: sqlite3.Connection, draft_id: str) -> None:
        if cls._running_draft(db) == draft_id:
            raise DraftConflict("This draft has a running Job")

    def begin_job(self, job: dict, *, restarting: bool) -> None:
        with self._write() as db:
            draft_id = job["draftId"]
            self._require_draft(db, draft_id)
            base, version, name = db.execute(
                "select baseRevisionId, version, name from draft_edit_plan where id = ?", (draft_id,),
            ).fetchone()
            head, active, raw = db.execute("select headRevision, activeDraftId, settings from project").fetchone()
            if restarting:
                if (base, version) != (job["baseRevisionId"], job["_draftVersion"]):
                    raise DraftConflict("The saved Job's draft changed. Discard it and start a new Job.")
                if base != head and not _same_translation_inputs(db, base, head):
                    raise DraftConflict("The draft Job inputs changed. Revalidate the draft and start a new Job.")
            else:
                if base != head or draft_id != active:
                    raise DraftConflict("Select and revalidate the draft before starting a Job")
                job.update(baseRevisionId=base, _draftVersion=version, draftName=name)
            db.execute("update project set settings = ?, updatedAt = ?", (
                json.dumps({**json.loads(raw), "lastJob": job}), _now(),
            ))

    def finish_job(self, job: dict, next_job: dict, proposal: dict | None) -> None:
        with self._write() as db:
            draft_id = job["draftId"]
            self._review_draft(db, draft_id, job["_draftVersion"])
            head, raw = db.execute("select headRevision, settings from project").fetchone()
            if proposal and proposal["cues"]:
                proposal = {
                    "targetLang": proposal["targetLang"],
                    "cues": [
                        {key: cue[key] for key in ("id", "text", *_TRANSLATION_FIELDS)} for cue in proposal["cues"]
                    ],
                }
                db.execute(
                    "insert into draft_review (draftId, translationProposal) values (?, ?) "
                    "on conflict(draftId) do update set translationProposal = excluded.translationProposal",
                    (draft_id, json.dumps(proposal)),
                )
                db.execute("update draft_edit_plan set version = version + 1 where id = ?", (draft_id,))
            next_job["requiresRevalidation"] = head != job["baseRevisionId"]
            db.execute("update project set settings = ?, updatedAt = ?", (
                json.dumps({**json.loads(raw), "lastJob": next_job}), _now(),
            ))

    @staticmethod
    def _translation_proposal(db: sqlite3.Connection, draft_id: str) -> dict | None:
        row = db.execute("select translationProposal from draft_review where draftId = ?", (draft_id,)).fetchone()
        return json.loads(row[0]) if row and row[0] else None

    def read(self) -> dict:
        with _open(self.path) as db:
            if db.execute("select 1 from sqlite_schema where name = 'draft_edit_plan'").fetchone() is None:
                return {"activeDraftId": None, "drafts": []}
            return self._state(db)

    @staticmethod
    def _insert_draft(db: sqlite3.Connection, draft_id: str, name: str, head: str) -> None:
        evidence = [row[0] for row in db.execute("select id from asset where state = 'ready' order by id")]
        db.execute(
            "insert into draft_edit_plan (id, baseRevisionId, name, version, retainedPauseSec, cutIntervals, evidenceIds) "
            "values (?, ?, ?, 1, 0.5, '[]', ?)",
            (draft_id, head, name, json.dumps(evidence)),
        )

    def create_timeline_draft(
        self, name: str, payload: dict, request_key: str, prepare: Callable[[dict], dict],
    ) -> dict:
        with self._write() as db:
            route = "drafts/create-filler-timeline"
            request_hash = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
            if (replay := _replay_request(db, route, request_key, request_hash)) is not None:
                return replay
            project = _document(db)
            step = prepare(project)
            draft_id = _new_id("draft")
            self._insert_draft(db, draft_id, name, project["revisionId"])
            db.execute("insert into draft_timeline values (?, ?)", (draft_id, json.dumps(step)))
            db.execute("update project set activeDraftId = ?", (draft_id,))
            result = self._state(db)
            _save_request_result(db, route, request_key, request_hash, result)
            return result

    def create(self, name: str, source: str | None = None) -> dict:
        with self._write() as db:
            draft_id = _new_id("draft")
            if source is None:
                head, = db.execute("select headRevision from project").fetchone()
                self._insert_draft(db, draft_id, name, head)
            else:
                self._require_draft(db, source)
                db.execute(
                    "insert into draft_edit_plan (id, baseRevisionId, name, version, retainedPauseSec, cutIntervals, evidenceIds) "
                    "select ?, baseRevisionId, ?, 1, retainedPauseSec, cutIntervals, evidenceIds "
                    "from draft_edit_plan where id = ?",
                    (draft_id, name, source),
                )
                db.execute(
                    "insert into draft_review (draftId, selectedCuts, includeTranslations, translationProposal) "
                    "select ?, selectedCuts, includeTranslations, translationProposal from draft_review where draftId = ?",
                    (draft_id, source),
                )
                db.execute(
                    "insert into draft_timeline (draftId, step) select ?, step from draft_timeline where draftId = ?",
                    (draft_id, source),
                )
            db.execute("update project set activeDraftId = ?", (draft_id,))
            return self._state(db)

    def select(self, draft_id: str | None) -> dict:
        with self._write() as db:
            if draft_id is not None:
                self._require_draft(db, draft_id)
            db.execute("update project set activeDraftId = ?", (draft_id,))
            return self._state(db)

    def update(self, draft_id: str, version: int, changes: dict) -> dict:
        with self._write() as db:
            self._require_draft(db, draft_id)
            active, = db.execute("select activeDraftId from project").fetchone()
            self._require_unlocked(db, draft_id)
            if active != draft_id:
                raise DraftConflict("Select this draft before editing it")
            name, current_version, retained, cuts = db.execute(
                "select name, version, retainedPauseSec, cutIntervals from draft_edit_plan where id = ?",
                (draft_id,),
            ).fetchone()
            if version != current_version:
                raise DraftConflict("The draft changed. Reload it before editing")
            if "cutIntervals" in changes:
                media, = db.execute(
                    "select asset.media from project join asset on asset.id = project.sourceAssetId"
                ).fetchone()
                duration = json.loads(media)["durationSec"]
                if any(cut["end"] > duration for cut in changes["cutIntervals"]):
                    raise InvalidDraft("Cut intervals must lie within the source video")
                next_cuts = json.dumps(_draft_cuts(changes["cutIntervals"], duration))
                removed_step = db.execute("delete from draft_timeline where draftId = ?", (draft_id,)).rowcount
                if next_cuts != cuts or removed_step:
                    db.execute("update draft_review set selectedCuts = null where draftId = ?", (draft_id,))
                cuts = next_cuts
            if edit := changes.get("timelineEdit"):
                project = _document(db)
                base, _, _ = self._review_draft(db, draft_id, version)
                if base != project["revisionId"]:
                    raise DraftConflict("Revalidate the draft before editing the timeline")
                step = timeline.Timeline.from_project(project).plan(edit["action"], edit["ranges"], edit["timeBase"])
                db.execute(
                    "insert into draft_timeline values (?, ?) on conflict(draftId) do update set step = excluded.step",
                    (draft_id, json.dumps(step)),
                )
                db.execute("update draft_review set selectedCuts = null where draftId = ?", (draft_id,))
                cuts = "[]"
            db.execute(
                "update draft_edit_plan set name = ?, version = version + 1, retainedPauseSec = ?, "
                "cutIntervals = ? where id = ?",
                (changes.get("name", name), changes.get("retainedPauseSec", retained), cuts, draft_id),
            )
            return self._state(db)

    def discard(self, draft_id: str) -> dict:
        with self._write() as db:
            self._require_draft(db, draft_id)
            self._require_unlocked(db, draft_id)
            db.execute("update project set activeDraftId = null where activeDraftId = ?", (draft_id,))
            db.execute("delete from draft_edit_plan where id = ?", (draft_id,))
            raw, = db.execute("select settings from project").fetchone()
            settings = json.loads(raw)
            job = settings.get("lastJob") or {}
            if job.get("draftId") == draft_id and job["status"] in ("paused", "interrupted"):
                job = {key: value for key, value in job.items() if not key.startswith("_")}
                job.update(status="cancelled", message="Cancelled")
                db.execute("update project set settings = ?, updatedAt = ?", (
                    json.dumps({**settings, "lastJob": job}), _now(),
                ))
            return self._state(db)

    @staticmethod
    def _review_draft(db: sqlite3.Connection, draft_id: str, version: int) -> tuple[str, list[dict], dict | None]:
        row = db.execute(
            "select baseRevisionId, version, cutIntervals from draft_edit_plan where id = ?", (draft_id,),
        ).fetchone()
        if row is None:
            raise DraftNotFound("Draft not found")
        base, current_version, cuts = row
        if version != current_version:
            raise DraftConflict("The draft changed. Request a fresh preview")
        step = db.execute("select step from draft_timeline where draftId = ?", (draft_id,)).fetchone()
        return base, json.loads(cuts), json.loads(step[0]) if step else None

    def revalidate(self, draft_id: str, version: int, expected: str, request_key: str) -> dict:
        with self._write() as db:
            route = f"drafts/{draft_id}/revalidate"
            request_hash = hashlib.sha256(json.dumps([version, expected]).encode()).hexdigest()
            if (replay := _replay_request(db, route, request_key, request_hash)) is not None:
                return replay
            project = _document(db)
            _require_head(project["revisionId"], expected)
            self._require_unlocked(db, draft_id)
            base, cuts, step = self._review_draft(db, draft_id, version)
            # Preview recalculates impact against the new head's cuts and Cues.
            _draft_cuts(cuts, project["video"]["durationSec"])
            if base != expected:
                if step and "fillerReview" in step:
                    _revalidate_filler_step(project, step, self.path.parent)
                if self._translation_proposal(db, draft_id) and not _same_translation_inputs(db, base, expected):
                    db.execute(
                        "update draft_review set translationProposal = null, includeTranslations = null where draftId = ?",
                        (draft_id,),
                    )
                db.execute(
                    "update draft_edit_plan set baseRevisionId = ?, version = version + 1 where id = ?",
                    (expected, draft_id),
                )
            result = self._state(db)
            _save_request_result(db, route, request_key, request_hash, result)
            return result

    def select_changes(self, draft_id: str, version: int, selection: list[str]) -> dict:
        with self._write() as db:
            self._require_unlocked(db, draft_id)
            _, cuts, step = self._review_draft(db, draft_id, version)
            proposal = self._translation_proposal(db, draft_id)
            _validate_draft_selection(cuts, selection, proposal, step)
            self._save_selection(db, draft_id, selection, proposal)
            return self._state(db)

    @staticmethod
    def _save_selection(
        db: sqlite3.Connection, draft_id: str, selection: list[str], proposal: dict | None,
    ) -> None:
        db.execute(
            "insert into draft_review (draftId, selectedCuts, includeTranslations) values (?, ?, ?) "
            "on conflict(draftId) do update set selectedCuts = excluded.selectedCuts, "
            "includeTranslations = excluded.includeTranslations",
            (draft_id, json.dumps([key for key in selection if key.startswith("cut-") or key == _TIMELINE_CHANGE]),
             int("translations" in selection) if proposal else None),
        )

    def preview(self, draft_id: str, version: int, base: str, selection: list[str], request_key: str) -> dict:
        with self._write() as db:
            route = f"drafts/{draft_id}/preview"
            request_hash = hashlib.sha256(json.dumps([version, base, selection]).encode()).hexdigest()
            if (replay := _replay_request(db, route, request_key, request_hash)) is not None:
                return replay
            project = _document(db)
            self._require_unlocked(db, draft_id)
            draft_base, cuts, step = self._review_draft(db, draft_id, version)
            if base != project["revisionId"] or base != draft_base:
                raise DraftConflict("Revalidate the draft against the current Project before previewing")
            proposal = self._translation_proposal(db, draft_id)
            preview = _draft_preview(project, cuts, selection, proposal, step, self.path.parent)
            identity = _approval_binding(draft_id, version, base)
            digest = _preview_digest(project["id"], identity, preview)
            approval = _new_id("approval")
            db.execute(_DRAFT_APPROVAL_SCHEMA)
            db.execute(
                "insert into draft_approval (id, projectId, draftId, draftVersion, baseRevision, digest, selection) "
                "values (?, ?, ?, ?, ?, ?, ?)",
                (approval, project["id"], draft_id, version, base, digest, json.dumps(selection)),
            )
            self._save_selection(db, draft_id, selection, proposal)
            result = {**preview, "identity": {**identity, "digest": digest, "approvalId": approval}}
            _save_request_result(db, route, request_key, request_hash, result)
            return result

    def commit(self, draft_id: str, identity: dict, request_key: str) -> dict:
        with self._write() as db:
            db.execute(_DRAFT_APPROVAL_SCHEMA)
            project_id, head = db.execute("select id, headRevision from project").fetchone()
            approval = db.execute(
                "select draftVersion, baseRevision, digest, selection, requestKey, response from draft_approval "
                "where id = ? and draftId = ? and projectId = ?",
                (identity["approvalId"], draft_id, project_id),
            ).fetchone()
            if (identity["draftId"] != draft_id or approval is None
                    or approval[:3] != (identity["draftVersion"], identity["baseRevision"], identity["digest"])):
                raise DraftConflict("Approval does not match the preview")
            version, base, digest, selection, consumed_key, response = approval
            if consumed_key == request_key:
                return json.loads(response)
            if consumed_key is not None:
                raise DraftConflict("Approval was already used")
            if db.execute(
                "select 1 from draft_approval where draftId = ? and requestKey = ?", (draft_id, request_key),
            ).fetchone():
                raise DraftConflict("Idempotency key was already used for another preview")
            _require_head(head, base)
            self._require_unlocked(db, draft_id)
            draft_base, cuts, step = self._review_draft(db, draft_id, version)
            project = _document(db)
            proposal = self._translation_proposal(db, draft_id)
            preview = _draft_preview(project, cuts, json.loads(selection), proposal, step, self.path.parent)
            binding = _approval_binding(draft_id, version, base)
            if draft_base != base or _preview_digest(project_id, binding, preview) != digest:
                raise DraftConflict("Request a fresh preview before committing")

            snapshot = {**_snapshot(db, head), "cutIntervals": preview["cutIntervals"]}
            translated = proposal if "translations" in json.loads(selection) else None
            if translated:
                snapshot["targetLang"] = translated["targetLang"]
            steps = [change for change in preview["changes"] if change["selected"]]
            revision, operation = _append_revision(db, head, snapshot, actor="user", kind="draft-commit", steps=steps)
            cues = project.get("cues", [])
            if translated:
                translations = {cue["id"]: cue for cue in translated["cues"]}
                cues = [{**cue, **{key: translations[cue["id"]][key] for key in _TRANSLATION_FIELDS}} for cue in cues]
            # Resegmented text no longer matches its Translation: flag it, never replace it.
            stale = _resegmented_translations(cues, project["video"]["durationSec"], preview)
            cues = [{**cue, "translationStale": True} if cue["id"] in stale else cue for cue in cues]
            if translated:
                _write_cues(db, revision, {**project, "targetLang": translated["targetLang"]}, cues)
            elif stale:
                _write_cues(db, revision, project, cues)
            else:
                _copy_cues(db, head, revision)
            undo, _ = _history(db, project_id)
            _set_history(db, project_id, [*undo, operation], [])
            if self._running_draft(db) is None:
                db.execute("update project set activeDraftId = null where activeDraftId = ?", (draft_id,))
            result = {"revisionId": revision, "operationId": operation, "affectedIds": preview["affectedIds"]}
            db.execute(
                "update draft_approval set consumedAt = ?, requestKey = ?, response = ? where id = ?",
                (_now(), request_key, json.dumps(result), identity["approvalId"]),
            )
            return result


_TRANSLATION_FIELDS = ("translation", "translationEdited", "translationStale")


def _resegmented_translations(cues: list[dict], duration: float, preview: dict) -> set[str]:
    before, after = (timeline.Timeline(duration, preview[key]) for key in ("beforeCutIntervals", "cutIntervals"))
    translated = [cue for cue in cues if cue.get("translation") is not None]
    return cuesync.resegmented(translated, before, after)


def _translation_target(db: sqlite3.Connection, revision: str) -> str | None:
    snapshot = _snapshot(db, revision)
    if "targetLang" in snapshot:
        return snapshot["targetLang"]
    # Older imports kept their initial target in settings. Revision writes never change it there.
    return json.loads(db.execute("select settings from project").fetchone()[0]).get("targetLang")


def _same_translation_inputs(db: sqlite3.Connection, base: str, head: str) -> bool:
    def inputs(revision: str) -> tuple:
        cues = sorted(_read_cues(db, revision), key=lambda cue: cue["start"])
        fields = ("id", "text", *_TRANSLATION_FIELDS)
        return _translation_target(db, revision), [tuple(cue[key] for key in fields) for cue in cues]

    return inputs(base) == inputs(head)


def _validate_draft_selection(
    cuts: list[dict], selection: list[str], proposal: dict | None, step: dict | None,
) -> None:
    allowed = {f"cut-{index}" for index in range(len(cuts))}
    if proposal:
        allowed.add("translations")
    if step:
        allowed.add(_TIMELINE_CHANGE)
    if len(set(selection)) != len(selection) or not allowed.issuperset(selection):
        raise InvalidDraft("Select valid draft changes")


def _revalidate_filler_step(project: dict, step: dict, folder: Path) -> None:
    before = timeline.Timeline.from_project(project)
    review = step["fillerReview"]
    cues = project.get("cues") or []
    try:
        ranges, evidence = fillers.select(fillers.detect(cues, before, review["terms"]), list(review["cues"]))
        if evidence == review["cues"] and ranges == [tuple(part) for part in step["sourceRangesUs"]]:
            after = before.apply(step)
            warnings = timeline.cut_warnings(before, after, project, folder, set())
            entries = cuesync.changed_entries(cues, before, after)
            if not fillers.needs_review(ranges, entries, warnings):
                return
    except timeline.InvalidTimeline:
        pass
    raise DraftConflict("The filler cuts need new analysis. Find fillers again")


def _draft_preview(
    project: dict, cuts: list[dict], selection: list[str], proposal: dict | None, step: dict | None, folder: Path,
) -> dict:
    _validate_draft_selection(cuts, selection, proposal, step)
    if not selection:
        raise InvalidDraft("Select one or more valid draft changes")
    candidates = {f"cut-{index}": cut for index, cut in enumerate(cuts)}
    selected = set(selection)
    duration = project["video"]["durationSec"]
    before = project.get("cutIntervals", [])
    before_edl = timeline.Timeline(duration, before)
    after = _draft_cuts([*before, *(cut for key, cut in candidates.items() if key in selected)], duration)
    after_edl = timeline.Timeline(duration, after)
    proposed = before_edl.apply(step) if step else None
    if proposed and _TIMELINE_CHANGE in selected:
        after_edl = proposed
        after = [timeline.bounds(cut) for cut in after_edl.cuts]
    if before == after and "translations" not in selected:
        raise InvalidDraft("The selected cuts leave the timeline unchanged")

    def cue_targets(ranges: list[tuple[float, float]]) -> list[str]:
        return [
            cue["id"] for cue in project.get("cues", [])
            if any(cue["start"] < end and cue["end"] > start for start, end in ranges)
        ]

    changes = []
    affected: set[str] = set()
    for key, cut in candidates.items():
        targets = cue_targets(before_edl.uncovered(cut))
        if key in selected:
            affected.update(targets)
        changes.append({
            "changeId": key, "stepId": key, "targetIds": targets, "type": "cut",
            "before": None, "after": {"startUs": _us(cut["start"]), "endUs": _us(cut["end"]), "timeBase": "source"},
            "selected": key in selected, "warnings": ["SOURCE_TIMED_CUES"] if targets else [],
        })

    if proposed:
        targets = cue_targets(before_edl.changed_ranges(proposed))
        is_selected = _TIMELINE_CHANGE in selected
        if is_selected:
            affected.update(targets)
        changes.append({
            "changeId": _TIMELINE_CHANGE, "stepId": _TIMELINE_CHANGE, "type": "timeline",
            "targetIds": targets, "before": before, "after": proposed.document(),
            "selected": is_selected, "warnings": ["SOURCE_TIMED_CUES"] if targets else [],
        })

    if proposal:
        changes.append({
            "changeId": "translations", "stepId": "translations", "type": "translate",
            "targetIds": [cue["id"] for cue in proposal["cues"]],
            "before": project.get("targetLang"), "after": proposal["targetLang"],
            "selected": "translations" in selected, "warnings": [],
        })

    warnings = ["SOURCE_TIMED_CUES"] if affected else []
    translation_ids = {cue["id"] for cue in proposal["cues"] if cue.get("translation")} if (
        proposal and "translations" in selected
    ) else set()
    warnings.extend(timeline.cut_warnings(before_edl, after_edl, project, folder, translation_ids))
    cue_sync = cuesync.changed_entries(project.get("cues", []), before_edl, after_edl)
    if any(entry["review"] for entry in cue_sync):
        warnings.append("CUE_REVIEW_REQUIRED")

    return {
        "changes": changes, "affectedIds": sorted(affected), "eligible": True,
        "warnings": warnings, "cueSync": cue_sync,
        **({"translationProposal": proposal} if "translations" in selected else {}),
        "beforeCutIntervals": before, "cutIntervals": after,
        "duration": {"beforeUs": before_edl.preview_us, "afterUs": after_edl.preview_us, "timeBase": "preview"},
    }


def _draft_cuts(cuts: list[dict], duration: float) -> list[dict]:
    try:
        edl = timeline.Timeline(duration, cuts)
    except timeline.InvalidTimeline as error:
        raise InvalidDraft(str(error)) from error
    return [timeline.bounds(cut) for cut in edl.cuts]


def ai_grants(path: Path) -> dict[str, list[str]]:
    with _open(path) as db:
        grants: dict[str, list[str]] = {}
        for destination, kind in db.execute("select destinationId, dataType from ai_grant order by dataType"):
            grants.setdefault(destination, []).append(kind)
        return grants


def set_ai_grant(path: Path, destination: str, kind: str, allowed: bool) -> None:
    with _open(path, write=True) as db:
        if allowed:
            db.execute("insert or ignore into ai_grant values (?, ?)", (destination, kind))
        else:
            db.execute("delete from ai_grant where destinationId = ? and dataType = ?", (destination, kind))


def record_ai_usage(path: Path, destination: str, model: str, endpoint: str, counters: dict) -> None:
    with _open(path, write=True, timeout=0.1) as db:
        db.execute("insert into ai_usage values (?, ?, ?, ?)", (destination, model, endpoint, json.dumps(counters)))


def ai_usage(path: Path) -> list[dict]:
    with _open(path) as db:
        usage: dict[str, dict] = {}
        for destination, model, endpoint, counters in db.execute("select * from ai_usage"):
            totals = usage.setdefault(destination, {
                "destinationId": destination, "model": model, "endpoint": endpoint,
                "calls": 0, "audioSeconds": 0, "frames": 0,
                "inferenceSeconds": 0, "cacheHits": 0,
                "inputTokens": None, "outputTokens": None, "totalTokens": None, "points": None,
            })
            for metric, value in json.loads(counters).items():
                totals[metric] = (totals[metric] or 0) + value
        return list(usage.values())
