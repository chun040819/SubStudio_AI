"""Shorten pauses: Natural, Balanced and Fast pacing over FFmpeg silence evidence (p1-expansion #31).

A pause is a stretch of the source audio that FFmpeg finds silent, never a gap between Cues:
music or an unsubtitled voice between two Cues is not a pause. A pause strictly longer than the
threshold loses its middle and keeps the Retained Pause, half on each side. Silence at the very start
or end of the video is reviewed separately and kept until the user confirms it.
"""

from dataclasses import dataclass
from pathlib import Path

from app import media
from app.timeline import Interval, microseconds, subtract

# name -> (pause threshold, Retained Pause), both in seconds.
PACING = {"natural": (2.0, 0.8), "balanced": (1.5, 0.5), "fast": (1.0, 0.25)}
DEFAULT_PACING = "balanced"

# Silence this far above digital silence could be room noise, hiss or quiet music that the -35 dB
# detector happened to miss, so the pause needs review before it is cut.
NOISY_DB = -45.0
# FFmpeg reports an opening silence as starting at 0 and a closing one as ending at the duration.
EDGE_SLACK_US = 50_000


@dataclass(frozen=True)
class Rule:
    thresholdUs: int
    retainUs: int


def custom_rule(threshold_sec: float, retain_sec: float) -> Rule:
    threshold, retain = microseconds(threshold_sec), microseconds(retain_sec)
    if threshold <= 0 or retain < 0 or retain >= threshold:
        raise ValueError("The Retained Pause must be at least 0 and shorter than the pause threshold")
    return Rule(threshold, retain)


def rule_for(name: str) -> Rule:
    return custom_rule(*PACING[name])


def shorten(silence: Interval, rule: Rule) -> Interval | None:
    """The middle of a pause strictly longer than the threshold, leaving the Retained Pause around it."""
    start, end = silence
    if end - start <= rule.thresholdUs:
        return None
    before = rule.retainUs // 2
    return start + before, end - (rule.retainUs - before)


def shorten_edge(kind: str, silence: Interval, rule: Rule) -> Interval | None:
    """Opening silence loses its start and closing silence its end, keeping the Retained Pause next to speech."""
    start, end = silence
    if end - start <= rule.thresholdUs:
        return None
    return (start, end - rule.retainUs) if kind == "opening" else (start + rule.retainUs, end)


def edge_kind(silence: Interval, source_us: int) -> str | None:
    start, end = silence
    if start <= EDGE_SLACK_US:
        return "opening"
    if end >= source_us - EDGE_SLACK_US:
        return "closing"
    return None


def clip(interval: Interval, ranges: list[Interval] | None, cuts: list[Interval]) -> list[Interval]:
    """What of `interval` lies inside the restricted ranges and outside existing cuts."""
    inside = [interval] if ranges is None else [
        (max(interval[0], low), min(interval[1], high)) for low, high in ranges if low < interval[1] and high > interval[0]
    ]
    return [piece for part in inside for piece in subtract(part, cuts) if piece[0] < piece[1]]


@dataclass(frozen=True)
class Edge:
    rule: Rule
    confirmed: bool = False


def detect(
    ffmpeg_bin: str, source: Path, *, source_duration: float, cuts: list[Interval], rule: Rule,
    opening: Edge, closing: Edge, ranges: list[Interval] | None = None, verify: bool = True,
) -> list[dict]:
    """Cut Candidates, each the part of a qualifying silence to remove, in Source Time."""
    edges = {"opening": opening, "closing": closing}
    shortest = min(rule.thresholdUs, opening.rule.thresholdUs, closing.rule.thresholdUs) / 1_000_000
    source_us = microseconds(source_duration)
    silences = media.detect_silences(ffmpeg_bin, source, source_duration, min_sec=shortest, source=True)
    candidates = []
    for found in silences:
        whole = microseconds(found[0]), microseconds(found[1])
        for piece in subtract(whole, cuts):
            level = None
            kind = edge_kind(piece, source_us) or "pause"
            edge = edges.get(kind)
            removal = shorten_edge(kind, piece, edge.rule) if edge else shorten(piece, rule)
            for start, end in clip(removal, ranges, cuts) if removal else []:
                if verify and level is None:  # one probe per silence, however many parts of it are removed
                    level = media.silence_level_db(ffmpeg_bin, source, piece[0] / 1_000_000, piece[1] / 1_000_000)
                uncertain = level is not None and level > NOISY_DB
                needs_confirmation = edge is not None and not edge.confirmed
                candidates.append({
                    "id": f"{kind}-{start}", "kind": kind, "startUs": piece[0], "endUs": piece[1],
                    "removeStartUs": start, "removeEndUs": end, "levelDb": None if level is None else round(level, 1),
                    "uncertain": uncertain, "needsConfirmation": needs_confirmation,
                    "reasons": ["NOISY"] if uncertain else [],
                    "selected": not uncertain and not needs_confirmation,
                })
    return sorted(candidates, key=lambda item: item["removeStartUs"])
