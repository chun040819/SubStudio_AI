"""Forced alignment: word times for text the user has already verified.

An alignment is bound to the exact Cue text it was computed for. A provider
reply is accepted only when its words spell that text, in order, with finite,
ordered intervals inside the audio it was given and confident timings. Anything
else leaves the Cue with the static-only fallback, which blocks automatic fine
cuts: estimated timing is never a basis for cutting inside a Cue.
"""

import math
import tempfile
import unicodedata
from pathlib import Path

from app import analysis, media, protection
from app.config import Settings
from app.gateway import AIGateway, GatewayError
from app.projects import ProjectStore

MIN_CONFIDENCE = 0.5
TOLERANCE = 0.05
"""Seconds a word may overrun the audio or overlap its neighbour."""
MAX_WORDS = 1000
VERSION = 1


class Rejected(ValueError):
    """The provider's alignment cannot be used; the message says why."""


def environment(model: str) -> dict[str, str]:
    return {"model": model, "settings": f"v{VERSION}:{MIN_CONFIDENCE}:{TOLERANCE}"}


def _skippable(char: str) -> bool:
    """Whitespace and punctuation: aligners often leave them out of word text."""
    return unicodedata.category(char)[0] in "ZPC"


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise Rejected("The alignment holds an invalid time")
    return float(value)


def validate(text: str, words: object, duration: float, offset: float) -> list[dict]:
    """The words with absolute times and their place in `text`, or Rejected."""
    if not isinstance(words, list) or not words or len(words) > MAX_WORDS:
        raise Rejected("The alignment holds no usable words")
    result: list[dict] = []
    position, previous_end, weakest = 0, 0.0, 1.0
    for item in words:
        spelled = item.get("word", item.get("text")) if isinstance(item, dict) else None
        if not isinstance(spelled, str) or not spelled.strip():
            raise Rejected("The alignment holds an invalid word")
        spelled = spelled.strip()
        start, end = _number(item.get("start")), _number(item.get("end"))
        if not 0 <= start < end <= duration + TOLERANCE:
            raise Rejected("The alignment holds an interval outside the audio")
        if start < previous_end - TOLERANCE:
            raise Rejected("The alignment holds overlapping or unordered words")
        while position < len(text) and _skippable(text[position]):
            position += 1
        if not text.startswith(spelled, position):
            raise Rejected("The aligned words differ from the Cue text")
        confidence = item.get("confidence")
        if confidence is not None:
            confidence = _number(confidence)
            if not 0 <= confidence <= 1:
                raise Rejected("The alignment holds an invalid confidence")
            weakest = min(weakest, confidence)
        entry = {
            "text": spelled, "from": position, "to": position + len(spelled),
            "start": round(offset + start, 3), "end": round(offset + min(end, duration), 3),
        }
        if confidence is not None:
            entry["confidence"] = confidence
        result.append(entry)
        position += len(spelled)
        previous_end = end
    if not all(_skippable(char) for char in text[position:]):
        raise Rejected("The aligned words do not cover the Cue text")
    if weakest < MIN_CONFIDENCE:
        raise Rejected("The alignment timings are not reliable")
    return result


def fallback(reason: str) -> dict:
    return {"status": "fallback", "reason": reason, "fineCuts": False}


def request(
    settings: Settings, store: ProjectStore, gateway: AIGateway, project_id: str, cue: dict, language: str | None,
) -> dict:
    """Align one Cue's audio with its text; never raises for a bad outcome."""
    source, _ = store.video(project_id)
    length = cue["end"] - cue["start"]
    with tempfile.TemporaryDirectory(dir=store.folder(project_id)) as scratch:
        full, clip = Path(scratch, "audio.mp3"), Path(scratch, "cue.mp3")
        media.extract_audio(settings.ffmpeg_bin, source, full)
        media.cut_audio(settings.ffmpeg_bin, full, cue["start"], cue["end"], clip)
        try:
            reply = gateway.align(clip, cue["text"], language, duration=length)
        except GatewayError as error:
            return {"error": str(error)}
    try:
        words = validate(cue["text"], reply.get("words") if isinstance(reply, dict) else None, length, cue["start"])
    except Rejected as error:
        return fallback(str(error)) | {"textHash": protection.text_hash(cue["text"])}
    return {"status": "aligned", "fineCuts": True, "words": words, "textHash": protection.text_hash(cue["text"])}


def apply(cues: list[dict], cue_id: str, result: dict, model: str) -> list[dict]:
    """The Cues with `result` stored on one of them and its dependencies recorded."""
    env = environment(model)
    updated = []
    for cue in cues:
        if cue["id"] == cue_id:
            cue = analysis.record({**cue, "alignment": result}, "alignment", analysis.fingerprint(cues, cue_id, "alignment", env))
        updated.append(cue)
    return updated


def states(cues: list[dict], model: str) -> dict[str, dict]:
    """Per Cue with an alignment: its status, and whether fine cuts may rely on it."""
    verdict = analysis.assess(cues, {"alignment": environment(model)})
    out = {}
    for cue in cues:
        held = cue.get("alignment")
        if not isinstance(held, dict):  # never aligned: static-only until it is
            out[cue["id"]] = {"status": "fallback", "reason": "Not aligned", "fineCuts": False, "words": []}
            continue
        entry = verdict["cues"].get(cue["id"], {}).get("alignment", {"status": "unknown", "reasons": ["unrecorded"]})
        usable = held.get("status") == "aligned" and entry["status"] == "valid"
        out[cue["id"]] = {
            "status": held.get("status") if entry["status"] == "valid" else "stale",
            "reason": held.get("reason") or ", ".join(entry["reasons"]),
            "fineCuts": usable,
            "words": held.get("words", []) if usable else [],
        }
    return out
