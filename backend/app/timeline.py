"""Source-anchored edits and the derived Preview Time mapping."""

import json
import math
from pathlib import Path
from typing import Iterator, Literal

from app import analysis
from app.media import MediaError
from app.project_paths import project_path

TimeBase = Literal["source", "preview"]
Action = Literal["trim", "keep", "remove", "restore"]
type Interval = tuple[int, int]

MICROSECONDS = 1_000_000
LOOP_MARGIN_US = 2 * MICROSECONDS


class InvalidTimeline(ValueError):
    pass


def microseconds(seconds: float) -> int:
    return round(seconds * MICROSECONDS)


def bounds(interval: Interval) -> dict[str, float]:
    start, end = interval
    return {"start": start / MICROSECONDS, "end": end / MICROSECONDS}


def merge(intervals: list[Interval]) -> list[Interval]:
    merged: list[Interval] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            previous_start, previous_end = merged[-1]
            merged[-1] = (previous_start, max(previous_end, end))
        else:
            merged.append((start, end))
    return merged


def subtract(interval: Interval, holes: list[Interval]) -> Iterator[Interval]:
    start, end = interval
    for left, right in holes:
        if right <= start:
            continue
        if left >= end:
            break
        if left > start:
            yield start, left
        start = right
    if start < end:
        yield start, end


class Timeline:
    def __init__(self, source_duration: float, cuts: list[dict]) -> None:
        self._source_duration = source_duration
        self.source_us = microseconds(source_duration)
        limit = max(source_duration, self.source_us / MICROSECONDS)
        self.cuts = merge([self._interval(cut, limit) for cut in cuts])
        self._validate_cuts()

    def _validate_cuts(self) -> None:
        if self.cuts == [(0, self.source_us)]:
            raise InvalidTimeline("Cuts must keep part of the source video")
        self.preview_us = self.source_us - sum(end - start for start, end in self.cuts)

    @classmethod
    def from_project(cls, project: dict) -> "Timeline":
        return cls(project["video"]["durationSec"], project.get("cutIntervals", []))

    @staticmethod
    def _interval(value: dict, limit: float) -> Interval:
        start, end = value["start"], value["end"]
        if not (math.isfinite(start) and math.isfinite(end) and 0 <= start <= end <= limit):
            raise InvalidTimeline("Intervals must lie within the selected timeline")
        interval = microseconds(start), microseconds(end)
        if interval[0] >= interval[1]:
            raise InvalidTimeline("Interval start must be before its end")
        return interval

    def _selection(self, ranges: list[dict], time_base: TimeBase) -> list[Interval]:
        limit = (self.source_us if time_base == "source" else self.preview_us) / MICROSECONDS
        return merge([self._interval(interval, limit) for interval in ranges])

    def _segments(self) -> Iterator[tuple[Interval, Interval]]:
        cursor = 0
        for start, end in subtract((0, self.source_us), self.cuts):
            yield (start, end), (cursor, cursor + end - start)
            cursor += end - start

    def _map(self, ranges: list[Interval], time_base: TimeBase) -> Iterator[tuple[Interval, Interval]]:
        for source, preview in self._segments():
            from_start, from_end = source if time_base == "source" else preview
            for left, right in ranges:
                start, end = max(left, from_start), min(right, from_end)
                if start < end:
                    offset, length = start - from_start, end - start
                    yield (
                        (source[0] + offset, source[0] + offset + length),
                        (preview[0] + offset, preview[0] + offset + length),
                    )

    @staticmethod
    def _describe(segments: Iterator[tuple[Interval, Interval]]) -> list[dict]:
        return [
            {"source": {"startUs": source[0], "endUs": source[1]},
             "preview": {"startUs": preview[0], "endUs": preview[1]}}
            for source, preview in segments
        ]

    def map(self, ranges: list[dict], time_base: TimeBase) -> list[dict]:
        return self._describe(self._map(self._selection(ranges, time_base), time_base))

    def document(self) -> dict:
        return {
            "sourceDurationSec": self._source_duration,
            "previewDurationSec": self.preview_us / MICROSECONDS,
            "cutIntervals": [bounds(cut) for cut in self.cuts],
            "segments": self._describe(self._segments()),
        }

    def plan(self, action: Action, ranges: list[dict], time_base: TimeBase) -> dict:
        selection = self._selection(ranges, time_base)
        if action == "trim" and len(ranges) != 1:
            raise InvalidTimeline("Trim requires one interval to retain")
        if time_base == "preview":
            if action == "restore":
                remaining = self._restore_preview(selection)
                selection = [item for cut in self.cuts for item in subtract(cut, remaining)]
            else:
                selection = [source for source, _ in self._map(selection, time_base)]
        step = {"action": action, "sourceRangesUs": selection}
        self.apply(step)
        return step

    def apply(self, step: dict) -> "Timeline":
        selection = [tuple(item) for item in step["sourceRangesUs"]]
        action = step["action"]
        if action == "restore":
            cuts = [remaining for cut in self.cuts for remaining in subtract(cut, selection)]
        elif action == "remove":
            cuts = [*self.cuts, *selection]
        else:
            # Keep and trim both retain only the intersection with the current edit.
            cuts = [*self.cuts, *subtract((0, self.source_us), selection)]
        result = Timeline(self._source_duration, [])
        result.cuts = merge(cuts)
        result._validate_cuts()
        return result

    def preview_at(self, source_us: int) -> int:
        """Preview Time of a Source Time; a time inside a cut collapses onto its join."""
        return source_us - sum(min(end, source_us) - start for start, end in self.cuts if start < source_us)

    def retained(self, window: Interval | None = None) -> list[tuple[Interval, bool, bool]]:
        """The retained source stretches in order, with whether a cut joins each to its neighbour.

        `window` is a Preview Time interval; the result is trimmed to it, and a
        stretch cut by the window itself is not a join.
        """
        stretches = []
        segments = list(self._segments())
        for index, (source, preview) in enumerate(segments):
            start, end = source
            before, after = index > 0, index < len(segments) - 1
            if window:
                left, right = max(window[0], preview[0]), min(window[1], preview[1])
                if left >= right:
                    continue
                before, after = before and left == preview[0], after and right == preview[1]
                start, end = source[0] + left - preview[0], source[0] + right - preview[0]
            stretches.append(((start, end), before, after))
        return stretches

    def joins(self, margin_us: int = LOOP_MARGIN_US) -> list[dict]:
        """Each place the edit jumps in Source Time, with the Preview Time window to loop to review it."""
        joins = []
        removed = 0
        for start, end in self.cuts:
            at = start - removed
            removed += end - start
            if start == 0 or end == self.source_us:
                continue
            joins.append({
                "index": len(joins),
                "previewUs": at,
                "fromSourceUs": start,
                "toSourceUs": end,
                "loop": {"startUs": max(0, at - margin_us), "endUs": min(self.preview_us, at + margin_us)},
            })
        return joins

    def uncovered(self, cut: dict) -> list[tuple[float, float]]:
        interval = microseconds(cut["start"]), microseconds(cut["end"])
        return [(start / MICROSECONDS, end / MICROSECONDS) for start, end in subtract(interval, self.cuts)]

    def changed_ranges(self, other: "Timeline") -> list[tuple[float, float]]:
        changed = [item for cut in self.cuts for item in subtract(cut, other.cuts)]
        changed.extend(item for cut in other.cuts for item in subtract(cut, self.cuts))
        return [(start / MICROSECONDS, end / MICROSECONDS) for start, end in changed]

    def _restore_preview(self, selection: list[Interval]) -> list[Interval]:
        cuts: list[Interval] = []
        removed = 0
        for start, end in self.cuts:
            join = start - removed
            # Preview restoration selects the collapsed join. At a shared range
            # endpoint, use Source Time to choose the cut unambiguously.
            selected = any(
                left < join < right or left == join == 0 or right == join == self.preview_us
                for left, right in selection
            )
            if not selected:
                cuts.append((start, end))
            removed += end - start
        return cuts


def cut_warnings(
    before: Timeline, after: Timeline, project: dict, folder: Path, translation_ids: set[str],
) -> list[str]:
    """Report new internal boundaries that divide timed source evidence."""
    old_edges = {edge for cut in before.cuts for edge in cut}
    edges = {edge for cut in after.cuts for edge in cut} - old_edges - {0, after.source_us}
    if not edges:
        return []

    def divides(interval: dict) -> bool:
        start, end = interval.get("start"), interval.get("end")
        return (
            isinstance(start, (int, float)) and isinstance(end, (int, float))
            and math.isfinite(start) and math.isfinite(end)
            and any(start < edge / MICROSECONDS < end for edge in edges)
        )

    cues = project.get("cues", [])
    warnings = []
    if any(divides(cue) for cue in cues):
        warnings.append("CUE_BOUNDARY")
    if any((cue.get("translation") or cue["id"] in translation_ids) and divides(cue) for cue in cues):
        warnings.append("TRANSLATION_BOUNDARY")
    if any(divides(word) for cue in cues for word in (analysis.timed_words(cue) or []) if isinstance(word, dict)):
        warnings.append("WORD_BOUNDARY")
    evidence = None
    if original := project.get("originalAsrFile"):
        try:
            evidence = json.loads(project_path(folder, original).read_text(encoding="utf-8"))
        except (OSError, ValueError, MediaError):
            pass
    segments = evidence.get("segments") if isinstance(evidence, dict) else None
    if not isinstance(segments, list):
        warnings.append("SPEECH_EVIDENCE_UNAVAILABLE")
    else:
        speech = [
            segment for segment in segments if isinstance(segment, dict)
            and isinstance(segment.get("start"), (int, float))
            and isinstance(segment.get("end"), (int, float))
        ]
        if any(divides(segment) for segment in speech):
            warnings.append("SPEECH_BOUNDARY")
        if any(
            (start in edges or end in edges)
            and any(segment["start"] < start / MICROSECONDS <= segment["end"] for segment in speech)
            and any(segment["start"] <= end / MICROSECONDS < segment["end"] for segment in speech)
            for start, end in after.cuts
        ):
            warnings.append("SPEECH_JOIN")
    return warnings
