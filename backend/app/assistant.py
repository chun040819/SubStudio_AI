"""Project-scoped Assistant conversations (p1-expansion #34).

A conversation, its messages, the last target and a short summary live in the
Project's own `project.db`, so reopening the Project restores them and another
Project can never see them. A turn first reads the Project as it is now: the
revision, the active Draft and every Cue. Targets are resolved from that fresh
state in a fixed order and never widen on their own; when a request cannot be
pinned to specific Cues the Assistant asks. Clearing a conversation removes only
chat rows, never revisions or Edit History. Nothing here calls a model or edits a Cue.
"""

import hashlib
import json
import secrets
import sqlite3
import unicodedata
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app import glossary, migration, timeline
from app.projectdb import RevisionConflict
from app.projects import HistoryUnavailable, ProjectStore
from app.project_paths import project_path

MAX_REFERENCES = 20
"""Cue references kept on one message."""
MAX_PAGE = 100
EXCERPT_CONTEXT = 24
_TITLE = 60
_SUMMARY = 300

_SCHEMA = (
    "create table if not exists conversation ("
    "id text primary key, title text not null, summary text not null, lastTarget text, "
    "createdAt text not null, updatedAt text not null)",
    "create table if not exists message ("
    "id text primary key, conversationId text not null, ordinal integer not null, revisionId text not null, "
    "draftId text, role text not null, kind text not null, body text not null, data text not null, "
    "operationIds text not null, targetRefs text not null, createdAt text not null, "
    "unique (conversationId, ordinal))",
    "create index if not exists message_by_conversation on message (conversationId, ordinal)",
)


class ConversationNotFound(Exception):
    pass


class InvalidAssistantRequest(Exception):
    pass


class TextRange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cueId: str
    start: Annotated[int, Field(ge=0)]
    end: Annotated[int, Field(gt=0)]
    text: str = Field(min_length=1, max_length=4000)
    """The substring the user saw; a changed Cue no longer matches it."""

    @model_validator(mode="after")
    def _ordered(self) -> "TextRange":
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class Interval(BaseModel):
    model_config = ConfigDict(extra="forbid")

    startUs: Annotated[int, Field(ge=0)]
    endUs: Annotated[int, Field(gt=0)]
    timeBase: timeline.TimeBase = "preview"

    @model_validator(mode="after")
    def _ordered(self) -> "Interval":
        if self.endUs <= self.startUs:
            raise ValueError("endUs must be after startUs")
        return self


class Scope(BaseModel):
    """Exactly one of all, cueIds, textRange or interval."""

    model_config = ConfigDict(extra="forbid")

    all: Literal[True] | None = None
    cueIds: Annotated[list[str], Field(min_length=1, max_length=500)] | None = None
    textRange: TextRange | None = None
    interval: Interval | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> "Scope":
        if sum(item is not None for item in (self.all, self.cueIds, self.textRange, self.interval)) != 1:
            raise ValueError("Send exactly one of all, cueIds, textRange or interval")
        return self


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=200)
    mode: Literal["literal", "term"] = "literal"
    """`term` also looks for the Project Glossary's aliases and common recognition errors."""


class MessageBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=4000)
    revisionId: str
    draftId: str | None = None
    target: Scope | None = None
    """An explicit target the user named; it outranks everything else."""
    scope: Scope | None = None
    """What the user has selected in the editor right now."""
    playheadUs: Annotated[int, Field(ge=0)] | None = None
    search: Search | None = None
    edit: bool = False


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def _database(store: ProjectStore, project_id: str) -> Path:
    path = project_path(store.folder(project_id), migration.DATABASE)
    if not path.is_file():
        raise HistoryUnavailable("Open the Project before using the Assistant")
    return path


def _connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    for statement in _SCHEMA:
        db.execute(statement)
    return db


# --- Conversations -------------------------------------------------------------------


def _summary_row(row: tuple, count: int) -> dict:
    return {"id": row[0], "title": row[1], "summary": row[2], "createdAt": row[3], "updatedAt": row[4],
            "messageCount": count}


def _conversation(db: sqlite3.Connection, conversation_id: str) -> dict:
    row = db.execute(
        "select id, title, summary, createdAt, updatedAt from conversation where id = ?", (conversation_id,)
    ).fetchone()
    if row is None:
        raise ConversationNotFound("This conversation does not exist in this Project")
    count = db.execute("select count(*) from message where conversationId = ?", (conversation_id,)).fetchone()[0]
    return _summary_row(row, count)


def list_conversations(store: ProjectStore, project_id: str) -> dict:
    with closing(_connect(_database(store, project_id))) as db:
        rows = db.execute(
            "select c.id, c.title, c.summary, c.createdAt, c.updatedAt, "
            "(select count(*) from message m where m.conversationId = c.id) "
            "from conversation c order by c.updatedAt desc, c.id"
        ).fetchall()
        return {"items": [_summary_row(row[:5], row[5]) for row in rows], "nextCursor": None}


def create_conversation(store: ProjectStore, project_id: str, title: str = "") -> dict:
    title = unicodedata.normalize("NFC", title).strip()[:_TITLE]
    now = _now()
    identifier = f"c_{secrets.token_hex(6)}"
    with closing(_connect(_database(store, project_id))) as db:
        db.execute(
            "insert into conversation (id, title, summary, lastTarget, createdAt, updatedAt) values (?, ?, '', null, ?, ?)",
            (identifier, title, now, now),
        )
        return _conversation(db, identifier)


def delete_conversation(store: ProjectStore, project_id: str, conversation_id: str) -> None:
    """Remove the chat only. Revisions, operations and Edit History are other tables and stay."""
    with closing(_connect(_database(store, project_id))) as db:
        db.execute("begin immediate")
        try:
            _conversation(db, conversation_id)
            db.execute("delete from message where conversationId = ?", (conversation_id,))
            db.execute("delete from conversation where id = ?", (conversation_id,))
            db.execute("commit")
        except BaseException:
            if db.in_transaction:
                db.execute("rollback")
            raise


def _message(row: tuple) -> dict:
    return {
        "id": row[0], "conversationId": row[1], "ordinal": row[2], "revisionId": row[3], "draftId": row[4],
        "role": row[5], "kind": row[6], "body": row[7], "data": json.loads(row[8]),
        "operationIds": json.loads(row[9]), "targetRefs": json.loads(row[10]), "createdAt": row[11],
    }


_MESSAGE_COLUMNS = (
    "id, conversationId, ordinal, revisionId, draftId, role, kind, body, data, operationIds, targetRefs, createdAt"
)


def read_messages(
    store: ProjectStore, project_id: str, conversation_id: str, after: int = 0, limit: int = MAX_PAGE,
) -> dict:
    limit = max(1, min(limit, MAX_PAGE))
    with closing(_connect(_database(store, project_id))) as db:
        conversation = _conversation(db, conversation_id)
        rows = db.execute(
            f"select {_MESSAGE_COLUMNS} from message where conversationId = ? and ordinal > ? "
            "order by ordinal limit ?",
            (conversation_id, after, limit + 1),
        ).fetchall()
        items = [_message(row) for row in rows[:limit]]
        return {
            "conversation": conversation, "items": items,
            "nextCursor": items[-1]["ordinal"] if len(rows) > limit else None,
        }


# --- Current state -------------------------------------------------------------------


def _context(store: ProjectStore, project_id: str, body: MessageBody) -> tuple[dict, dict]:
    """The Project as it is now. The caller's revision must still be the head."""
    project = store.read(project_id)
    revision = project.get("revisionId")
    if revision is None:
        raise HistoryUnavailable("Open the Project before using the Assistant")
    if body.revisionId != revision:
        raise RevisionConflict("The Project changed. Reload it before sending another message")
    drafts = store.drafts(project_id).read()
    known = {draft["id"]: draft for draft in drafts["drafts"]}
    draft_id = body.draftId if body.draftId is not None else drafts["activeDraftId"]
    if draft_id is not None and draft_id not in known:
        raise InvalidAssistantRequest("This draft does not exist in this Project")
    draft = known.get(draft_id)
    return project, {
        "revisionId": revision,
        "draft": None if draft is None else {"id": draft["id"], "name": draft.get("name"), "version": draft.get("version")},
        "cueCount": len(project.get("cues") or []),
    }


def _us(seconds: float) -> int:
    return timeline.microseconds(seconds)


# --- Targets -------------------------------------------------------------------------


def _describe_scope(scope: Scope) -> dict:
    if scope.all:
        return {"all": True}
    if scope.cueIds is not None:
        return {"cueIds": scope.cueIds}
    if scope.textRange is not None:
        return {"textRange": scope.textRange.model_dump()}
    assert scope.interval is not None
    return {"interval": scope.interval.model_dump()}


def source_ranges(project: dict, window: Interval) -> list[tuple[int, int]]:
    if window.timeBase == "source":
        return [(window.startUs, window.endUs)]
    edl = timeline.Timeline.from_project(project)
    mapped = edl.map([timeline.bounds((window.startUs, window.endUs))], "preview")
    return [(item["source"]["startUs"], item["source"]["endUs"]) for item in mapped]


def _from_scope(project: dict, scope: Scope) -> tuple[list[dict], str | None, list[str]]:
    """Cues a scope names now, why it no longer fits (or None), and the Cue ids at fault."""
    cues = project.get("cues") or []
    by_id = {cue["id"]: cue for cue in cues}
    if scope.all:
        return cues, None, []
    if scope.cueIds is not None:
        missing = [cue_id for cue_id in scope.cueIds if cue_id not in by_id]
        if missing:
            return [], "staleTarget", missing
        return [by_id[cue_id] for cue_id in dict.fromkeys(scope.cueIds)], None, []
    if scope.textRange is not None:
        found = scope.textRange
        cue = by_id.get(found.cueId)
        if cue is None:
            return [], "staleTarget", [found.cueId]
        if found.end > len(cue["text"]) or cue["text"][found.start:found.end] != found.text:
            return [], "staleSelection", [found.cueId]
        return [cue], None, []
    assert scope.interval is not None
    spans = source_ranges(project, scope.interval)
    return [
        cue for cue in cues
        if any(_us(cue["start"]) < end and start < _us(cue["end"]) for start, end in spans)
    ], None, []


def _target_state(cues: list[dict], *, all_cues: bool = False, ambiguous: bool = False) -> dict:
    return {
        "all": all_cues, "ambiguous": ambiguous,
        "cueIds": [cue["id"] for cue in cues], "hashes": {cue["id"]: _digest(cue["text"]) for cue in cues},
    }


def _recheck_prior(project: dict, prior: dict) -> tuple[list[dict] | None, str | None, list[str]]:
    """The prior target against today's Cues, or why it cannot be trusted."""
    cues = project.get("cues") or []
    if prior.get("all"):
        return cues, None, []
    by_id = {cue["id"]: cue for cue in cues}
    changed = [
        cue_id for cue_id in prior["cueIds"]
        if cue_id not in by_id or _digest(by_id[cue_id]["text"]) != prior["hashes"].get(cue_id)
    ]
    if changed:
        return None, "stalePrior", changed
    return [by_id[cue_id] for cue_id in prior["cueIds"]], None, []


def _resolve(project: dict, body: MessageBody, prior: dict | None, draft_changed: bool) -> dict:
    """Q43: explicit target, selected text, selected Cues or range, prior target, playhead Cue."""
    for source, scope in (("explicit", body.target), ("selection", body.scope)):
        if scope is None:
            continue
        cues, reason, affected = _from_scope(project, scope)
        if reason:
            return {"status": "needsInput", "reason": reason, "source": source, "affectedIds": affected}
        if not cues:
            return {"status": "needsInput", "reason": "emptySelection", "source": source, "affectedIds": []}
        kind = "selectedText" if scope.textRange is not None and source == "selection" else source
        return {"status": "resolved", "source": kind, "scope": _describe_scope(scope), "cues": cues,
                "all": bool(scope.all)}
    if prior is not None and prior.get("all"):
        # "Everything" names no particular Cue, so a draft switch or a Cue edit cannot make it stale.
        return {"status": "resolved", "source": "prior", "scope": {"all": True}, "cues": project.get("cues") or [], "all": True}
    if prior is not None:
        if draft_changed:
            return {"status": "needsInput", "reason": "draftChanged", "source": "prior", "affectedIds": prior["cueIds"][:MAX_REFERENCES]}
        if prior.get("ambiguous"):
            return {"status": "needsInput", "reason": "ambiguousPrior", "source": "prior", "affectedIds": prior["cueIds"][:MAX_REFERENCES],
                    "candidateTotal": len(prior["cueIds"]), "candidates": _recheck_prior(project, prior)[0]}
        cues, reason, affected = _recheck_prior(project, prior)
        if reason or cues is None:
            return {"status": "needsInput", "reason": reason or "stalePrior", "source": "prior", "affectedIds": affected}
        if prior.get("textRange"):
            scope = Scope(textRange=TextRange.model_validate(prior["textRange"]))
            _, reason, affected = _from_scope(project, scope)
            if reason:
                return {"status": "needsInput", "reason": reason, "source": "prior", "affectedIds": affected}
            return {"status": "resolved", "source": "prior", "scope": _describe_scope(scope), "cues": cues, "all": False}
        prior_scope = {"all": True} if prior.get("all") else {"cueIds": prior["cueIds"]}
        if prior.get("interval"):
            scope = Scope.model_validate({"interval": prior["interval"]})
            now, _, _ = _from_scope(project, scope)
            if {cue["id"] for cue in now} != set(prior["cueIds"]):
                return {"status": "needsInput", "reason": "stalePrior", "source": "prior", "affectedIds": prior["cueIds"]}
            prior_scope = {"interval": prior["interval"]}
        return {"status": "resolved", "source": "prior", "scope": prior_scope, "cues": cues, "all": bool(prior.get("all"))}
    if body.playheadUs is not None:
        at = body.playheadUs
        under = [cue for cue in project.get("cues") or [] if _us(cue["start"]) <= at < _us(cue["end"])]
        if len(under) == 1:
            return {"status": "resolved", "source": "playhead", "scope": {"cueIds": [under[0]["id"]]}, "cues": under, "all": False}
        if under:
            return {"status": "needsInput", "reason": "ambiguousPlayhead", "source": "playhead",
                    "affectedIds": [cue["id"] for cue in under], "candidates": under}
    return {"status": "needsInput", "reason": "noTarget", "source": None, "affectedIds": []}


# --- Search --------------------------------------------------------------------------


def _fold(text: str) -> tuple[str, list[int]]:
    """Case- and width-folded text with, for each folded character, its index in `text`."""
    folded: list[str] = []
    origin: list[int] = []
    for index, char in enumerate(text):
        piece = unicodedata.normalize("NFKC", char).casefold()
        folded.append(piece)
        origin.extend([index] * len(piece))
    return "".join(folded), origin


def _terms(store: ProjectStore, project_id: str, search: Search) -> list[str]:
    terms = [search.query.strip()]
    if search.mode == "term":
        needle = _fold(terms[0])[0]
        for entry in glossary.read(store, project_id)["items"]:
            forms = [entry["canonical"], *entry["aliases"], *entry["variants"]]
            if any(_fold(form)[0] == needle for form in forms):
                terms.extend(form for form in forms if form not in terms)
    return [term for term in terms if term]


def _excerpt(text: str, start: int, end: int) -> dict:
    lead = max(0, start - EXCERPT_CONTEXT)
    tail = min(len(text), end + EXCERPT_CONTEXT)
    prefix = "…" if lead else ""
    shown = prefix + text[lead:tail] + ("…" if tail < len(text) else "")
    return {"text": shown, "from": len(prefix) + start - lead, "to": len(prefix) + end - lead}


def _reference(cue: dict, row: str, text: str, start: int, end: int, matches: int, term: str) -> dict:
    return {
        "cueId": cue["id"], "row": row, "startUs": _us(cue["start"]), "endUs": _us(cue["end"]),
        "timeBase": "source", "textHash": _digest(text), "matched": term, "matches": matches,
        "range": {"start": start, "end": end}, "excerpt": _excerpt(text, start, end),
    }


def _find(cues: list[dict], terms: list[str]) -> list[dict]:
    needles = [(term, _fold(term)[0]) for term in terms]
    found: list[dict] = []
    for cue in cues:
        for row, text in (("original", cue.get("text") or ""), ("translation", cue.get("translation") or "")):
            if not text:
                continue
            folded, origin = _fold(text)
            best: tuple[int, int, str] | None = None
            count = 0
            for term, needle in needles:
                at = folded.find(needle) if needle else -1
                while at != -1:
                    count += 1
                    start = origin[at]
                    end = origin[at + len(needle) - 1] + 1
                    if best is None or start < best[0]:
                        best = (start, end, term)
                    at = folded.find(needle, at + len(needle))
            if best:
                found.append(_reference(cue, row, text, best[0], best[1], count, best[2]))
    return found


def _cue_references(cues: list[dict]) -> list[dict]:
    return [
        {"cueId": cue["id"], "row": "original", "startUs": _us(cue["start"]), "endUs": _us(cue["end"]),
         "timeBase": "source", "textHash": _digest(cue["text"]), "matches": 0, "range": None,
         "excerpt": {"text": cue["text"], "from": 0, "to": 0}}
        for cue in cues[:MAX_REFERENCES]
    ]


def target_page(
    store: ProjectStore, project_id: str, conversation_id: str, after: int = 0, limit: int = MAX_REFERENCES,
) -> dict:
    """The stored target's Cues against today's Project, a page at a time, so a follow-up can pick any hit."""
    limit = max(1, min(limit, MAX_PAGE))
    after = max(0, after)
    project = store.read(project_id)
    with closing(_connect(_database(store, project_id))) as db:
        _conversation(db, conversation_id)
        stored = db.execute("select lastTarget from conversation where id = ?", (conversation_id,)).fetchone()[0]
    prior = json.loads(stored) if stored else None
    if prior is None:
        return {"items": [], "total": 0, "nextOffset": None}
    by_id = {cue["id"]: cue for cue in project.get("cues") or []}
    cues = (project.get("cues") or []) if prior.get("all") else [by_id[i] for i in prior["cueIds"] if i in by_id]
    window = cues[after:after + limit]
    terms = prior.get("terms") or []
    found = {ref["cueId"]: ref for ref in _find(window, terms)} if terms else {}
    items = [found.get(cue["id"]) or _cue_references([cue])[0] for cue in window]
    return {"items": items, "total": len(cues), "nextOffset": after + limit if after + limit < len(cues) else None}


# --- Used by the Agent tools (#35) ---------------------------------------------------


def turn_state(store: ProjectStore, project_id: str, conversation_id: str, body: MessageBody) -> dict:
    """Fresh Project, context, prior target and whether the draft changed since the last message."""
    path = _database(store, project_id)
    project, context = _context(store, project_id, body)
    draft_id = context["draft"]["id"] if context["draft"] else None
    with closing(_connect(path)) as db:
        _conversation(db, conversation_id)
        stored = db.execute("select lastTarget from conversation where id = ?", (conversation_id,)).fetchone()[0]
        previous = db.execute(
            "select draftId from message where conversationId = ? order by ordinal desc limit 1", (conversation_id,)
        ).fetchone()
    return {
        "project": project, "context": context, "draftId": draft_id,
        "prior": json.loads(stored) if stored else None,
        "draftChanged": previous is not None and previous[0] != draft_id,
    }


def resolve_target(project: dict, body: MessageBody, prior: dict | None, draft_changed: bool) -> dict:
    return _resolve(project, body, prior, draft_changed)


def from_scope(project: dict, scope: Scope) -> tuple[list[dict], str | None, list[str]]:
    return _from_scope(project, scope)


def target_state(cues: list[dict]) -> dict:
    return _target_state(cues)


def search_cues(store: ProjectStore, project_id: str, cues: list[dict], search: Search) -> tuple[list[str], list[dict]]:
    terms = _terms(store, project_id, search)
    return terms, _find(cues, terms)


def references(cues: list[dict]) -> list[dict]:
    return _cue_references(cues)


def find_message(store: ProjectStore, project_id: str, conversation_id: str, kind: str, call_id: str) -> dict | None:
    """The stored message of `kind` whose data carries `call_id`, if the conversation has one."""
    with closing(_connect(_database(store, project_id))) as db:
        _conversation(db, conversation_id)
        row = db.execute(
            f"select {_MESSAGE_COLUMNS} from message where conversationId = ? and kind = ? "
            "and json_extract(data, '$.callId') = ? order by ordinal limit 1",
            (conversation_id, kind, call_id),
        ).fetchone()
    return None if row is None else _message(row)


def latest_plan(store: ProjectStore, project_id: str, conversation_id: str, plan_id: str) -> dict | None:
    """The newest version of a compound plan; every change to a plan appends a new `plan` message."""
    with closing(_connect(_database(store, project_id))) as db:
        _conversation(db, conversation_id)
        row = db.execute(
            f"select {_MESSAGE_COLUMNS} from message where conversationId = ? and kind = 'plan' "
            "and json_extract(data, '$.planId') = ? order by ordinal desc limit 1",
            (conversation_id, plan_id),
        ).fetchone()
    return None if row is None else _message(row)


def append_result_row(
    db: sqlite3.Connection, conversation_id: str, *, revision_id: str, draft_id: str | None,
    kind: str, body: str, data: dict, operation_ids: list[str], refs: list[dict], next_target: dict | None,
) -> dict:
    """Append inside the caller's write transaction."""
    _conversation(db, conversation_id)
    ordinal = db.execute(
        "select coalesce(max(ordinal), 0) from message where conversationId = ?", (conversation_id,)
    ).fetchone()[0]
    now = _now()
    row = (
        f"m_{secrets.token_hex(6)}", conversation_id, ordinal + 1, revision_id, draft_id, "assistant", kind,
        body, json.dumps(data, ensure_ascii=False), json.dumps(operation_ids),
        json.dumps(refs, ensure_ascii=False), now,
    )
    db.execute(f"insert into message ({_MESSAGE_COLUMNS}) values (?,?,?,?,?,?,?,?,?,?,?,?)", row)
    if next_target is not None:
        db.execute("update conversation set lastTarget = ? where id = ?", (json.dumps(next_target), conversation_id))
    db.execute("update conversation set updatedAt = ? where id = ?", (now, conversation_id))
    return _message(row)


def append_result(store: ProjectStore, project_id: str, conversation_id: str, **fields) -> dict:
    """One assistant message. The target stays unless `next_target` replaces it."""
    with closing(_connect(_database(store, project_id))) as db:
        db.execute("begin immediate")
        result = append_result_row(db, conversation_id, **fields)
        db.execute("commit")
        return result


def read_message(store: ProjectStore, project_id: str, conversation_id: str, message_id: str) -> dict:
    with closing(_connect(_database(store, project_id))) as db:
        _conversation(db, conversation_id)
        row = db.execute(
            f"select {_MESSAGE_COLUMNS} from message where conversationId = ? and id = ?",
            (conversation_id, message_id),
        ).fetchone()
    if row is None:
        raise ConversationNotFound("This preview does not exist in this conversation")
    return _message(row)


# --- A turn --------------------------------------------------------------------------


def _fallback(kind: str, data: dict) -> str:
    """English text for clients that do not render `kind` themselves."""
    if kind == "search":
        return f"{data['total']} matching Cue rows"
    if kind == "target":
        return f"Target: {data['count']} Cue(s)"
    return f"Which Cues do you mean? ({data['reason']})"


def send_message(store: ProjectStore, project_id: str, conversation_id: str, body: MessageBody) -> dict:
    path = _database(store, project_id)
    project, context = _context(store, project_id, body)
    text = unicodedata.normalize("NFC", body.text).strip()
    if not text:
        raise InvalidAssistantRequest("Write a message first")
    draft_id = context["draft"]["id"] if context["draft"] else None

    # The Glossary lives in the same database file: read it before this write transaction holds the lock.
    terms = _terms(store, project_id, body.search) if body.search is not None else []

    with closing(_connect(path)) as db:
        # The prior target and the ordinal are read inside the write transaction, so two sends in one
        # conversation run one after the other and the second sees the first one's target.
        db.execute("begin immediate")
        try:
            _conversation(db, conversation_id)
            stored = db.execute("select lastTarget from conversation where id = ?", (conversation_id,)).fetchone()[0]
            prior = json.loads(stored) if stored else None
            previous = db.execute(
                "select draftId from message where conversationId = ? order by ordinal desc limit 1", (conversation_id,)
            ).fetchone()
            draft_changed = previous is not None and previous[0] != draft_id

            next_target: dict | None = prior
            if body.search is not None:
                scoped = body.target or body.scope
                forget = draft_changed and not (prior or {}).get("all")
                if forget:
                    next_target = None
                if scoped is not None:
                    cues, reason, affected = _from_scope(project, scoped)
                    scope_desc: dict = _describe_scope(scoped)
                else:
                    cues, reason, affected, scope_desc = project.get("cues") or [], None, [], {"all": True}
                if reason:
                    kind, data, refs = "needsInput", {
                        "reason": reason, "source": "explicit" if body.target else "selection", "affectedIds": affected,
                    }, []
                else:
                    found = _find(cues, terms)
                    kind = "search"
                    data = {"query": body.search.query, "mode": body.search.mode, "terms": terms, "scope": scope_desc,
                            "total": len(found), "cueTotal": len({ref["cueId"] for ref in found}),
                            "truncated": len(found) > MAX_REFERENCES}
                    refs = found[:MAX_REFERENCES]
                    hit_ids = list(dict.fromkeys(ref["cueId"] for ref in found))
                    by_id = {cue["id"]: cue for cue in cues}
                    hits = [by_id[cue_id] for cue_id in hit_ids]
                    if hits:
                        next_target = _target_state(hits, ambiguous=len(hits) > 1)
                        next_target["terms"] = terms
                    elif forget:
                        next_target = None
            else:
                resolved = _resolve(project, body, prior, draft_changed)
                if resolved["status"] == "resolved":
                    chosen = resolved["cues"]
                    kind = "target"
                    data = {"source": resolved["source"], "scope": resolved["scope"], "count": len(chosen)}
                    refs = _cue_references(chosen)
                    next_target = _target_state(chosen, all_cues=resolved["all"])
                    for key in ("textRange", "interval"):
                        if selected := resolved["scope"].get(key):
                            next_target[key] = selected
                else:
                    kind = "needsInput"
                    data = {"reason": resolved["reason"], "source": resolved["source"], "affectedIds": resolved["affectedIds"]}
                    if "candidateTotal" in resolved:
                        data["candidateTotal"] = resolved["candidateTotal"]
                    refs = _cue_references(resolved.get("candidates") or [])
                    if resolved["reason"] in {"draftChanged", "stalePrior"}:
                        next_target = None

            ordinal = db.execute(
                "select coalesce(max(ordinal), 0) from message where conversationId = ?", (conversation_id,)
            ).fetchone()[0]
            now = _now()
            rows = []
            for step, (role, row_kind, row_body, row_data, row_refs) in enumerate((
                ("user", "text", text, {"search": body.search.model_dump() if body.search else None}, []),
                ("assistant", kind, _fallback(kind, data), data, refs),
            ), start=1):
                row = (
                    f"m_{secrets.token_hex(6)}", conversation_id, ordinal + step, context["revisionId"], draft_id, role,
                    row_kind, row_body, json.dumps(row_data, ensure_ascii=False), "[]",
                    json.dumps(row_refs, ensure_ascii=False), now,
                )
                db.execute(f"insert into message ({_MESSAGE_COLUMNS}) values (?,?,?,?,?,?,?,?,?,?,?,?)", row)
                rows.append(_message(row))
            count = len(next_target["cueIds"]) if next_target else 0
            summary = f"{text[:120]} ({count} Cues)" if count else text[:_SUMMARY]
            db.execute(
                "update conversation set summary = ?, lastTarget = ?, updatedAt = ?, "
                "title = case when title = '' then ? else title end where id = ?",
                (summary[:_SUMMARY], json.dumps(next_target) if next_target else None, now, text[:_TITLE], conversation_id),
            )
            conversation = _conversation(db, conversation_id)
            db.execute("commit")
        except BaseException:
            if db.in_transaction:
                db.execute("rollback")
            raise
    return {"conversation": conversation, "user": rows[0], "assistant": rows[1],
            "context": {**context, "draftChanged": draft_changed}}

