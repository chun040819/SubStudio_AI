"""Single-step Agent tools (p1-expansion #35).

One typed registry serves both ways a model can ask for a tool: a native tool call (an
object) and the JSON fallback (text holding that object). Both are reduced to the same
`{callId, tool, args}` object and pass the same checks, so the allowlist, the schemas, the
Project scope and the impact policy cannot drift apart. Nothing in a call can name a
Project, a path, a command or an approval: those come from the trusted request and the
server's own records, and any extra field is rejected.

Policy (ADR 0017) is enforced here, outside the model. Reads run directly, subject to
data consent. The only edit that applies without a confirmation is one reversible style
property on one Cue, and it lands as one revision the user can Undo. Every other edit
comes back as `needsApproval` with the change it would make and writes nothing; approval
belongs to the UI. A `callId` runs at most once per conversation, so a retry, or the same
call sent again through the fallback, returns the stored result instead of editing twice.
"""

import hashlib
import json
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from app import assistant, highlights, projectdb, protection
from app.assistant import Scope, TextRange
from app.config import Settings
from app.project_ai import ProjectAI
from app.projects import ProjectStore

MAX_RESULTS = 20
MAX_REPLACEMENTS = 20
MAX_RAW = 20_000
_CONTEXT_FIELDS = ("media", "language", "style", "selection", "playhead", "draft", "history")
_FENCE = re.compile(r"\A```(?:json)?\s*(.*?)\s*```\Z", re.DOTALL)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ToolCall(_Strict):
    """All a model may send: which tool, with which arguments."""

    callId: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")
    tool: str = Field(min_length=1, max_length=64)
    args: dict[str, Any] = Field(default_factory=dict)


class ToolRequest(_Strict):
    """The trusted request. Exactly one of `call` (native) or `raw` (JSON fallback) carries the model's call."""

    revisionId: str
    draftId: str | None = None
    scope: Scope | None = None
    """What the user has selected in the editor right now."""
    playheadUs: Annotated[int, Field(ge=0)] | None = None
    call: dict[str, Any] | None = None
    raw: str | None = Field(default=None, max_length=MAX_RAW)

    @model_validator(mode="after")
    def _one_source(self) -> "ToolRequest":
        if (self.call is None) == (self.raw is None):
            raise ValueError("Send exactly one of call or raw")
        return self


class ToolError(Exception):
    def __init__(self, code: str, message: str, *, retryable: bool = False, affected: list[str] | None = None) -> None:
        super().__init__(message)
        self.code, self.retryable, self.affected = code, retryable, affected or []


# --- Arguments -----------------------------------------------------------------------


class ContextArgs(_Strict):
    fields: list[Literal["media", "language", "style", "selection", "playhead", "draft", "history"]] = Field(
        default_factory=lambda: list(_CONTEXT_FIELDS), max_length=len(_CONTEXT_FIELDS),
    )


class QueryArgs(_Strict):
    scope: Scope | None = None
    query: str | None = Field(default=None, min_length=1, max_length=200)
    mode: Literal["literal", "term", "topic"] = "literal"
    limit: int = Field(default=MAX_RESULTS, ge=1, le=MAX_RESULTS)


class StyleArgs(_Strict):
    scope: Scope | None = None
    action: Literal["set", "unlock", "reset"] = "set"
    properties: dict[str, Any] = Field(default_factory=dict, max_length=len(highlights.PROPERTIES))
    names: list[Literal["color", "scale", "bold", "motion"]] = Field(default_factory=list, max_length=4)

    @model_validator(mode="after")
    def _shape(self) -> "StyleArgs":
        if self.action == "set" and (not self.properties or self.names):
            raise ValueError("set needs properties and no names")
        if self.action == "unlock" and (not self.names or self.properties):
            raise ValueError("unlock needs names and no properties")
        if self.action == "reset" and (self.names or self.properties):
            raise ValueError("reset takes no properties or names")
        return self


class Replace(_Strict):
    op: Literal["replace"]
    range: TextRange
    text: str = Field(max_length=2000)
    """The text that takes the range's place."""


class CueEditArgs(_Strict):
    operations: list[Replace] = Field(min_length=1, max_length=MAX_REPLACEMENTS)


# --- Trusted turn --------------------------------------------------------------------


@dataclass
class Turn:
    store: ProjectStore
    settings: Settings
    project_id: str
    conversation_id: str
    request: ToolRequest
    state: dict

    @property
    def project(self) -> dict:
        return self.state["project"]

    @property
    def revision(self) -> str:
        return self.state["context"]["revisionId"]

    def body(self, explicit: Scope | None) -> assistant.MessageBody:
        return assistant.MessageBody(
            text="tool", revisionId=self.revision, draftId=self.request.draftId, target=explicit,
            scope=self.request.scope, playheadUs=self.request.playheadUs,
        )

    def target(self, explicit: Scope | None) -> dict:
        """Q43: the named scope, the selection, the prior target, then the playhead Cue. Never widens."""
        resolved = assistant.resolve_target(
            self.project, self.body(explicit), self.state["prior"], self.state["draftChanged"],
        )
        if resolved["status"] != "resolved":
            raise NeedsInput(resolved["reason"], resolved["affectedIds"])
        return resolved


class NeedsInput(Exception):
    def __init__(self, reason: str, affected: list[str]) -> None:
        super().__init__(reason)
        self.reason, self.affected = reason, affected


def _consented(turn: Turn, task: str, kind: str) -> bool:
    grants = projectdb.ai_grants(turn.store.ai_database(turn.project_id))
    ai = ProjectAI(turn.store.ai_database(turn.project_id), turn.settings)
    return any(kind in grants.get(item.id, []) for item, tasks in ai.destinations().items() if task in tasks)



def _ok(result: dict, *, affected: list[str] | None = None, warnings: list[str] | None = None, **extra: Any) -> dict:
    return {"status": "ok", "result": result, "affectedIds": affected or [], "warnings": warnings or [], **extra}


# --- Tools ---------------------------------------------------------------------------


def project_context(turn: Turn, args: ContextArgs) -> dict:
    project = turn.project
    wanted = set(args.fields)
    out: dict[str, Any] = {"revisionId": turn.revision}
    if "media" in wanted:
        video = project.get("video") or {}
        out["media"] = {key: video.get(key) for key in ("durationSec", "hasAudio", "width", "height") if key in video}
    if "language" in wanted:
        out["language"] = {"source": project.get("language"), "target": project.get("targetLang")}
    if "style" in wanted:
        out["style"] = project.get("style")
    if "selection" in wanted:
        try:
            resolved = turn.target(None)
            out["selection"] = {"source": resolved["source"], "cueIds": [cue["id"] for cue in resolved["cues"]]}
        except NeedsInput as missing:
            out["selection"] = {"source": None, "cueIds": [], "reason": missing.reason}
    if "playhead" in wanted:
        out["playhead"] = {"us": turn.request.playheadUs, "timeBase": "source"}
    if "draft" in wanted:
        out["draft"] = turn.state["context"]["draft"]
    if "history" in wanted:
        out["history"] = {"canUndo": bool(project.get("canUndo")), "canRedo": bool(project.get("canRedo"))}
    return _ok(out)


def query_cues(turn: Turn, args: QueryArgs) -> dict:
    cues = turn.project.get("cues") or []
    if args.mode == "topic":
        # Topic inference would send subtitle text to a provider: consent is checked before anything else.
        if not _consented(turn, "semantics", "subtitleText"):
            raise ToolError("CONSENT_REQUIRED", "Allow subtitleText for the semantics model in this Project's AI permissions")
        raise ToolError("UNAVAILABLE", "Topic search is not available yet")
    if args.query is None:
        chosen = turn.target(args.scope)["cues"][: args.limit]
        return _ok({"total": len(chosen), "items": assistant.references(chosen)}, affected=[cue["id"] for cue in chosen])
    scoped = args.scope or turn.request.scope
    if scoped is not None:
        cues, reason, affected = assistant.from_scope(turn.project, scoped)
        if reason:
            raise NeedsInput(reason, affected)
    terms, found = assistant.search_cues(
        turn.store, turn.project_id, cues, assistant.Search(query=args.query, mode=args.mode),
    )
    shown = found[: args.limit]
    return _ok(
        {"terms": terms, "total": len(found), "truncated": len(found) > len(shown), "items": shown},
        affected=list(dict.fromkeys(item["cueId"] for item in shown)),
    )


def _style_changes(cues: list[dict], args: StyleArgs) -> list[dict]:
    changes = []
    for cue in cues:
        before = dict(cue.get("highlightStyle") or {})
        if args.action == "set":
            after = highlights.merge_properties(before, highlights.check_properties(args.properties))
        elif args.action == "unlock":
            after = {name: value for name, value in before.items() if name not in args.names}
        else:
            after = {}
        changes.append({"cueId": cue["id"], "before": before, "after": after})
    return [change for change in changes if change["before"] != change["after"]]


def _digest(turn: Turn, tool: str, changes: list[dict]) -> str:
    payload = json.dumps([turn.project_id, turn.revision, tool, changes], sort_keys=True, ensure_ascii=False)
    return "sha256:" + hashlib.sha256(payload.encode()).hexdigest()


def _needs_approval(turn: Turn, tool: str, changes: list[dict], reason: str, **extra: Any) -> dict:
    """A change that waits for the user. The digest binds it to this Project revision; nothing is written."""
    return {
        "status": "needsApproval", "affectedIds": [change["cueId"] for change in changes], "warnings": [],
        "result": {"reason": reason, "applied": False, "changes": changes, "baseRevision": turn.revision,
                   "digest": _digest(turn, tool, changes), **extra},
    }


def edit_style(turn: Turn, args: StyleArgs) -> dict:
    # A bad property raises InvalidHighlight, reported as INVALID_SCHEMA before any change is staged.
    resolved = turn.target(args.scope)
    cues = resolved["cues"]
    changes = _style_changes(cues, args)
    if not changes:
        return _ok({"applied": False, "changes": []}, warnings=["NO_CHANGE"])
    cue = {c["id"]: c for c in cues}[changes[0]["cueId"]]
    if args.action != "set":
        return _needs_approval(turn, "edit_style", changes, "unlock" if args.action == "unlock" else "reset")
    if len(cues) > 1:  # the size of the target decides, not how many Cues happen to differ
        return _needs_approval(turn, "edit_style", changes, "bulk")
    if len(args.properties) > 1:
        return _needs_approval(turn, "edit_style", changes, "compound")
    if cue.get("plainCaption"):
        return _needs_approval(turn, "edit_style", changes, "plainCaption")
    if any(value is None for value in args.properties.values()):
        return _needs_approval(turn, "edit_style", changes, "unlock")

    operation: list[str] = []

    def note(db: sqlite3.Connection) -> None:
        row = db.execute(
            "select id from operation where afterRevision = (select headRevision from project)"
        ).fetchone()
        operation.append(row[0])

    after = changes[0]["after"]
    updated = [{**c, "highlightStyle": after} if c["id"] == cue["id"] else c for c in turn.project["cues"]]
    try:
        turn.store.update(
            turn.project_id, expected=turn.revision, actor="agent", kind="agent-style", cues=updated, within=note,
        )
    except projectdb.RevisionConflict as error:
        raise ToolError("REVISION_CHANGED", str(error), retryable=True) from error
    return _ok(
        {"applied": True, "changes": changes, "operationId": operation[0], "undo": "history/undo"},
        affected=[cue["id"]], operationId=operation[0],
    )


def edit_cues(turn: Turn, args: CueEditArgs) -> dict:
    """Preview replacements. Text changes are never applied from a call."""
    by_id = {cue["id"]: cue for cue in turn.project.get("cues") or []}
    changes: list[dict] = []
    seen: list[tuple[str, int, int]] = []
    for operation in args.operations:
        found = operation.range
        cue = by_id.get(found.cueId)
        if cue is None:
            raise ToolError("NOT_FOUND", "A Cue is not in this Project", affected=[found.cueId])
        if cue["text"][found.start:found.end] != found.text:
            raise NeedsInput("staleSelection", [found.cueId])
        if any(c == found.cueId and found.start < e and s < found.end for c, s, e in seen):
            raise ToolError("OVERLAP", "Two replacements cover the same text", affected=[found.cueId])
        seen.append((found.cueId, found.start, found.end))
        original = [p for p in cue.get("protectedRanges") or [] if p.get("row", 0) == 0]
        if protection.overlaps(original, found.start, found.end):
            raise ToolError("PROTECTED_TEXT", "That text is protected; unlock it first", affected=[found.cueId])
        after = cue["text"][:found.start] + operation.text + cue["text"][found.end:]
        changes.append({
            "cueId": found.cueId, "range": {"start": found.start, "end": found.end},
            "before": cue["text"], "after": after, "translationStale": bool(cue.get("translation")),
        })
    return _needs_approval(turn, "edit_cues", changes, "text")


@dataclass(frozen=True)
class Tool:
    args: type[BaseModel]
    run: Callable[[Turn, Any], dict]
    policy: Literal["read", "style", "confirm"]


REGISTRY: dict[str, Tool] = {
    "project_context": Tool(ContextArgs, project_context, "read"),
    "query_cues": Tool(QueryArgs, query_cues, "read"),
    "edit_style": Tool(StyleArgs, edit_style, "style"),
    "edit_cues": Tool(CueEditArgs, edit_cues, "confirm"),
}


# --- Both ways in --------------------------------------------------------------------


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key")
    return dict(pairs)


def parse_fallback(raw: str) -> dict:
    """The one JSON object in the text, optionally in a code fence. Anything else is rejected."""
    text = raw.strip()
    fenced = _FENCE.match(text)
    if fenced:
        text = fenced.group(1)
    try:
        value = json.loads(text, object_pairs_hook=_no_duplicates)
    except ValueError as error:
        raise ToolError("INVALID_JSON", "The fallback text is not one JSON object") from error
    if not isinstance(value, dict):
        raise ToolError("INVALID_JSON", "The fallback text is not one JSON object")
    return value


def _fail(call_id: str | None, error: ToolError) -> dict:
    return {
        "callId": call_id, "status": "failed", "result": None, "affectedIds": error.affected, "warnings": [],
        "error": {"code": error.code, "message": str(error), "retryable": error.retryable},
    }


def _schema_message(error: ValidationError) -> str:
    first = error.errors()[0]
    where = ".".join(str(part) for part in first["loc"])
    return f"{where}: {first['msg']}" if where else first["msg"]


def run_call(turn: Turn, call: dict) -> dict:
    """Validate one call against the registry and run it. Never raises for a bad call."""
    declared = call.get("callId") if isinstance(call.get("callId"), str) else None
    try:
        parsed = ToolCall.model_validate(call)
    except ValidationError as error:
        return _fail(declared, ToolError("INVALID_SCHEMA", _schema_message(error)))
    tool = REGISTRY.get(parsed.tool)
    if tool is None:
        return _fail(parsed.callId, ToolError("UNKNOWN_TOOL", f"{parsed.tool} is not an available tool"))
    try:
        args = tool.args.model_validate(parsed.args)
    except ValidationError as error:
        return _fail(parsed.callId, ToolError("INVALID_SCHEMA", _schema_message(error)))
    except highlights.InvalidHighlight as error:
        return _fail(parsed.callId, ToolError("INVALID_SCHEMA", str(error)))
    try:
        outcome = tool.run(turn, args)
    except NeedsInput as missing:
        return {"callId": parsed.callId, "status": "needsInput", "result": {"reason": missing.reason},
                "affectedIds": missing.affected, "warnings": []}
    except highlights.InvalidHighlight as error:
        return _fail(parsed.callId, ToolError("INVALID_SCHEMA", str(error)))
    except ToolError as error:
        return _fail(parsed.callId, error)
    return {"callId": parsed.callId, **outcome}


def _fingerprint(call: dict) -> str:
    payload = json.dumps([call.get("tool"), call.get("args")], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def invoke(
    store: ProjectStore, settings: Settings, project_id: str, conversation_id: str, request: ToolRequest,
) -> dict:
    """Run the request's one call and record the result in the conversation."""
    body = assistant.MessageBody(
        text="tool", revisionId=request.revisionId, draftId=request.draftId, scope=request.scope,
        playheadUs=request.playheadUs,
    )
    state = assistant.turn_state(store, project_id, conversation_id, body)
    turn = Turn(store, settings, project_id, conversation_id, request, state)
    try:
        call = request.call if request.call is not None else parse_fallback(request.raw or "")
    except ToolError as error:
        envelope, fingerprint = _fail(None, error), None
    else:
        call_id = call.get("callId")
        fingerprint = _fingerprint(call)
        earlier = assistant.find_message(store, project_id, conversation_id, "toolResult", call_id) \
            if isinstance(call_id, str) else None
        if earlier is not None:
            same = earlier["data"].get("fingerprint") == fingerprint
            envelope = earlier["data"]["envelope"] if same else _fail(
                call_id, ToolError("KEY_CONFLICT", "That callId already ran with different arguments"))
            return {"call": envelope, "replayed": True, "message": earlier if same else None,
                    "context": state["context"]}
        envelope = run_call(turn, call)

    operation_ids = [envelope.pop("operationId")] if "operationId" in envelope else []
    next_target = None
    if envelope["status"] == "ok" and operation_ids and envelope["affectedIds"]:
        by_id = {cue["id"]: cue for cue in store.read(project_id).get("cues") or []}
        next_target = assistant.target_state([by_id[cue_id] for cue_id in envelope["affectedIds"]])
    # A call refused before it could run does not use up its callId, so the model may send it again fixed.
    refused = envelope["status"] == "failed" and (
        envelope["error"]["retryable"] or envelope["error"]["code"] in {"INVALID_JSON", "INVALID_SCHEMA", "UNKNOWN_TOOL"}
    )
    reserved = None if refused else envelope["callId"]
    summary = {
        "ok": "Done", "needsApproval": "Waiting for your confirmation", "needsInput": "Which Cues do you mean?",
        "pending": "Working", "failed": "Failed",
    }[envelope["status"]]
    message = assistant.append_result(
        store, project_id, conversation_id, revision_id=state["context"]["revisionId"], draft_id=state["draftId"],
        kind="toolResult", body=f"{summary}: {envelope['status']}",
        data={"callId": reserved, "fingerprint": fingerprint, "envelope": envelope},
        operation_ids=operation_ids, refs=[], next_target=next_target,
    )
    return {"call": envelope, "replayed": False, "message": message, "context": state["context"]}
