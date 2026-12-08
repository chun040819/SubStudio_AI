"""Cue shaping: a pure function from ASR segments to Cues."""

import re

from opencc import OpenCC

_to_taiwan = OpenCC("s2twp")
_HAN = re.compile(r"[㐀-鿿]")
_KANA = re.compile(r"[぀-ヿ]")
_LANGUAGES = {
    "chinese": "zh", "mandarin": "zh", "cantonese": "zh", "yue": "zh",
    "english": "en", "japanese": "ja", "korean": "ko",
}
_MIN_SECONDS = 0.1


def language_code(reported: str | None, segments: list[dict]) -> str | None:
    """Short code for the ASR's language, guessed from the script when it reports none."""
    if reported:
        name = reported.lower().split("-")[0]
        return _LANGUAGES.get(name, name)
    text = "".join(s["text"] for s in segments)
    if _HAN.search(text) and not _KANA.search(text):
        return "zh"
    return None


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
