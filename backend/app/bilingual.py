"""Bilingual highlights (p1-expansion #27).

Original marks come from semantics.py. This module finds where each marked term sits in the
Cue's Translation, so emphasis can follow the Display Mode. The model proposes matches (word
order differs between languages, so position cannot be mapped); every proposal is checked
against the Translation text itself, and a match the model is not sure of is dropped, so a
mark is never put on a guess. Matches are cached with the exact Translation they were made
for: editing or re-translating a Cue makes its translated marks stale, and stale marks are
never shown, while the original marks are not touched.
"""

import json
import secrets
import sqlite3
import time
from contextlib import closing

import regex
from pydantic import BaseModel, ConfigDict

from app import analysis, frames, semantics
from app.gateway import AIGateway, GatewayError
from app.jobs import JobError, Report, Step, StepResult
from app.projects import ProjectStore

BATCH = 8
VERSION = 1

_SCHEMA = (
    """create table if not exists translated_span (
        annotationId text primary key, cueId text not null, start integer not null, end integer not null,
        deps text not null, createdAt real not null
    )""",
    "create index if not exists translated_span_cue on translated_span(cueId)",
    "create table if not exists translated_check (cueId text primary key, deps text not null)",
)

SYSTEM = (
    "You find where emphasised words of a subtitle appear in its translation. The user sends JSON: "
    '"items", each with a Cue "text", its "translation" and "terms" (an "id" and the exact "text" of each '
    "emphasised word). For each term give the exact words copied from the translation that express the "
    'same meaning, with "occurrence" (0 for the first appearance in the translation, 1 for the second, '
    'and so on) and "confidence" ("high" only when you are sure, otherwise "low"). Word order may differ '
    "between the languages. If the translation has no equivalent, give null for the match. Never "
    'rewrite the translation. Reply with JSON only: {"items": [{"id": "<same id>", "matches": [{"term": '
    '"<term id>", "text": "<exact words or null>", "occurrence": 0, "confidence": "high"}]}]}, one entry per item.'
)


class InvalidLinkRequest(ValueError):
    pass


class LinkParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cueIds: list[str] = []
    """Cues to link; left out, every Cue with a Translation and marks."""
    force: bool = False


def environment(model: str) -> dict[str, str]:
    return {"model": model, "prompt": SYSTEM, "settings": f"v{VERSION}"}


def _connect(path) -> sqlite3.Connection:
    db = frames.connect(path)
    for statement in _SCHEMA:
        db.execute(statement)
    return db


def _deps(cue: dict, marks: list[dict], env: dict[str, str]) -> str:
    """What a Cue's links depend on: its text, Translation, marks and the model asked."""
    return json.dumps(
        [analysis.digest(cue["text"], cue.get("translation") or ""), analysis.digest([(m["id"], m["range"]) for m in marks]), env],
        sort_keys=True,
    )


def _find(translation: str, words: str, nth: int) -> tuple[int, int] | None:
    boundaries = {0, *(m.end() for m in regex.finditer(r"\X", translation))}
    seen, at = 0, translation.find(words)
    while at >= 0:
        if at in boundaries and at + len(words) in boundaries:
            if seen == nth:
                return at, at + len(words)
            seen += 1
        at = translation.find(words, at + 1)
    return None


def parse_reply(reply: str, translations: dict[str, str]) -> dict[str, dict[str, tuple[int, int]]]:
    """Per Cue id, term id to a verified translation range. Uncertain or unverifiable matches are left out."""
    try:
        items = json.loads(reply)["items"]
    except (ValueError, KeyError, TypeError):
        return {}
    found: dict[str, dict[str, tuple[int, int]]] = {}
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or item.get("id") not in translations or item["id"] in found:
            continue
        text, ranges = translations[item["id"]], {}
        matches = item.get("matches")
        for match in matches if isinstance(matches, list) else []:
            if not isinstance(match, dict) or match.get("confidence") != "high":
                continue
            words, nth, term = match.get("text"), match.get("occurrence", 0), match.get("term")
            if not isinstance(words, str) or not words.strip() or not isinstance(term, str) or term in ranges:
                continue
            if isinstance(nth, bool) or not isinstance(nth, int) or nth < 0:
                continue
            where = _find(text, words, nth)
            if where is None or any(where[0] < b and a < where[1] for a, b in ranges.values()):
                continue
            ranges[term] = where
        found[item["id"]] = ranges
    return found


def _eligible(project: dict, params: LinkParams) -> list[str]:
    cues = {cue["id"]: cue for cue in project.get("cues") or []}
    if missing := [cue_id for cue_id in params.cueIds if cue_id not in cues]:
        raise InvalidLinkRequest(f"Unknown Cue {', '.join(missing)}")
    return [
        cue_id for cue_id in (params.cueIds or list(cues))
        if (cues[cue_id].get("translation") or "").strip() and cues[cue_id]["text"].strip()
    ]


def check(store: ProjectStore, project_id: str, params: LinkParams) -> None:
    _eligible(store.read(project_id), params)


def steps(
    store: ProjectStore, gateway: AIGateway, project_id: str, params: LinkParams, model: str = "",
) -> list[Step]:
    check(store, project_id, params)
    env = environment(model)

    def link(report: Report) -> StepResult:
        project = report.project()
        cues = {cue["id"]: cue for cue in project.get("cues") or []}
        targets = _eligible(project, params)
        analysed = {item["cueId"]: item["annotations"] for item in semantics.read(store, project_id, model)["items"]}
        with closing(_connect(frames.database(store, project_id))) as db:
            cached = dict(db.execute("select cueId, deps from translated_check"))
            work = {}
            for cue_id in targets:
                marks = analysed.get(cue_id) or []
                deps = _deps(cues[cue_id], marks, env)
                if marks and (params.force or cached.get(cue_id) != deps):
                    work[cue_id] = (marks, deps)
            todo = list(work)
            batches = [todo[i : i + BATCH] for i in range(0, len(todo), BATCH)]
            made = 0
            for done, batch in enumerate(batches, start=1):
                report.check()
                payload = {"items": [
                    {
                        "id": cue_id, "text": cues[cue_id]["text"], "translation": cues[cue_id]["translation"],
                        "terms": [{"id": m["id"], "text": m["text"]} for m in work[cue_id][0]],
                    }
                    for cue_id in batch
                ]}
                try:
                    reply = gateway.complete_json(SYSTEM, json.dumps(payload, ensure_ascii=False), report.check)
                except GatewayError as error:
                    raise JobError(str(error)) from None
                found = parse_reply(reply, {cue_id: cues[cue_id]["translation"] for cue_id in batch})
                report.check()
                made += _store(db, found, work)
                report.checkpoint(f"link:{done}", True, progress=done / len(batches), message=f"Linking marks ({done}/{len(batches)} batches)")
        reused = len(targets) - len(todo)
        message = f"{made} Cues linked, {reused} reused" if todo else f"{reused} Cues reused"
        return StepResult({}, message)

    return [Step("linkHighlights", "Linking highlights to Translations", link)]


def _store(db: sqlite3.Connection, found: dict[str, dict[str, tuple[int, int]]], work: dict) -> int:
    db.execute("begin immediate")
    try:
        for cue_id, ranges in found.items():
            db.execute("delete from translated_span where cueId = ?", (cue_id,))
            deps = work[cue_id][1]
            for annotation_id, (start, end) in ranges.items():
                if any(m["id"] == annotation_id for m in work[cue_id][0]):
                    db.execute(
                        "insert into translated_span values (?, ?, ?, ?, ?, ?)", (annotation_id, cue_id, start, end, deps, time.time())
                    )
            db.execute("insert or replace into translated_check values (?, ?)", (cue_id, deps))
        db.execute("commit")
    except BaseException:
        if db.in_transaction:
            db.execute("rollback")
        raise
    return len(found)


def read(store: ProjectStore, project_id: str, cues: dict[str, dict]) -> dict[str, dict]:
    """Per Cue with a stored link run: its translated marks and whether they still fit the Translation.

    A run is stale once the Cue's text or Translation changed since; its marks are then withheld.
    The original marks are not affected.
    """
    with closing(_connect(frames.database(store, project_id))) as db:
        checks = dict(db.execute("select cueId, deps from translated_check"))
        rows = db.execute("select annotationId, cueId, start, end, deps from translated_span").fetchall()
    result: dict[str, dict] = {}
    for cue_id, deps in checks.items():
        cue = cues.get(cue_id)
        if cue is None:
            continue
        recorded = json.loads(deps)
        current = analysis.digest(cue["text"], cue.get("translation") or "")
        result[cue_id] = {"status": "valid" if recorded[0] == current else "stale", "marks": {}}
    for annotation_id, cue_id, start, end, deps in rows:
        if cue_id in result and result[cue_id]["status"] == "valid" and deps == checks.get(cue_id):
            result[cue_id]["marks"][annotation_id] = (start, end)
    return result
