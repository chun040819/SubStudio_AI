"""Reverse selected steps of a committed compound plan (p1-expansion #38).

Q47: undoing a task is one Undo by default. Expanded, the user may reverse single steps (only the
highlights, say) while the cuts and the Translation stay. That is a new compensating revision, never
a rewrite of history, so it has its own Undo and the reversal itself can be redone.

A committed plan remembers what every Cue and field it touched held before (`baseline`) and the
ordered list of step sets that were active (`activeHistory`). The state any set of steps leaves is
rebuilt from the steps' stored outputs, so nothing is recomputed and no model is called:

    expected(active) = stage(plan restricted to active, baseline Project)

Reversing `selected` aims at expected(active - selected). It is refused while a step that remains
depends on one being reversed, and while anything the plan touched has been edited since.
"""

import hashlib
import json
import sqlite3
from typing import Annotated, Any

from pydantic import Field

from app import agent, agent_plan, assistant, projectdb, timeline
from app.agent_plan import Context, InvalidPlan

IGNORED = {"analysis"}


class ReversalRequest(agent._Strict):
    stepIds: list[Annotated[str, Field(pattern=agent_plan._ID)]] = Field(min_length=1, max_length=agent_plan.MAX_STEPS)
    digest: str
    revisionId: str | None = None


def _norm(value: Any) -> Any:
    return value if value not in ([], None) else None


def _committed(ctx: Context, plan_id: str) -> tuple[dict, dict]:
    message = agent_plan.latest(ctx, plan_id)
    plan = message["data"]["plan"]
    if plan["status"] != "committed" or not plan.get("operationId"):
        raise agent.ApprovalConflict("Only a committed plan can be reversed")
    if "baseline" not in plan:
        raise InvalidPlan("NO_RECORD", "This plan was committed before its changes could be reversed")
    return message, plan


def _base(current: dict, baseline: dict) -> dict:
    """The Project as it stood when the plan was approved, rebuilt from what the plan recorded."""
    cues = []
    for cue in current.get("cues") or []:
        if cue["id"] not in baseline["cues"]:
            cues.append(cue)
        elif baseline["cues"][cue["id"]] is not None:
            cues.append(baseline["cues"][cue["id"]])
    fields = {key: ([] if value is None and key == "cutIntervals" else value) for key, value in baseline["fields"].items()}
    return {**current, "cues": cues, **fields}


def _expected(ctx: Context, plan: dict, active: list[str], base: dict) -> tuple[dict[str, dict], dict]:
    restricted = {**plan, "steps": [step for step in plan["steps"] if step["id"] in active]}
    cues, staged, _ = agent_plan.stage(ctx, restricted, base)
    keys = plan["baseline"]["fields"]
    fields = {key: staged.get(key, base.get(key)) for key in keys}
    marks = any(step["tool"] == "highlight_terms" for step in restricted["steps"])
    out = {}
    for cue in cues:
        ident = cue["id"]
        if ident not in plan["baseline"]["cues"]:
            continue
        # Highlight IDs are random, so a rebuilt mark never equals the stored one: use what was written.
        before = plan["baseline"]["cues"][ident] or {}
        source = {**before, **plan["applied"].get(ident, {})} if marks else before
        cue = {k: v for k, v in cue.items() if k != "highlights"}
        if "highlights" in source:
            cue["highlights"] = source["highlights"]
        out[ident] = cue
    return out, fields


def _watched(plan: dict) -> dict[str, set[str]]:
    """Per Cue the keys the full plan changed. Only these are compared and restored."""
    return {ident: set(keys) | {"analysis"} for ident, keys in plan["watched"].items()}


def _mismatches(current: dict, watched: dict[str, set[str]], cues: dict[str, dict], fields: dict) -> list[str]:
    by_id = {cue["id"]: cue for cue in current.get("cues") or []}
    wrong = []
    for ident, keys in watched.items():
        cue = by_id.get(ident)
        if cue is None:
            wrong.append(ident)
            continue
        wrong += [f"{ident}.{key}" for key in sorted(keys - IGNORED) if cue.get(key) != (cues.get(ident) or {}).get(key)]
    wrong += [key for key, value in fields.items() if _norm(current.get(key)) != _norm(value)]
    return wrong


def _dependents(plan: dict, active: list[str]) -> dict[str, list[str]]:
    """For each active step, every active step that needs it, directly or through another."""
    steps = {step["id"]: step for step in plan["steps"] if step["id"] in active}
    out: dict[str, list[str]] = {ident: [] for ident in steps}
    for ident in steps:
        grew = True
        found = {ident}
        while grew:
            grew = False
            for other, step in steps.items():
                if other not in found and found & set(step["dependsOn"]):
                    found.add(other)
                    grew = True
        out[ident] = [other for other in steps if other in found and other != ident]
    return out


def _state(ctx: Context, plan: dict, current: dict) -> dict:
    """Which steps are still in effect, found by matching the Project against every state the plan has had."""
    base = _base(current, plan["baseline"])
    watched = _watched(plan)
    wrong: list[str] = []
    for active in reversed(plan["activeHistory"]):
        cues, fields = _expected(ctx, plan, active, base)
        wrong = _mismatches(current, watched, cues, fields)
        if not wrong:
            return {"active": active, "base": base, "watched": watched, "changed": []}
    return {"active": plan["activeHistory"][-1], "base": base, "watched": watched, "changed": wrong}


def _listing(plan: dict, state: dict) -> list[dict]:
    needs = _dependents(plan, state["active"])
    return [{"id": step["id"], "tool": step["tool"], "args": step["args"], "dependsOn": step["dependsOn"],
             "state": "active" if step["id"] in state["active"] else "reversed",
             "dependents": needs.get(step["id"], [])} for step in plan["steps"]]


def preview(ctx: Context, plan_id: str, step_ids: list[str] | None = None) -> dict:
    """What reversing `step_ids` would change. Writes nothing; without IDs, only lists the steps."""
    message, plan = _committed(ctx, plan_id)
    current = ctx.store.read(ctx.project_id)
    state = _state(ctx, plan, current)
    out: dict[str, Any] = {
        "planId": plan_id, "revisionId": current["revisionId"], "steps": _listing(plan, state),
        "active": state["active"], "blockers": [], "requires": [], "changes": [], "digest": None,
        "cuts": None, "conflicts": state["changed"], "empty": True,
    }
    if state["changed"]:
        out["blockers"].append("CHANGED_SINCE")
    if not step_ids:
        return out
    chosen = list(dict.fromkeys(step_ids))
    if unknown := [ident for ident in chosen if ident not in {step["id"] for step in plan["steps"]}]:
        raise InvalidPlan("UNKNOWN_STEP", f"{unknown[0]} is not a step in this plan")
    if done := [ident for ident in chosen if ident not in state["active"]]:
        raise InvalidPlan("ALREADY_REVERSED", f"{done[0]} was already reversed")
    needs = _dependents(plan, state["active"])
    out["requires"] = sorted({other for ident in chosen for other in needs[ident]} - set(chosen))
    if out["requires"]:
        out["blockers"].append("DEPENDENCY")
    marks = [step["id"] for step in plan["steps"] if step["tool"] == "highlight_terms" and step["id"] in state["active"]]
    if set(chosen) & set(marks) and set(marks) - set(chosen):
        out["requires"] = sorted({*out["requires"], *marks} - set(chosen))  # their marks share one Cue field
        out["blockers"].append("DEPENDENCY")
    if out["blockers"]:
        return out
    remaining = [ident for ident in state["active"] if ident not in chosen]
    cues, fields = _expected(ctx, plan, remaining, state["base"])
    by_id = {cue["id"]: cue for cue in current["cues"]}
    target = {}
    for ident, keys in state["watched"].items():
        cue = {**by_id[ident]}
        for key in keys:
            if key in (cues.get(ident) or {}):
                cue[key] = cues[ident][key]
            else:
                cue.pop(key, None)
        target[ident] = cue
    fields = {key: ([] if value is None and key == "cutIntervals" else value)
              for key, value in fields.items() if _norm(current.get(key)) != _norm(value)}
    ids, changes = agent.cue_changes(current["cues"], [target.get(cue["id"], cue) for cue in current["cues"]])
    before = timeline.Timeline.from_project(current).preview_us
    after = timeline.Timeline.from_project({**current, **fields}).preview_us
    patch = {"cues": {ident: target[ident] for ident in ids}, "fields": fields}
    out.update(changes=changes, patch=patch, empty=not ids and not fields,
               cuts={"beforeDurationUs": before, "afterDurationUs": after, "changed": after != before},
               remaining=remaining)
    if out["empty"]:
        out["blockers"].append("NOTHING_TO_REVERSE")
    else:
        payload = json.dumps([ctx.project_id, current["revisionId"], plan_id, plan["version"], chosen, patch],
                             sort_keys=True, ensure_ascii=False, default=str)
        out["digest"] = "sha256:" + hashlib.sha256(payload.encode()).hexdigest()
    return out


def public(shown: dict) -> dict:
    return {key: value for key, value in shown.items() if key not in ("patch",)}


def reverse(ctx: Context, plan_id: str, request: ReversalRequest) -> dict:
    """Commit the previewed reversal as one revision with its own Undo. The digest binds it to the preview."""
    message, plan = _committed(ctx, plan_id)
    key = f"reverse-{plan_id}-{request.digest[7:23]}"
    if receipt := assistant.find_message(ctx.store, ctx.project_id, ctx.conversation_id, "reversalApplied", key):
        return {"receipt": receipt, "reversal": public(preview(ctx, plan_id))}
    if request.revisionId not in (None, ctx.store.read(ctx.project_id)["revisionId"]):
        raise projectdb.RevisionConflict("The Project changed. Review the reversal again")
    shown = preview(ctx, plan_id, request.stepIds)
    if shown["blockers"]:
        raise InvalidPlan(shown["blockers"][0], "These steps cannot be reversed as they are")
    if shown["digest"] != request.digest:
        raise agent.ApprovalConflict("Approve the exact reversal preview shown in this conversation")
    patch = shown["patch"]
    project = ctx.store.read(ctx.project_id)
    by_id = {cue["id"]: cue for cue in project["cues"]}
    cues = [patch["cues"].get(cue["id"], cue) for cue in project["cues"]]
    assert by_id.keys() == {cue["id"] for cue in cues}
    chosen = list(dict.fromkeys(request.stepIds))
    receipt: list[dict] = []

    def record(db: sqlite3.Connection) -> None:
        revision, operation = db.execute(
            "select afterRevision, id from operation where afterRevision = (select headRevision from project)"
        ).fetchone()
        history = [*plan["activeHistory"], shown["remaining"]]
        updated = {**plan, "activeHistory": history, "version": plan["version"] + 1,
                   "reversals": [*plan.get("reversals", []), {"operationId": operation, "stepIds": chosen}]}
        assistant.append_result_row(
            db, ctx.conversation_id, revision_id=revision, draft_id=message["draftId"], kind="plan",
            body="Plan reversed", data={**message["data"], "plan": updated},
            operation_ids=[operation], refs=[], next_target=None,
        )
        receipt.append(assistant.append_result_row(
            db, ctx.conversation_id, revision_id=revision, draft_id=message["draftId"], kind="reversalApplied",
            body="Reversed " + ", ".join(chosen),
            data={"callId": key, "planId": plan_id, "stepIds": chosen, "operationId": operation},
            operation_ids=[operation], refs=[], next_target=None,
        ))

    ctx.store.update(ctx.project_id, expected=shown["revisionId"], actor="agent", kind="agent-reversal",
                     within=record, cues=cues, **patch["fields"])
    return {"receipt": receipt[0], "reversal": public(preview(ctx, plan_id))}
