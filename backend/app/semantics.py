"""Ranked semantic annotations (p1-expansion #23).

A semantics run asks the LLM which words of a Cue carry the meaning, giving it the
Cue and its neighbouring Cues for context. The reply is only a proposal: this module
checks every span against the Cue text itself (an exact occurrence, whole graphemes)
and stores what survives. Nothing here ever edits a Cue, and a Cue that fails or has
no marks still shows as an ordinary caption.

Role and priority are separate: the role says what a Cue does (one of six); each
span's priority says how much it deserves emphasis, so a number can outrank a term.

Results are cached per Cue with the dependencies they were computed from (ADR 0008).
Restyling touches none of them, so it never reaches the model.
"""

import json
import secrets
import sqlite3
import time
from contextlib import closing
from typing import Annotated

import regex
from pydantic import BaseModel, ConfigDict, Field

from app import analysis, frames
from app.gateway import AIGateway, GatewayError
from app.jobs import JobError, Report, Step, StepResult
from app.projects import ProjectStore

ROLES = ("Normal", "Important", "Highlight", "Transition", "Conclusion", "Call to Action")
CATEGORIES = ("concept", "term", "number", "entity", "comparison", "contrast", "conclusion", "transition", "callToAction")
BATCH = 8
MAX_PER_CUE = 8
MAX_REASON = 500
VERSION = 1
CONTEXT_SIZE = analysis.CONTEXT

_SCHEMA = (
    """create table if not exists semantic (
        cueId text primary key, role text not null, priority integer not null, deps text not null,
        createdAt real not null
    )""",
    """create table if not exists annotation (
        id text primary key, cueId text not null, start integer not null, end integer not null,
        category text not null, priority integer not null, reason text not null, origin text not null
    )""",
    "create index if not exists annotation_cue on annotation(cueId)",
)

SYSTEM = (
    "You mark which words of video subtitles carry the meaning, so they can be emphasised. The user sends "
    'JSON: "items", each a Cue with read-only "before" and "after" neighbours for context. Use the context '
    "to decide what matters; never mark text that is only in the context. For each item give a Cue "
    '"role" (Normal, Important, Highlight, Transition, Conclusion or Call to Action) and a Cue '
    '"priority" from 0 to 100, kept separate from the role. Then list "spans": exact words copied from the '
    'Cue text, each with a "category" (concept, term, number, entity, comparison, contrast, conclusion, transition or '
    'callToAction), a "priority" from 1 to 100 that ranks it against the other spans (a decisive figure '
    'outranks a general term), a one-sentence "reason", and "occurrence" (0 for the first appearance of '
    "the words in the Cue, 1 for the second, and so on). A plain Cue may have no spans. Never rewrite, "
    "translate or correct the text. Reply with JSON only: "
    '{"items": [{"id": "<same id>", "role": "Normal", "priority": 0, "spans": [{"text": "<exact words>", '
    '"category": "term", "priority": 50, "reason": "<why>", "occurrence": 0}]}]}, one entry per item.'
)


class InvalidSemanticsRequest(ValueError):
    pass


class SemanticsParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cueIds: list[str] = []
    """Cues to analyse; left out, every Cue with text."""
    force: bool = False
    """Analyse again even where a cached result is still valid."""


def environment(model: str) -> dict[str, str]:
    """What a semantic result depends on besides the Cues."""
    return {"model": model, "prompt": SYSTEM, "settings": f"v{VERSION}:{CONTEXT_SIZE}"}


# --- storage ---------------------------------------------------------------------------------


def _connect(path) -> sqlite3.Connection:
    db = frames.connect(path)
    for statement in _SCHEMA:
        db.execute(statement)
    return db


# --- the model's reply -----------------------------------------------------------------------


def _boundaries(text: str) -> set[int]:
    return {0, *(m.end() for m in regex.finditer(r"\X", text))}


def _int(value: object, low: int, high: int) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        return None
    return value


def _occurrence(text: str, words: str, nth: int, boundaries: set[int]) -> tuple[int, int] | None:
    """Range of the `nth` exact occurrence of `words` that begins and ends on a grapheme boundary."""
    seen, at = 0, text.find(words)
    while at >= 0:
        if at in boundaries and at + len(words) in boundaries:
            if seen == nth:
                return at, at + len(words)
            seen += 1
        at = text.find(words, at + 1)
    return None


def validate(text: str, spans: object) -> list[dict]:
    """The well-formed, non-overlapping spans of one Cue, ranked by priority. Anything else is dropped."""
    if not isinstance(spans, list):
        return []
    boundaries = _boundaries(text)
    found = []
    for entry in spans:
        if not isinstance(entry, dict):
            continue
        words, category = entry.get("text"), entry.get("category")
        priority = _int(entry.get("priority"), 1, 100)
        nth = _int(entry.get("occurrence", 0), 0, 1000)
        if not isinstance(words, str) or not words or category not in CATEGORIES or priority is None or nth is None:
            continue
        where = _occurrence(text, words, nth, boundaries)
        if where is None or not text[where[0] : where[1]].strip():
            continue
        reason = entry.get("reason")
        found.append({
            "start": where[0], "end": where[1], "category": category, "priority": priority,
            "reason": reason.strip()[:MAX_REASON] if isinstance(reason, str) else "",
        })
    found.sort(key=lambda s: (-s["priority"], s["start"]))
    kept: list[dict] = []
    for span in found:
        if len(kept) < MAX_PER_CUE and not any(span["start"] < k["end"] and k["start"] < span["end"] for k in kept):
            kept.append(span)
    return kept


def parse_reply(reply: str, texts: dict[str, str]) -> dict[str, dict]:
    """Per answered Cue id, its role, priority and validated spans."""
    try:
        items = json.loads(reply)["items"]
    except (ValueError, KeyError, TypeError):
        return {}
    found: dict[str, dict] = {}
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or item.get("id") not in texts or item["id"] in found:
            continue
        role, priority = item.get("role"), _int(item.get("priority"), 0, 100)
        if role not in ROLES or priority is None:
            continue  # malformed: leave the Cue unanswered rather than cache it as plain
        found[item["id"]] = {
            "role": role, "priority": priority, "spans": validate(texts[item["id"]], item.get("spans")),
        }
    return found


# --- running ---------------------------------------------------------------------------------


def _targets(project: dict, params: SemanticsParams) -> list[str]:
    cues = {cue["id"]: cue for cue in project.get("cues") or []}
    if missing := [cue_id for cue_id in params.cueIds if cue_id not in cues]:
        raise InvalidSemanticsRequest(f"Unknown Cue {', '.join(missing)}")
    wanted = params.cueIds or list(cues)
    return [cue_id for cue_id in wanted if cues[cue_id]["text"].strip()]


def check(store: ProjectStore, project_id: str, params: SemanticsParams) -> None:
    _targets(store.read(project_id), params)


def _item(ordered: list[dict], position: dict[str, int], cue_id: str) -> dict:
    index = position[cue_id]
    cue = ordered[index]
    return {
        "id": cue_id, "text": cue["text"],
        "before": [{"id": c["id"], "text": c["text"]} for c in ordered[max(0, index - CONTEXT_SIZE) : index]],
        "after": [{"id": c["id"], "text": c["text"]} for c in ordered[index + 1 : index + 1 + CONTEXT_SIZE]],
    }


def steps(
    store: ProjectStore, gateway: AIGateway, project_id: str, params: SemanticsParams, model: str = "",
) -> list[Step]:
    """One step; Cues whose cached result is still valid cost no model call."""
    check(store, project_id, params)
    env = environment(model)

    def analyse(report: Report) -> StepResult:
        project = report.project()
        ordered = sorted(project.get("cues") or [], key=lambda cue: cue["start"])
        position = {cue["id"]: index for index, cue in enumerate(ordered)}
        targets = sorted(_targets(project, params), key=position.__getitem__)
        wanted = {cue_id: analysis.fingerprint(ordered, cue_id, "semantic", env) for cue_id in targets}
        with closing(_connect(frames.database(store, project_id))) as db:
            cached = {row[0]: row[1] for row in db.execute("select cueId, deps from semantic")}
            todo = [
                cue_id for cue_id in targets
                if params.force or cached.get(cue_id) != json.dumps(wanted[cue_id], sort_keys=True)
            ]
            batches = [todo[i : i + BATCH] for i in range(0, len(todo), BATCH)]
            made = 0
            for done, batch in enumerate(batches, start=1):
                report.check()
                key = "batch:" + analysis.digest(batch)[:16]  # stable when the cache shrinks the work on resume
                if report.saved(key) is True:
                    continue
                payload = {"items": [_item(ordered, position, cue_id) for cue_id in batch]}
                try:
                    reply = gateway.complete_json(SYSTEM, json.dumps(payload, ensure_ascii=False), report.check)
                except GatewayError as error:
                    # Earlier batches stay stored; every other Cue keeps its plain caption.
                    raise JobError(str(error)) from None
                results = parse_reply(reply, {cue_id: ordered[position[cue_id]]["text"] for cue_id in batch})
                report.check()  # nothing is published once the Job is cancelled or paused
                made += _store(db, results, wanted)
                report.checkpoint(key, True, progress=done / len(batches), message=f"Analysing Cues ({done}/{len(batches)} batches)")
        reused = len(targets) - len(todo)
        skipped = len(todo) - made
        message = f"{made} Cues analysed, {reused} reused" if todo else f"{reused} Cues reused"
        return StepResult({}, f"{message}, {skipped} left plain (unusable reply)" if skipped else message)

    return [Step("semantics", "Analysing meaning", analyse)]


def _store(db: sqlite3.Connection, results: dict[str, dict], wanted: dict[str, dict[str, str]]) -> int:
    db.execute("begin immediate")
    try:
        for cue_id, result in results.items():
            db.execute("delete from annotation where cueId = ?", (cue_id,))
            db.execute(
                "insert or replace into semantic values (?, ?, ?, ?, ?)",
                (cue_id, result["role"], result["priority"], json.dumps(wanted[cue_id], sort_keys=True), time.time()),
            )
            for span in result["spans"]:
                db.execute(
                    "insert into annotation values (?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        f"a_{secrets.token_hex(6)}", cue_id, span["start"], span["end"], span["category"],
                        span["priority"], span["reason"], "model",
                    ),
                )
        db.execute("commit")
    except BaseException:
        if db.in_transaction:
            db.execute("rollback")
        raise
    return len(results)


# --- reading ---------------------------------------------------------------------------------


def read(store: ProjectStore, project_id: str, model: str = "", *, project: dict | None = None) -> dict:
    """Per analysed Cue: role, priority and ranked spans, and whether they still match the Cue."""
    project = project if project is not None else store.read(project_id)
    cues = project.get("cues") or []
    by_id = {cue["id"]: cue for cue in cues}
    env = environment(model)
    with closing(_connect(frames.database(store, project_id))) as db:
        rows = db.execute("select cueId, role, priority, deps from semantic").fetchall()
        spans = db.execute(
            "select id, cueId, start, end, category, priority, reason, origin from annotation order by priority desc, start"
        ).fetchall()
    grouped: dict[str, list[dict]] = {}
    for aid, cue_id, start, end, category, priority, reason, origin in spans:
        cue = by_id.get(cue_id)
        if cue is None:
            continue
        grouped.setdefault(cue_id, []).append({
            "id": aid, "range": {"start": start, "end": end}, "text": cue["text"][start:end], "category": category,
            "priority": priority, "reason": reason, "origin": origin,
        })
    items = []
    for cue_id, role, priority, deps in rows:
        cue = by_id.get(cue_id)
        if cue is None:
            continue
        now = analysis.fingerprint(cues, cue_id, "semantic", env)
        recorded = json.loads(deps)
        stale = [name for name in analysis.DEPENDENCIES["semantic"] if recorded.get(name) != now[name]]
        ranked = [{**span, "rank": rank} for rank, span in enumerate(grouped.get(cue_id, []), start=1)]
        items.append({
            "cueId": cue_id, "role": role, "priority": priority, "annotations": [] if stale else ranked,
            "validity": {"status": "stale" if stale else "valid", "reasons": stale},
        })
    items.sort(key=lambda item: by_id[item["cueId"]]["start"])
    return {"items": items}


def marked_ranges(store: ProjectStore, project_id: str, cues: list[dict]) -> dict[str, list[tuple[int, int]]]:
    """Annotated spans of each Cue whose text is unchanged since analysis, whatever model made them."""
    with closing(_connect(frames.database(store, project_id))) as db:
        current = {
            cue_id for cue_id, deps in db.execute("select cueId, deps from semantic")
            if any(c["id"] == cue_id for c in cues)
            and json.loads(deps).get("text") == analysis.fingerprint(cues, cue_id, "semantic")["text"]
        }
        found: dict[str, list[tuple[int, int]]] = {}
        for cue_id, start, end in db.execute("select cueId, start, end from annotation"):
            if cue_id in current:
                found.setdefault(cue_id, []).append((start, end))
    return found
