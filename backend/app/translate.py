"""The Translate Job: ID-locked, context-aware batches that fill in Translations."""

import hashlib
import json
from collections import Counter
from typing import Literal

from pydantic import BaseModel

from app import analysis
from app.cues import to_taiwan
from app.gateway import AIGateway, GatewayError
from app.jobs import JobError, Report, Step, StepResult
from app.projects import ProjectStore

Target = Literal["zh-TW", "en", "ja", "ko"]
_NAMES = {
    "zh-TW": "Traditional Chinese as used in Taiwan",
    "en": "English",
    "ja": "Japanese",
    "ko": "Korean",
}
_BATCH = 40
_CONTEXT = analysis.CONTEXT


class TranslateParams(BaseModel):
    target: Target
    # Only these Cues; left out, every Cue with text.
    ids: list[str] | None = None
    # A batch run leaves manually edited Translations alone unless told otherwise.
    overwriteEdited: bool = False
    # Only Cues whose Translation no longer matches what it was made from.
    staleOnly: bool = False


def _system(target: Target) -> str:
    return (
        f"You translate video subtitles into {_NAMES[target]}. "
        'The user sends JSON with "items" to translate and read-only "before" and "after" '
        "context Cues. Translate each item so the sentences read naturally across Cues, "
        "keeping every item's meaning within that item. "
        'Reply with JSON only: {"items": [{"id": "<same id>", "text": "<translation>"}]}, '
        "exactly one entry per item, with the same ids, and nothing for the context Cues."
    )


def parse_reply(reply: str, wanted: set[str], allow_empty: bool) -> tuple[dict[str, str], bool]:
    """Usable text in a reply, and whether it answered exactly the wanted IDs."""
    try:
        items = json.loads(reply)["items"]
        pairs = [(item["id"], item["text"]) for item in items]
    except (ValueError, KeyError, TypeError):
        return {}, False
    if any(not isinstance(i, str) for i, _ in pairs):
        return {}, False
    counts = Counter(i for i, _ in pairs)
    found = {
        i: t for i, t in pairs
        if i in wanted and counts[i] == 1 and isinstance(t, str) and (allow_empty or t.strip())
    }
    exact = counts.keys() == wanted and found.keys() == wanted
    return found, exact


def suggest_text(
    gateway: AIGateway,
    ordered: list[dict],
    chosen: list[str],
    system: str,
    report: Report,
    label: str,
    *,
    request_fields: dict[str, str] | None = None,
    allow_empty: bool = False,
) -> tuple[dict[str, str], list[str]]:
    """Proposed text for the chosen Cue IDs, given all Cues in time order for context,
    and the IDs the LLM never answered for."""
    position = {cue["id"]: index for index, cue in enumerate(ordered)}
    picked = sorted(chosen, key=position.__getitem__)
    batches = [picked[i : i + _BATCH] for i in range(0, len(picked), _BATCH)]
    results: dict[str, str] = {}
    unanswered: list[str] = []

    def text_of(cue: dict) -> dict:
        return {"id": cue["id"], "text": cue["text"]}

    fingerprint = hashlib.sha256(json.dumps(
        [system, request_fields, [text_of(cue) for cue in ordered], picked], ensure_ascii=False,
    ).encode()).hexdigest()

    def request(ids: list[str]) -> bool:
        """Ask for these Cues, keep what comes back, and say whether it was all of them."""
        report.check()
        first, last = position[ids[0]], position[ids[-1]]
        payload = {
            **(request_fields or {}),
            "before": [text_of(c) for c in ordered[max(0, first - _CONTEXT) : first]],
            "items": [text_of(ordered[position[i]]) for i in ids],
            "after": [text_of(c) for c in ordered[last + 1 : last + 1 + _CONTEXT]],
        }
        reply = gateway.complete_json(system, json.dumps(payload, ensure_ascii=False), report.check)
        found, exact = parse_reply(reply, set(ids), allow_empty)
        results.update(found)
        return exact

    for done, batch in enumerate(batches, start=1):
        report.check()
        key = f"{fingerprint}:{done}"
        progress = done / len(batches)
        message = f"{label} ({done}/{len(batches)} batches)"
        saved = report.saved(key)
        if isinstance(saved, dict) and saved.keys() == set(batch):
            results.update(saved)
            gateway.record_cache_hit("translation")
            continue
        # The whole batch once more, then each Cue still missing on its own.
        if not request(batch) and not request(batch):
            for cue_id in [i for i in batch if i not in results]:
                if not request([cue_id]):
                    unanswered.append(cue_id)
        if all(cue_id in results for cue_id in batch):
            report.checkpoint(key, {cue_id: results[cue_id] for cue_id in batch},
                              progress=progress, message=message)
        else:
            report(progress, message)
    return results, unanswered


def _unanswered_error(unanswered: list[str]) -> str:
    return f"The LLM gave no usable translation for Cue {', '.join(unanswered)}; try again"


def environment(model: str, target: Target) -> dict[str, str]:
    """What a Translation into `target` depends on besides the Cues."""
    return {"model": model, "prompt": _system(target), "settings": target}


def steps(
    store: ProjectStore, gateway: AIGateway, project_id: str, params: TranslateParams, model: str = "",
) -> list[Step]:
    store.read(project_id)

    def wanted(cue: dict) -> bool:
        if not cue["text"].strip():
            return False
        if params.ids is not None:
            # Asked for by name: re-translated even when edited by hand.
            return cue["id"] in params.ids
        edited = cue.get("translationEdited") and cue.get("translation")
        return params.overwriteEdited or not edited

    def run(report: Report) -> StepResult:
        project = {**report.project(), **report.fields}
        ordered = sorted(project.get("cues") or [], key=lambda c: c["start"])
        chosen = [c["id"] for c in ordered if wanted(c)]
        env = environment(model, params.target)
        if params.staleOnly:
            verdict = analysis.assess(ordered, {"translation": env}, present={"translation": "translation"})
            # Unclear scope rebuilds everything; otherwise only what went stale or never had one.
            stale = set(verdict["staleIds"].get("translation", []))
            if verdict["scope"] != "full":
                holding = {c["id"] for c in ordered if c.get("translation")}
                chosen = [i for i in chosen if i in stale or i not in holding]
        # Translations kept in another language no longer match the target.
        retargeted = project.get("targetLang") not in (None, params.target)

        try:
            found, unanswered = suggest_text(
                gateway, ordered, chosen, _system(params.target), report, "Translating",
                request_fields={"target": params.target},
            )
        except GatewayError as error:
            raise JobError(str(error)) from None
        latest = [dict(cue) for cue in project.get("cues") or []]
        if unanswered and retargeted and any(cue.get("translation") for cue in latest):
            return StepResult({}, error=_unanswered_error(unanswered))
        for cue in latest:
            if cue["id"] in found and not (unanswered and cue.get("translation")):
                text = found[cue["id"]].strip()
                cue.update(
                    translation=to_taiwan(text) if params.target == "zh-TW" else text,
                    translationStale=False,
                    translationEdited=False,
                )
            elif retargeted and cue.get("translation") and cue["id"] not in unanswered:
                cue["translationStale"] = True
        for index, cue in enumerate(latest):
            if cue["id"] in found and not (unanswered and cue.get("translation")):
                latest[index] = analysis.record(cue, "translation", analysis.fingerprint(latest, cue["id"], "translation", env))
        fields = {"cues": latest, "targetLang": params.target}
        if unanswered:
            return StepResult(fields, error=_unanswered_error(unanswered))
        # With no Cues at all, Generate has already said there was no speech.
        return StepResult(fields, "Nothing to translate" if ordered and not chosen else None)

    return [Step("translate", "Translating", run)]
