"""Cue and Translation synchronisation across the cuts of a Timeline.

Cues stay in Source Time, so a cut never rewrites them. This module derives what
each Cue becomes in Preview Time: unchanged, trimmed to its surviving speech,
hidden because every part was removed, or flagged for review when the surviving
text cannot be told reliably. A Translation always travels with its Cue.
"""

import math

from app.timeline import MICROSECONDS, Timeline, subtract

type Interval = tuple[int, int]


def _us(seconds: float) -> int:
    return round(seconds * MICROSECONDS)


def _word_spans(cue: dict) -> list[tuple[int, int, int, int]] | None:
    """(text start, text end, start µs, end µs) per word, or None unless the words tile the text exactly."""
    words, text = cue.get("words"), cue["text"]
    if not isinstance(words, list) or not words:
        return None
    spans, position, previous = [], 0, _us(cue["start"])
    for word in words:
        if not isinstance(word, dict) or not isinstance(word.get("text"), str) or not word["text"].strip():
            return None
        start, end = word.get("start"), word.get("end")
        if not all(isinstance(value, (int, float)) and math.isfinite(value) for value in (start, end)):
            return None
        start, end = _us(start), _us(end)
        if not previous <= start < end <= _us(cue["end"]):
            return None
        found = text.find(word["text"], position)
        if found < 0 or text[position:found].strip():
            return None
        position = found + len(word["text"])
        previous = end
        spans.append((found, position, start, end))
    return None if text[position:].strip() else spans


def _contained(interval: Interval, within: list[Interval]) -> bool:
    return any(left <= interval[0] and interval[1] <= right for left, right in within)


def _entry(cue: dict, edl: Timeline, status: str, start: int, end: int, *, text: str | None,
           reasons: list[str], ranges: list[dict], changed: bool = False) -> dict:
    hidden = status == "removed"
    has_translation = cue.get("translation") is not None
    return {
        "cueId": cue["id"], "status": status, "hidden": hidden,
        "review": status == "review", "reasons": reasons,
        "source": {"startUs": _us(cue["start"]), "endUs": _us(cue["end"])},
        "preview": None if hidden else {"startUs": edl.preview_at(start), "endUs": edl.preview_at(end)},
        "text": None if hidden else text,
        "translation": cue.get("translation"),
        "translationStale": bool(cue.get("translationStale")) or (changed and has_translation),
        "segmentationChanged": changed,
        "protectedRanges": [] if hidden else ranges,
    }


def sync_cue(cue: dict, edl: Timeline) -> dict:
    start, end = _us(cue["start"]), _us(cue["end"])
    ranges = cue.get("protectedRanges") or []
    kept = list(subtract((start, end), edl.cuts))
    if not kept:
        return _entry(cue, edl, "removed", start, end, text=None, reasons=[], ranges=[])
    if kept == [(start, end)]:
        return _entry(cue, edl, "kept", start, end, text=cue["text"], reasons=[], ranges=ranges)

    hull = (kept[0][0], kept[-1][1])
    spans = _word_spans(cue)
    if spans is None:
        return _entry(cue, edl, "review", *hull, text=cue["text"], reasons=["AMBIGUOUS_TEXT"], ranges=ranges)
    surviving, reasons = [], []
    for span in spans:
        if _contained(span[2:], kept):
            surviving.append(span)
        elif any(max(span[2], left) < min(span[3], right) for left, right in kept):
            reasons.append("PARTIAL_WORD")
    if reasons:
        return _entry(cue, edl, "review", *hull, text=cue["text"], reasons=reasons, ranges=ranges)
    if not surviving:
        return _entry(cue, edl, "removed", start, end, text=None, reasons=[], ranges=[])
    indexes = [spans.index(span) for span in surviving]
    if indexes != list(range(indexes[0], indexes[-1] + 1)):
        return _entry(cue, edl, "review", *hull, text=cue["text"], reasons=["SPLIT_REQUIRED"], ranges=ranges)

    first, last = surviving[0], surviving[-1]
    text = cue["text"][first[0]:last[1]]
    changed = text != cue["text"].strip()
    if changed:
        start, end = first[2], last[3]
    else:
        start, end = hull
    if changed and any(not p["flagged"] and not (first[0] <= p["start"] and p["end"] <= last[1]) for p in ranges):
        return _entry(cue, edl, "review", *hull, text=cue["text"], reasons=["PROTECTED_TEXT_CUT"], ranges=ranges)
    shifted = [
        p if p["flagged"] else {**p, "start": p["start"] - first[0], "end": p["end"] - first[0]} for p in ranges
    ] if changed else ranges
    return _entry(cue, edl, "trimmed", start, end, text=text, reasons=[], ranges=shifted, changed=changed)


def sync(cues: list[dict], edl: Timeline) -> list[dict]:
    return [sync_cue(cue, edl) for cue in cues]


def changed_entries(cues: list[dict], before: Timeline, after: Timeline) -> list[dict]:
    """Entries whose result differs once `after` replaces `before`."""
    return [entry for entry, old in zip(sync(cues, after), sync(cues, before)) if entry != old]
