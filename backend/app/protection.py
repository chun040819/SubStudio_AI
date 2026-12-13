"""Protected text: exact occurrences inside a Cue that corrections must not touch.

A protection is bound to one Cue and one occurrence. Ranges are Unicode scalar
offsets (Python string indexes); browsers send UTF-16 offsets, converted here.
"""

import hashlib
from difflib import SequenceMatcher

import regex

MAX_PROTECTIONS = 50


class ProtectionError(ValueError):
    pass


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _graphemes(text: str) -> list[int]:
    """Scalar offsets of every grapheme boundary, including 0 and len(text)."""
    return [0, *(m.end() for m in regex.finditer(r"\X", text))]


def from_utf16(text: str, start: int, end: int) -> tuple[int, int]:
    """Scalar range of a browser selection, widened to whole graphemes.

    JavaScript offsets count UTF-16 code units, so an emoji is two. An offset
    inside a surrogate pair, a combining sequence or a ZWJ emoji moves outward.
    """
    try:
        units = len(text.encode("utf-16-le")) // 2
    except UnicodeEncodeError:
        raise ProtectionError("The Cue text holds an invalid character") from None
    if not 0 <= start < end <= units:
        raise ProtectionError("The selection lies outside the Cue text")
    boundaries = _graphemes(text)
    unit_at, units_so_far = [], 0
    for char in text:
        unit_at.append(units_so_far)
        units_so_far += 2 if ord(char) > 0xFFFF else 1
    unit_at.append(units_so_far)
    first = max(b for b in boundaries if unit_at[b] <= start)
    last = min(b for b in boundaries if unit_at[b] >= end)
    return first, last


def make(cue_id: str, row: int, text: str, start: int, end: int, protection_id: str) -> dict:
    if not 0 <= start < end <= len(text):
        raise ProtectionError("The selection lies outside the Cue text")
    exact = text[start:end]
    if not exact.strip():
        raise ProtectionError("Select text to protect, not only spaces")
    return {
        "id": protection_id, "cueId": cue_id, "row": row,
        "start": start, "end": end, "text": exact, "hash": text_hash(exact), "flagged": False,
    }


def overlaps(existing: list[dict], start: int, end: int) -> bool:
    return any(not p["flagged"] and start < p["end"] and p["start"] < end for p in existing)


def reanchor(protections: list[dict], before: str, after: str, *, row: int) -> list[dict]:
    """Protections carried onto the edited text.

    A range in text the edit left alone follows it, so two identical words stay
    told apart. A touched range is rebound only when its exact text is unique in
    both versions; otherwise it is flagged and stops protecting anything until the
    user unlocks it.
    """
    if before == after:
        return [{**p, "row": row} for p in protections]
    matcher = SequenceMatcher(None, before, after, autojunk=False)
    blocks = [b for b in matcher.get_matching_blocks() if b.size]
    result = []
    for protection in protections:
        if protection["flagged"]:
            result.append({**protection, "row": row})
            continue
        start, end = protection["start"], protection["end"]
        moved = next((b.b + start - b.a for b in blocks if b.a <= start and end <= b.a + b.size), None)
        if moved is None and before.count(protection["text"]) == 1 and after.count(protection["text"]) == 1:
            moved = after.index(protection["text"])
        if moved is not None and after[moved:moved + end - start] == protection["text"]:
            result.append({**protection, "row": row, "start": moved, "end": moved + end - start})
        else:
            result.append({**protection, "row": row, "flagged": True})
    return result


def preserved(protections: list[dict], before: str, after: str, *, row: int) -> list[dict] | None:
    """The reanchored protections, or None when the edit would break one that holds."""
    result = reanchor(protections, before, after, row=row)
    broke = any(new["flagged"] and not old["flagged"] for old, new in zip(protections, result))
    return None if broke else result
