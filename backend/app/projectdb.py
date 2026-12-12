"""One SQLite database per Project: `project.db` beside its media.

Callers see the same Project document the JSON store used to hold. Revisions,
operations and the history cursor exist from the first write; later tickets add
more relations. Until revision commits land, edits rewrite the head revision in
place inside one transaction.
"""

import hashlib
import json
import secrets
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from app.project_paths import project_path
from app import style as styles

SCHEMA_VERSION = 1
SOURCE_ASSET = "a_source"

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

# Top-level document fields with their own home; everything else rides in project.settings.
_MODELED = {"id", "name", "createdAt", "updatedAt", "video", "style", "displayMode", "cues"}
_CUE_KEYS = {"id", "start", "end", "text", "translation", "translationStale", "translationEdited"}


class ProjectUnreadable(Exception):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(6)}"


def _us(seconds: float) -> int:
    return round(seconds * 1_000_000)


def _connect(path: Path) -> sqlite3.Connection:
    for suffix in ("", "-journal", "-wal", "-shm"):
        project_path(path.parent, path.name + suffix)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    db.execute("pragma foreign_keys = on")
    return db


@contextmanager
def _open(path: Path, write: bool = False) -> Iterator[sqlite3.Connection]:
    try:
        with closing(_connect(path)) as db:
            version = db.execute("pragma user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise ProjectUnreadable("This Project was saved by a newer version of SubStudio AI")
            if version != SCHEMA_VERSION:
                raise ProjectUnreadable("This Project's database has no recognised schema")
            if write:
                db.execute("begin immediate")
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
        for statement in filter(str.strip, _SCHEMA.split(";")):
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
    db.execute("delete from translation where revisionId = ?", (revision,))
    db.execute("delete from cue where revisionId = ?", (revision,))
    target = document.get("targetLang")
    for ordinal, raw in enumerate(cues):
        cue = _cue_document(raw)
        extra = {k: v for k, v in cue.items() if k not in _CUE_KEYS}
        db.execute(
            "insert into cue values (?, ?, ?, null, '[]', ?, ?, null, ?, 1, null, null, '{}', ?)",
            (revision, cue["id"], ordinal, _us(cue["start"]), _us(cue["end"]), cue["text"], json.dumps(extra)),
        )
        if cue["translation"] is not None or cue["translationStale"] or cue["translationEdited"]:
            db.execute(
                "insert into translation values (?, ?, ?, ?, ?, ?, ?)",
                (revision, cue["id"], target, cue["translation"], cue["translationStale"],
                 cue["translationEdited"], hashlib.sha256(cue["text"].encode()).hexdigest()),
            )


def read(path: Path) -> dict:
    with _open(path) as db:
        row = db.execute(
            "select id, name, headRevision, createdAt, updatedAt, settings, sourceAssetId from project"
        ).fetchone()
        if row is None:
            raise ProjectUnreadable("This Project's database holds no Project")
        project_id, name, head, created, updated, settings, asset_id = row
        path_, media = db.execute("select relativePath, media from asset where id = ?", (asset_id,)).fetchone()
        snapshot = json.loads(db.execute("select snapshot from revision where id = ?", (head,)).fetchone()[0])
        cues = []
        for cue_id, start, end, text, extra, translation in db.execute(
            "select c.cueId, c.startUs, c.endUs, c.text, c.extra, "
            "json_array(t.text, t.stale, t.edited) from cue c "
            "left join translation t on t.revisionId = c.revisionId and t.cueId = c.cueId "
            "where c.revisionId = ? order by c.ordinal",
            (head,),
        ):
            shown, stale, edited = json.loads(translation)
            cues.append({
                **json.loads(extra), "id": cue_id, "start": start / 1_000_000, "end": end / 1_000_000,
                "text": text, "translation": shown,
                "translationStale": bool(stale), "translationEdited": bool(edited),
            })
    document: dict[str, Any] = {
        **json.loads(settings),
        "id": project_id, "name": name, "createdAt": created, "updatedAt": updated,
        "video": {"file": path_, **json.loads(media)},
        "style": snapshot["style"],
    }
    if "displayMode" in snapshot:
        document["displayMode"] = snapshot["displayMode"]
    # A Project that never had Cues omits the field, as the JSON store did.
    if snapshot.get("hasCues"):
        document["cues"] = cues
    return {**document, "schemaVersion": SCHEMA_VERSION, "revisionId": head}


def write_fields(path: Path, fields: dict) -> None:
    """Replace top-level fields of the Project document in one transaction."""
    with _open(path, write=True) as db:
        project_id, head, settings = db.execute("select id, headRevision, settings from project").fetchone()
        settings = json.loads(settings)
        snapshot = json.loads(db.execute("select snapshot from revision where id = ?", (head,)).fetchone()[0])
        name = None
        for key, value in fields.items():
            if key == "name":
                name = value
            elif key == "style":
                snapshot["style"] = value
            elif key == "displayMode":
                snapshot["displayMode"] = value
            elif key == "cues":
                snapshot["hasCues"] = fields["cues"] is not None
            elif key not in _MODELED:
                settings[key] = value
        if fields.get("cues") is not None:
            _write_cues(db, head, {"targetLang": settings.get("targetLang")}, fields["cues"])
        db.execute("update revision set snapshot = ? where id = ?", (json.dumps(snapshot), head))
        db.execute(
            "update project set name = coalesce(?, name), settings = ?, updatedAt = ?",
            (name, json.dumps(settings), _now()),
        )


def check(path: Path) -> None:
    """Raise unless the database passes SQLite's own integrity and foreign-key checks."""
    with _open(path) as db:
        if db.execute("pragma integrity_check").fetchall() != [("ok",)]:
            raise ProjectUnreadable("The database failed its integrity check")
        if db.execute("pragma foreign_key_check").fetchall():
            raise ProjectUnreadable("The database has dangling references")
