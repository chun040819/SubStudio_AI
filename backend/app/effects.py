"""Controlled word-level effects for emphasised spans (p1-expansion #28).

An effect is chosen by name from a fixed catalogue. The server never accepts or emits CSS or
ASS for it: the client renders each name with its own rules from the timing returned here.
Fade and Pop are entry motions that need no speech timing. Color Reveal and Karaoke follow
the speaker, so they need reliable forced alignment (alignment.py) for every word of a span.
Without it the span keeps static emphasis. Text is never altered, whatever the effect.
"""

import math

from app import alignment, analysis, semantic_styles
from app.projects import ProjectStore

EFFECTS: dict[str, dict] = {
    "none": {"speechDriven": False},
    "fade": {"speechDriven": False},
    "pop": {"speechDriven": False},
    "colorReveal": {"speechDriven": True},
    "karaoke": {"speechDriven": True},
}
DEFAULT_EFFECT = "none"
STATIC = "none"  # the applied effect when a requested one cannot run: plain static emphasis
# Query names that would carry render code; refused outright rather than ignored.
FORBIDDEN = {"css", "ass", "style", "render", "template", "keyframes", "animation"}


class InvalidEffectRequest(ValueError):
    pass


def catalogue() -> dict:
    return {"effects": EFFECTS, "defaultEffect": DEFAULT_EFFECT}


def validate(effect: str, extra: set[str]) -> None:
    if bad := sorted(extra & FORBIDDEN):
        raise InvalidEffectRequest(f"Render code is not accepted: {', '.join(bad)}")
    if effect not in EFFECTS:
        raise InvalidEffectRequest(f"Unknown effect {effect}")


def _finite(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def span_timing(cue: dict, state: dict, start: int, end: int) -> tuple[dict | None, str]:
    """The words under one span with their Source Time, or None and why they cannot be used."""
    if not state.get("fineCuts") or not state.get("words"):
        return None, state.get("reason") or "No reliable alignment"
    under = [w for w in state["words"] if isinstance(w.get("from"), int) and w["from"] < end and start < w["to"]]
    if not under:
        return None, "No aligned word under the span"
    tolerance = alignment.TOLERANCE
    previous = cue["start"] - tolerance
    for word in under:
        if not (_finite(word.get("start")) and _finite(word.get("end"))):
            return None, "Invalid word timing"
        if not previous <= word["start"] < word["end"] <= cue["end"] + tolerance:
            return None, "Invalid word timing"
        previous = word["end"] - tolerance  # words may touch, never overlap
    text = cue.get("text", "")
    covered = [w for w in under]
    position = start
    for word in covered:  # the words must spell the whole span; only skippable characters may sit between
        if any(not analysis.skippable(c) for c in text[position:max(position, word["from"])] if position < end):
            return None, "Words do not cover the span"
        position = max(position, word["to"])
    if any(not analysis.skippable(c) for c in text[position:end]):
        return None, "Words do not cover the span"
    return {
        "start": under[0]["start"], "end": under[-1]["end"],
        "words": [{"from": w["from"], "to": w["to"], "start": w["start"], "end": w["end"]} for w in under],
    }, ""


def progress(timing: dict, effect: str, at: float) -> dict:
    """Where a speech-driven effect stands at Source Time `at`. Stateless, so seeking either way agrees."""
    def share(start: float, end: float) -> float:
        return min(1.0, max(0.0, (at - start) / (end - start)))

    if effect == "karaoke":
        return {"words": [{"from": w["from"], "to": w["to"], "progress": share(w["start"], w["end"])} for w in timing["words"]]}
    return {"revealed": share(timing["start"], timing["end"])}


def plan(
    store: ProjectStore, project_id: str, llm_model: str, alignment_model: str,
    preset: str, semantic_style: str, intensity: str, effect: str, animate: bool = True, at: float | None = None,
) -> dict:
    """Emphasis spans per Cue with the effect each can really run. Reads cached data only."""
    base = semantic_styles.apply(store, project_id, llm_model, preset, semantic_style, intensity)
    cues = {cue["id"]: cue for cue in store.read(project_id).get("cues") or []}
    states = alignment.states(list(cues.values()), alignment_model)
    driven = EFFECTS[effect]["speechDriven"]
    items = []
    for item in base["items"]:
        cue, state, spans = cues[item["cueId"]], states[item["cueId"]], []
        for found in item["spans"]:
            start, end = found["range"]["start"], found["range"]["end"]
            # only known fields leave: whatever else a model attached to an annotation is dropped
            entry = {
                "range": found["range"], "text": cue["text"][start:end],
                "category": found["category"], "origin": found["origin"],
            }
            timing, why = span_timing(cue, state, start, end) if (driven or at is not None) else (None, "")
            applied, reason = effect, ""
            if not animate:
                applied, reason = STATIC, "Animation is off" if effect != STATIC else ""
            elif driven and timing is None:
                applied, reason = STATIC, f"Static emphasis: {why}"
            entry |= {"effect": applied, "requested": effect, "fallback": applied != effect and animate}
            if reason:
                entry["reason"] = reason
            if timing is not None and applied != STATIC:
                entry["timing"] = timing
                if at is not None and driven:
                    entry["progress"] = progress(timing, applied, at)
            spans.append(entry)
        items.append({"cueId": item["cueId"], "role": item["role"], "spans": spans})
    return {
        "effect": effect, "animated": animate, "emphasis": base["emphasis"], "style": base["style"], "items": items,
    }
