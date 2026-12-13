"""Review changes from an immutable ASR Run against source-time Cues."""

import json
from difflib import SequenceMatcher
from itertools import chain
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app import projectdb, protection
from app.cues import mint_cue_id
from app.project_paths import project_path
from app.projects import ProjectStore


class RunNotFound(Exception):
    pass


class InvalidSelection(Exception):
    pass


class RunCue(BaseModel):
    id: str
    start: float = Field(ge=0, allow_inf_nan=False)
    end: float = Field(gt=0, allow_inf_nan=False)
    text: str

    @model_validator(mode="after")
    def valid_interval(self) -> "RunCue":
        if self.end <= self.start:
            raise ValueError("Invalid ASR Cue interval")
        return self


class Archive(BaseModel):
    version: Literal[1]
    model: str | None
    language: str | None
    segments: list[dict]
    chunks: list[dict] | None
    cues: list[RunCue]


class Apply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["selected", "batch", "full"]
    groups: list[int] = Field(default_factory=list)
    confirmed: bool = False


def _assets(store: ProjectStore, project_id: str) -> list[dict]:
    folder = store.folder(project_id)
    assets = []
    database = store.ai_database(project_id)
    for asset in projectdb.asr_assets(database):
        path = project_path(folder, asset["file"])
        if not path.is_file():
            continue
        if asset["id"] == projectdb.ORIGINAL_ASR_ASSET and "cueCount" not in asset:
            # Older archives published the raw response in the same transaction
            # as the earliest Generate revision, before shaped Cues were archived.
            try:
                archived = json.loads(path.read_text("utf-8"))
                if not isinstance(archived["chunks"], list):
                    continue
                legacy_cues = projectdb.first_operation_cues(database, "generate")
                asset.update(model=archived["model"], language=archived["language"],
                             cueCount=len(legacy_cues), rawAvailable=True, legacyCues=legacy_cues)
            except (OSError, ValueError, KeyError, TypeError):
                continue
        assets.append(asset)
    return assets


def list_runs(store: ProjectStore, project_id: str) -> dict:
    assets = _assets(store, project_id)
    return {
        "originalRawAvailable": any(asset["id"] == projectdb.ORIGINAL_ASR_ASSET for asset in assets),
        "runs": [{key: value for key, value in asset.items() if key not in {"file", "legacyCues"}}
                 for asset in assets],
    }


def _load(store: ProjectStore, project_id: str, run_id: str) -> tuple[str | None, list[dict]]:
    for asset in _assets(store, project_id):
        if asset["id"] == run_id:
            path = project_path(store.folder(project_id), asset["file"])
            try:
                if "legacyCues" in asset:
                    shaped = [RunCue.model_validate(cue) for cue in asset["legacyCues"]]
                    language = asset["language"]
                else:
                    archive = Archive.model_validate_json(path.read_bytes())
                    shaped, language = archive.cues, archive.language
                return language, [
                    {**cue.model_dump(), "id": f"{run_id}:{index}", "asrRunId": run_id}
                    for index, cue in enumerate(shaped)
                ]
            except (OSError, ValueError):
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
    protected = any(map(_protected, before))
    return {
        "kind": kind, "before": before, "after": after, "protected": protected,
        "batchable": not protected and kind not in ("uncertain", "unchanged"),
    }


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


def comparison(
    store: ProjectStore, project_id: str, run_id: str, revision_id: str, base_run_id: str | None,
) -> dict:
    project = store.read(project_id)
    if project.get("revisionId") != revision_id:
        raise projectdb.RevisionConflict("The Project changed. Reopen it before trying again")
    before = _load(store, project_id, base_run_id)[1] if base_run_id else project.get("cues") or []
    after = _load(store, project_id, run_id)[1]
    groups = _compare(before, after)
    if not base_run_id and project.get("originalAsr") == "unavailable":
        imported = {cue["id"] for cue in projectdb.first_operation_cues(store.ai_database(project_id), "import")}
        for group in groups:
            group["before"] = [
                {**cue, "importedText": cue["id"] in imported and not cue.get("asrRunId")}
                for cue in group["before"]
            ]
    return {"revisionId": revision_id, "groups": groups}


def apply(
    store: ProjectStore, project_id: str, run_id: str, expected: str, request_key: str, decision: Apply,
) -> dict:
    language, cues = _load(store, project_id, run_id)
    return projectdb.apply_asr_review(
        store.ai_database(project_id), run_id, expected, request_key, decision.model_dump(),
        lambda project: _apply_fields(project, language, cues, decision),
    )


def _apply_fields(project: dict, language: str | None, cues: list[dict], decision: Apply) -> dict:
    groups = _compare(project.get("cues") or [], cues)
    changed = {group["id"]: group for group in groups if group["kind"] != "unchanged"}
    if decision.mode == "full":
        if not decision.confirmed or decision.groups:
            raise InvalidSelection("Confirm full replacement before applying it")
        selected = set(changed)
    else:
        selected = set(decision.groups)
        if not selected or len(selected) != len(decision.groups) or not selected <= changed.keys():
            raise InvalidSelection("Select one or more valid ASR changes")
        if decision.mode == "batch" and any(not changed[key]["batchable"] for key in selected):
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
            ranges = protection.reanchor(cue.get("protectedRanges", []), cue["text"], after[0]["text"], row=0)
            updated.append({
                **after[0], "id": cue["id"],
                **({"protectedRanges": ranges} if ranges else {}), "translation": cue.get("translation"),
                "translationStale": cue.get("translationStale", False)
                or bool(cue.get("translation") and cue["text"] != after[0]["text"]),
                "translationEdited": cue.get("translationEdited", False),
            })
        else:
            for cue in after:
                while mint_cue_id(next_number) in reserved:
                    next_number += 1
                updated.append({
                    **cue, "id": mint_cue_id(next_number),
                    **({"parentCueIds": [parent["id"] for parent in before]} if before else {}),
                })
                next_number += 1
    fields = {"cues": updated, "nextCueNumber": next_number}
    if project.get("polishSuggestions") and selected:
        # Polish uses neighboring Cues as context, so invalidate the old suggestions.
        fields["polishSuggestions"] = {}
    if decision.mode == "full":
        fields["sourceLang"] = language
    return fields
