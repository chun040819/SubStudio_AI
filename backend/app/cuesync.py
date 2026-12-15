"""Cue and Translation synchronisation across the cuts of a Timeline.

Cues stay in Source Time, so a cut never rewrites them. This module derives what
each Cue becomes in Preview Time: unchanged, trimmed to its surviving speech,
split where words were removed from its middle, hidden because every part was
removed, or flagged for review when the surviving text cannot be told reliably.
Retained words keep their Source Time anchors. A Translation always travels with
its Cue.
"""

import math
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from app import analysis
from app.timeline import MICROSECONDS, Action, TimeBase, Timeline, bounds, cut_warnings, subtract

type Interval = tuple[int, int]


@dataclass(frozen=True)
class Word:
    """One timed word and the stretch of Cue text that leaves or stays with it."""

    text_start: int
    text_end: int
    span_start: int
    span_end: int
    start: int
    end: int


def _us(seconds: float) -> int:
    return round(seconds * MICROSECONDS)


def _span_start(text: str, after: int, word: int) -> int:
    """Where the text between two words stops belonging to the earlier one."""
    for index in range(word - 1, after - 1, -1):
        if text[index].isspace():
            return index + 1
    return next((i for i in range(after, word) if unicodedata.category(text[i]) in ("Ps", "Pi")), word)


def timed_spans(cue: dict) -> list[Word] | None:
    """The Cue's words, or None unless they reliably spell its text in order.

    The text spans of the returned words partition the whole text, so keeping or
    dropping words keeps or drops each character exactly once.
    """
    words, text = analysis.timed_words(cue), cue["text"]
    if not isinstance(words, list) or not words:
        return None
    tolerance, limit = _us(analysis.WORD_TOLERANCE), _us(cue["end"])
    found_words, position, previous = [], 0, _us(cue["start"])
    for word in words:
        if not isinstance(word, dict) or not isinstance(word.get("text"), str) or not word["text"].strip():
            return None
        start, end = word.get("start"), word.get("end")
        if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
            return None
        if not (math.isfinite(start) and math.isfinite(end)):
            return None
        start, end = _us(start), _us(end)
        if start < previous - tolerance or end > limit + tolerance:
            return None
        start, end = max(start, previous), min(end, limit)
        found = text.find(word["text"], position)
        if start >= end or found < 0 or not all(map(analysis.skippable, text[position:found])):
            return None
        span = _span_start(text, position, found) if found_words else 0
        position = found + len(word["text"])
        previous = end
        found_words.append((found, position, span, start, end))
    if not all(map(analysis.skippable, text[position:])):
        return None
    ends = [span for _, _, span, _, _ in found_words[1:]] + [len(text)]
    return [
        Word(found, stop, span, span_end, start, end)
        for (found, stop, span, start, end), span_end in zip(found_words, ends)
    ]


def _contained(interval: Interval, within: list[Interval]) -> bool:
    return any(left <= interval[0] and interval[1] <= right for left, right in within)


def _times(edl: Timeline, start: int, end: int) -> dict:
    return {
        "source": {"startUs": start, "endUs": end},
        "preview": {"startUs": edl.preview_at(start), "endUs": edl.preview_at(end)},
    }


def _raw(text: str, run: list[Word]) -> str:
    """The stretch of Cue text, spacing included, that a run of words owns."""
    return text[run[0].span_start:run[-1].span_end]


def _part(edl: Timeline, text: str, words: list[Word], start: int, end: int) -> dict:
    """One continuous stretch of retained text, its words placed in both time bases."""
    raw = _raw(text, words) if words else text
    offset = (words[0].span_start if words else 0) + len(raw) - len(raw.lstrip())
    return {
        "text": raw.strip(),
        **_times(edl, start, end),
        "words": [
            {"text": text[w.text_start:w.text_end], "from": w.text_start - offset, "to": w.text_end - offset,
             **_times(edl, w.start, w.end)}
            for w in words
        ],
    }


def _entry(cue: dict, edl: Timeline, status: str, start: int, end: int, *, text: str | None,
           reasons: list[str], ranges: list[dict], parts: list[dict] | None = None, changed: bool = False) -> dict:
    hidden = status == "removed"
    return {
        "cueId": cue["id"], "status": status, "hidden": hidden,
        "review": status == "review", "reasons": reasons,
        "source": {"startUs": _us(cue["start"]), "endUs": _us(cue["end"])},
        "preview": None if hidden else _times(edl, start, end)["preview"],
        "text": None if hidden else text,
        "parts": parts or [],
        "translation": cue.get("translation"),
        "translationStale": bool(cue.get("translationStale")),
        "segmentationChanged": changed,
        "protectedRanges": [] if hidden else ranges,
    }


def _runs(words: list[Word], kept: list[Interval]) -> list[list[Word]]:
    """Retained words grouped wherever no removed word comes between them."""
    runs: list[list[Word]] = [[]]
    for word in words:
        if _contained((word.start, word.end), kept):
            runs[-1].append(word)
        elif runs[-1]:
            runs.append([])
    return [run for run in runs if run]


def _shift(ranges: list[dict], text: str, runs: list[list[Word]]) -> list[dict] | None:
    """Protected ranges placed in the surviving text, or None if a cut removed part of one."""
    raws = [_raw(text, run) for run in runs]
    joined = "".join(raws)
    offset = len(joined.lstrip()) - len(joined)
    placed = [p for p in ranges if p["flagged"]]
    for run, raw in zip(runs, raws):
        first, last = run[0].span_start, run[-1].span_end
        placed += [
            {**p, "start": p["start"] - first + offset, "end": p["end"] - first + offset}
            for p in ranges if not p["flagged"] and first <= p["start"] and p["end"] <= last
        ]
        offset += len(raw)
    length = len(joined.strip())
    if len(placed) != len(ranges) or any(not p["flagged"] and not 0 <= p["start"] <= p["end"] <= length for p in placed):
        return None
    by_id = {p["id"]: p for p in placed}
    return [by_id[p["id"]] for p in ranges]


def sync_cue(cue: dict, edl: Timeline) -> dict:
    start, end = _us(cue["start"]), _us(cue["end"])
    ranges = cue.get("protectedRanges") or []
    kept = list(subtract((start, end), edl.cuts))
    if not kept:
        return _entry(cue, edl, "removed", start, end, text=None, reasons=[], ranges=[])
    words = timed_spans(cue)
    if kept == [(start, end)]:
        part = _part(edl, cue["text"], words or [], start, end)
        return _entry(cue, edl, "kept", start, end, text=cue["text"], reasons=[], ranges=ranges, parts=[part])

    hull = (kept[0][0], kept[-1][1])

    def review(*reasons: str) -> dict:
        return _entry(cue, edl, "review", *hull, text=cue["text"], reasons=list(reasons), ranges=ranges)

    if words is None:
        return review("AMBIGUOUS_TEXT")
    partial = [
        "PARTIAL_WORD" for w in words
        if not _contained((w.start, w.end), kept)
        and any(max(w.start, left) < min(w.end, right) for left, right in kept)
    ]
    if partial:
        return review(*partial)
    runs = _runs(words, kept)
    if not runs:
        return _entry(cue, edl, "removed", start, end, text=None, reasons=[], ranges=[])

    text = "".join(_raw(cue["text"], run) for run in runs).strip()
    changed = text != cue["text"].strip()
    start, end = (runs[0][0].start, runs[-1][-1].end) if changed else hull
    shifted = _shift(ranges, cue["text"], runs) if changed else ranges
    if shifted is None:
        return review("PROTECTED_TEXT_CUT")
    if len(runs) == 1:
        status, parts = "trimmed", [_part(edl, cue["text"], runs[0], start, end)]
    else:
        status = "split"
        parts = [_part(edl, cue["text"], run, run[0].start, run[-1].end) for run in runs]
    return _entry(cue, edl, status, start, end, text=text, reasons=[], ranges=shifted, parts=parts, changed=changed)


def sync(cues: list[dict], edl: Timeline) -> list[dict]:
    return [sync_cue(cue, edl) for cue in cues]


def resegmented(cues: list[dict], before: Timeline, after: Timeline) -> set[str]:
    """Cues whose surviving text `after` newly cuts down, so their Translation no longer matches."""
    return {
        new["cueId"] for new, old in zip(sync(cues, after), sync(cues, before))
        if new["segmentationChanged"] and new["text"] != old["text"]
    }


def changed_entries(cues: list[dict], before: Timeline, after: Timeline) -> list[dict]:
    """Entries whose result differs once `after` replaces `before`, flagging the Translations it would stale."""
    stale = resegmented([cue for cue in cues if cue.get("translation") is not None], before, after)
    return [
        {**entry, "translationStale": True} if entry["cueId"] in stale else entry
        for entry, old in zip(sync(cues, after), sync(cues, before)) if entry != old
    ]


def edit_impact(project: dict, folder: Path, action: Action, ranges: list[dict], time_base: TimeBase) -> dict:
    """What an edit would do, without staging it: durations, cuts, Cues and boundary warnings."""
    before = Timeline.from_project(project)
    step = before.plan(action, ranges, time_base)
    after = before.apply(step)
    cues = changed_entries(project.get("cues") or [], before, after)
    warnings = cut_warnings(before, after, project, folder, set())
    if any(entry["review"] for entry in cues):
        warnings.append("CUE_REVIEW_REQUIRED")
    return {
        "action": action, "timeBase": time_base, "sourceRangesUs": step["sourceRangesUs"],
        "beforeDurationUs": before.preview_us, "afterDurationUs": after.preview_us,
        "cutIntervals": [bounds(cut) for cut in after.cuts], "cues": cues, "warnings": warnings,
    }
