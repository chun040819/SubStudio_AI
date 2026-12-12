"""Review changes from an immutable ASR Run against source-time Cues."""

import json
from difflib import SequenceMatcher
from itertools import chain
from typing import Literal

from pydantic import BaseModel, Field

from app import projectdb
from app.cues import mint_cue_id
from app.project_paths import project_path
from app.projects import ProjectStore


class RunNotFound(Exception):
    pass


class InvalidSelection(Exception):
    pass


class Apply(BaseModel):
    mode: Literal["selected", "batch", "full"]
    groups: list[int] = Field(default_factory=list)
    confirmed: bool = False


def _assets(store: ProjectStore, project_id: str) -> list[dict]:
    folder = store.folder(project_id)
    return [
        asset for asset in projectdb.asr_assets(store.ai_database(project_id))
        if project_path(folder, asset["file"]).is_file()
    ]


def list_runs(store: ProjectStore, project_id: str) -> dict:
    assets = _assets(store, project_id)
    original = next((item for item in assets if item["id"] == projectdb.ORIGINAL_ASR_ASSET), None)
    return {
        "originalRawAvailable": original is not None and original.get("rawAvailable", True),
        "runs": [{key: value for key, value in asset.items() if key != "file"}
                 for asset in assets if "cueCount" in asset],
    }


def _load(store: ProjectStore, project_id: str, run_id: str) -> dict:
    for asset in _assets(store, project_id):
        if asset["id"] == run_id and "cueCount" in asset:
            path = project_path(store.folder(project_id), asset["file"])
            try:
                result = json.loads(path.read_text("utf-8"))
                result["cues"] = [
                    {**cue, "id": f"{run_id}:{index}", "asrRunId": run_id}
                    for index, cue in enumerate(result["cues"])
                ]
                return result
            except (OSError, ValueError, KeyError, TypeError):
                raise projectdb.ProjectUnreadable("The ASR Run archive cannot be read") from None
    raise RunNotFound("Unknown ASR Run")


def _text(items: list[dict]) -> str:
    return "".join(char for cue in items for char in cue["text"].casefold() if char.isalnum())


def _protected(cue: dict) -> bool:
    return not cue.get("asrRunId") or cue.get("asrProtected", False) or cue.get("translationEdited", False)


def _group(before: list[dict], after: list[dict]) -> dict:
    before_parts = [(cue["start"], cue["end"], cue["text"]) for cue in before]
    after_parts = [(cue["start"], cue["end"], cue["text"]) for cue in after]
    kind = "uncertain"
    if before and after:
        start_a, end_a = before[0]["start"], max(cue["end"] for cue in before)
        start_b, end_b = after[0]["start"], max(cue["end"] for cue in after)
        overlap = (min(end_a, end_b) - max(start_a, start_b)) / (max(end_a, end_b) - min(start_a, start_b))
        similarity = SequenceMatcher(None, _text(before), _text(after)).ratio()
        if before_parts == after_parts:
            kind = "unchanged"
        elif overlap >= 0.5 and similarity >= 0.6:
            if len(before) == len(after) == 1:
                kind = "matched"
            elif len(before) == 1:
                kind = "split"
            elif len(after) == 1:
                kind = "merged"
    return {"kind": kind, "before": before, "after": after, "protected": any(map(_protected, before))}


def _compare(before: list[dict], after: list[dict]) -> list[dict]:
    # One group owns every overlapping interval, so accepting only that group
    # cannot make its new Cues overlap with Cues kept from another group.
    items = sorted(chain(((0, cue) for cue in before), ((1, cue) for cue in after)),
                   key=lambda item: item[1]["start"])
    groups = []
    sides: tuple[list[dict], list[dict]] = ([], [])
    end = -1.0
    for side, cue in items:
        if cue["start"] >= end and (sides[0] or sides[1]):
            groups.append(_group(*sides))
            sides = ([], [])
        if not sides[0] and not sides[1]:
            end = cue["end"]
        else:
            end = max(end, cue["end"])
        sides[side].append(cue)
    if sides[0] or sides[1]:
        groups.append(_group(*sides))
    return [{"id": index, **group} for index, group in enumerate(groups)]


def comparison(store: ProjectStore, project_id: str, run_id: str, base_run_id: str | None) -> dict:
    project = store.read(project_id)
    before = (_load(store, project_id, base_run_id)["cues"] if base_run_id else project.get("cues") or [])
    after = _load(store, project_id, run_id)["cues"]
    return {"revisionId": project["revisionId"], "groups": _compare(before, after)}


def apply(store: ProjectStore, project: dict, run_id: str, decision: Apply) -> dict:
    project_id = project["id"]
    run = _load(store, project_id, run_id)
    groups = _compare(project.get("cues") or [], run["cues"])
    changed = {group["id"]: group for group in groups if group["kind"] != "unchanged"}
    if decision.mode == "full":
        if not decision.confirmed or decision.groups:
            raise InvalidSelection("Confirm full replacement before applying it")
        selected = set(changed)
    else:
        selected = set(decision.groups)
        if not selected or len(selected) != len(decision.groups) or not selected <= changed.keys():
            raise InvalidSelection("Select one or more valid ASR changes")
        if decision.mode == "batch" and any(
            changed[key]["protected"] or changed[key]["kind"] == "uncertain" for key in selected
        ):
            raise InvalidSelection("Review protected or uncertain changes individually")
        if any(changed[key]["protected"] for key in selected) and not decision.confirmed:
            raise InvalidSelection("Confirm that the selected changes replace protected Cues")
    next_number = project.get("nextCueNumber", 1)
    reserved = {cue["id"] for group in groups for cue in group["before"]}
    updated = []
    for group in groups:
        before, after = group["before"], group["after"]
        if group["id"] not in selected:
            updated.extend(before)
            continue
        if len(before) == len(after) == 1:
            cue = before[0]
            updated.append({
                **after[0], "id": cue["id"], "translation": cue.get("translation"),
                "translationStale": bool(cue.get("translation")) or cue.get("translationStale", False),
                "translationEdited": cue.get("translationEdited", False),
            })
        else:
            for cue in after:
                while mint_cue_id(next_number) in reserved:
                    next_number += 1
                updated.append({**cue, "id": mint_cue_id(next_number)})
                next_number += 1
    fields = {"cues": updated, "nextCueNumber": next_number}
    if project.get("polishSuggestions") and selected:
        # Polish uses neighboring Cues as context, so invalidate the old suggestions.
        fields["polishSuggestions"] = {}
    if decision.mode == "full":
        fields["sourceLang"] = run["language"]
    store.update(project_id, expected=project["revisionId"], actor="user", kind="asr-apply", **fields)
    return store.read(project_id)
