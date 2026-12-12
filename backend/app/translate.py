"""The Translate Job: ID-locked, context-aware batches that fill in Translations."""

import json
from collections import Counter
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel

from app.cues import to_taiwan
from app.gateway import AIGateway, GatewayError
from app.jobs import JobError, Report, Step
from app.projects import ProjectStore

Target = Literal["zh-TW", "en", "ja", "ko"]
_NAMES = {
    "zh-TW": "Traditional Chinese as used in Taiwan",
    "en": "English",
    "ja": "Japanese",
    "ko": "Korean",
}
_BATCH = 40
_CONTEXT = 5


class TranslateParams(BaseModel):
    target: Target
    # Only these Cues; left out, every Cue with text.
    ids: list[str] | None = None
    # A batch run leaves manually edited Translations alone unless told otherwise.
    overwriteEdited: bool = False


def _system(target: Target) -> str:
    return (
        f"You translate video subtitles into {_NAMES[target]}. "
        'The user sends JSON with "items" to translate and read-only "before" and "after" '
        "context Cues. Translate each item so the sentences read naturally across Cues, "
        "keeping every item's meaning within that item. "
        'Reply with JSON only: {"items": [{"id": "<same id>", "text": "<translation>"}]}, '
        "exactly one entry per item, with the same ids, and nothing for the context Cues."
    )


def _parse_reply(reply: str, wanted: set[str], allow_empty: bool) -> tuple[dict[str, str], bool]:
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
    on_progress: Callable[[int, int], None],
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

    def request(ids: list[str]) -> bool:
        """Ask for these Cues, keep what comes back, and say whether it was all of them."""
        first, last = position[ids[0]], position[ids[-1]]
        payload = {
            **(request_fields or {}),
            "before": [text_of(c) for c in ordered[max(0, first - _CONTEXT) : first]],
            "items": [text_of(ordered[position[i]]) for i in ids],
            "after": [text_of(c) for c in ordered[last + 1 : last + 1 + _CONTEXT]],
        }
        reply = gateway.complete_json(system, json.dumps(payload, ensure_ascii=False))
        found, exact = _parse_reply(reply, set(ids), allow_empty)
        results.update(found)
        return exact

    for done, batch in enumerate(batches, start=1):
        # The whole batch once more, then each Cue still missing on its own.
        if not request(batch) and not request(batch):
            for cue_id in [i for i in batch if i not in results]:
                if not request([cue_id]):
                    unanswered.append(cue_id)
        on_progress(done, len(batches))
    return results, unanswered


def steps(store: ProjectStore, gateway: AIGateway, project_id: str, params: TranslateParams) -> list[Step]:
    store.read(project_id)

    def wanted(cue: dict) -> bool:
        if not cue["text"].strip():
            return False
        if params.ids is not None:
            # Asked for by name: re-translated even when edited by hand.
            return cue["id"] in params.ids
        edited = cue.get("translationEdited") and cue.get("translation")
        return params.overwriteEdited or not edited

    def run(report: Report) -> str | None:
        project = store.read(project_id)
        ordered = sorted(project.get("cues") or [], key=lambda c: c["start"])
        chosen = [c["id"] for c in ordered if wanted(c)]
        # Translations kept in another language no longer match the target.
        retargeted = project.get("targetLang") not in (None, params.target)

        def progress(done: int, total: int) -> None:
            report(done / total, f"Translating ({done}/{total} batches)")

        try:
            found, unanswered = suggest_text(
                gateway, ordered, chosen, _system(params.target), progress, request_fields={"target": params.target},
            )
        except GatewayError as error:
            raise JobError(str(error)) from None
        # Read again: only Translations change, onto the Cues as they are now.
        latest = store.read(project_id).get("cues") or []
        for cue in latest:
            if cue["id"] in found:
                text = found[cue["id"]].strip()
                cue.update(
                    translation=to_taiwan(text) if params.target == "zh-TW" else text,
                    translationStale=False,
                    translationEdited=False,
                )
            elif retargeted and cue.get("translation") and cue["id"] not in unanswered:
                cue["translationStale"] = True
        store.update(project_id, expected=project.get("revisionId"), kind="translate",
                     cues=latest, targetLang=params.target)
        if unanswered:
            raise JobError(f"The LLM gave no usable translation for Cue {', '.join(unanswered)}; try again")
        if not chosen:
            # With no Cues at all, Generate has already said there was no speech.
            return "Nothing to translate" if ordered else None
        return None

    return [Step("translate", "Translating", run)]
