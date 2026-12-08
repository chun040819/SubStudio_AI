"""Cue shaping: a pure function from ASR segments to Cues."""

import re

from opencc import OpenCC

_to_taiwan = OpenCC("s2twp")
_HAN = re.compile(r"[㐀-鿿]")
_KANA = re.compile(r"[぀-ヿ]")
_LANGUAGES = {
    "chinese": "zh", "mandarin": "zh", "cantonese": "zh", "yue": "zh",
    "english": "en", "japanese": "ja", "korean": "ko",
    "french": "fr", "german": "de", "spanish": "es", "italian": "it", "portuguese": "pt",
    "russian": "ru", "vietnamese": "vi", "thai": "th", "indonesian": "id", "malay": "ms",
}
_MIN_SECONDS = 0.1
_SNAP_SECONDS = 1.5


def language_code(reported: str | None, segments: list[dict]) -> str | None:
    """Short code for the ASR's language, guessed from the script when it reports none."""
    if reported:
        name = reported.lower().split("-")[0]
        return _LANGUAGES.get(name, name)
    text = "".join(s["text"] for s in segments)
    if _HAN.search(text) and not _KANA.search(text):
        return "zh"
    return None


def snap(segments: list[dict], silences: list[tuple[float, float]], length: float) -> list[dict]:
    """Move segment edges onto nearby moments where speech starts or stops."""
    ordered = sorted(segments, key=lambda s: s["start"])
    # Speech starts where a pause ends. The file's own edges are not pauses.
    starts = _claims([s["start"] for s in ordered], [end for _, end in silences if end < length])
    ends = _claims([s["end"] for s in ordered], [start for start, _ in silences if start > 0])
    snapped = []
    for index, segment in enumerate(ordered):
        start = starts[index] if index in starts else segment["start"]
        end = ends[index] if index in ends else segment["end"]
        if end <= start:
            start, end = segment["start"], segment["end"]
        snapped.append({**segment, "start": start, "end": end})
    return snapped


def _claims(times: list[float], targets: list[float]) -> dict[int, float]:
    """Each target goes to the one time nearest to it, so neighbours never share a pause."""
    claimed: dict[int, float] = {}
    for target in targets:
        near = [(abs(t - target), index) for index, t in enumerate(times) if abs(t - target) <= _SNAP_SECONDS]
        if not near:
            continue
        distance, index = min(near)
        if index not in claimed or distance < abs(times[index] - claimed[index]):
            claimed[index] = target
    return claimed


def shape(segments: list[dict], language: str | None, first_number: int) -> list[dict]:
    """Cues in time order, never overlapping, numbered from `first_number`."""
    cues: list[dict] = []
    previous_end = 0.0
    for segment in sorted(segments, key=lambda s: s["start"]):
        text = segment["text"].strip()
        if not text:
            continue
        if language == "zh":
            text = _to_taiwan.convert(text)
        start = round(max(segment["start"], previous_end), 3)
        end = round(max(segment["end"], start + _MIN_SECONDS), 3)
        cues.append(
            {
                "id": f"c_{first_number + len(cues):04d}",
                "start": start,
                "end": end,
                "text": text,
                "translation": None,
                "translationStale": False,
                "translationEdited": False,
            }
        )
        previous_end = end
    return cues
