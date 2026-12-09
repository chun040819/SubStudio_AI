"""The Translate Job: ID-locked, context-aware batches that fill in Translations."""

import json
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel

from app import cues as cue_rules
from app.config import Settings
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


def _answer(reply: str, wanted: set[str]) -> tuple[dict[str, str], bool]:
    """Usable translations in a reply, and whether it answered exactly the wanted IDs."""
    try:
        items = json.loads(reply)["items"]
        pairs = [(item["id"], item["text"]) for item in items]
    except (ValueError, KeyError, TypeError):
        return {}, False
    found = {i: t.strip() for i, t in pairs if i in wanted and isinstance(t, str) and t.strip()}
    ids = [i for i, _ in pairs]
    exact = len(ids) == len(set(ids)) == len(wanted) and set(ids) == wanted and len(found) == len(wanted)
    return found, exact


def translate(
    gateway: AIGateway,
    ordered: list[dict],
    chosen: list[str],
    target: Target,
    on_progress: Callable[[int, int], None],
) -> dict[str, str]:
    """Translation for each chosen Cue ID, given all Cues in time order for context."""
    position = {cue["id"]: index for index, cue in enumerate(ordered)}
    picked = sorted(chosen, key=position.__getitem__)
    batches = [picked[i : i + _BATCH] for i in range(0, len(picked), _BATCH)]
    results: dict[str, str] = {}

    def brief(cue: dict) -> dict:
        return {"id": cue["id"], "text": cue["text"]}

    def ask(ids: list[str]) -> str:
        first, last = position[ids[0]], position[ids[-1]]
        inside = set(ids)
        request = {
            "target": target,
            "before": [brief(c) for c in ordered[max(0, first - _CONTEXT) : first] if c["id"] not in inside],
            "items": [brief(ordered[position[i]]) for i in ids],
            "after": [brief(c) for c in ordered[last + 1 : last + 1 + _CONTEXT] if c["id"] not in inside],
        }
        return gateway.complete_json(_system(target), json.dumps(request, ensure_ascii=False))

    def attempt(ids: list[str]) -> bool:
        found, exact = _answer(ask(ids), set(ids))
        results.update(found)
        return exact

    for done, batch in enumerate(batches, start=1):
        if not attempt(batch) and not attempt([i for i in batch if i not in results] or batch):
            for cue_id in [i for i in batch if i not in results]:
                if not attempt([cue_id]) and not attempt([cue_id]):
                    raise JobError(f"The LLM did not return a usable translation for Cue {cue_id}")
        on_progress(done, len(batches))
    if target == "zh-TW":
        results = {i: cue_rules.to_taiwan(t) for i, t in results.items()}
    return results


def steps(
    settings: Settings,
    store: ProjectStore,
    gateway: AIGateway,
    project_id: str,
    params: TranslateParams,
) -> list[Step]:
    del settings  # Nothing to configure yet; kept for a shape shared with Generate.
    store.read(project_id)

    def run(report: Report) -> str | None:
        project = store.read(project_id)
        ordered = sorted(project.get("cues") or [], key=lambda c: c["start"])
        wanted = set(params.ids) if params.ids is not None else None
        chosen = [
            c["id"]
            for c in ordered
            if c["text"].strip()
            and (wanted is None or c["id"] in wanted)
            and (wanted is not None or params.overwriteEdited or not (c.get("translationEdited") and c.get("translation")))
        ]
        if not chosen:
            store.update(project_id, targetLang=params.target)
            # With no Cues at all, Generate has already said there was no speech.
            return "Nothing to translate" if ordered else None

        def progress(done: int, total: int) -> None:
            report(done / total, f"Translating ({done}/{total} batches)")

        try:
            found = translate(gateway, ordered, chosen, params.target, progress)
        except GatewayError as error:
            raise JobError(str(error)) from None
        # Read again: only Translations change, onto the Cues as they are now.
        latest = store.read(project_id).get("cues") or []
        for cue in latest:
            if cue["id"] in found:
                cue.update(translation=found[cue["id"]], translationStale=False, translationEdited=False)
        store.update(project_id, cues=latest, targetLang=params.target)
        return None

    return [Step("translate", "Translating", run)]
