"""Plain subtitle files (SRT, VTT) written from a Project's Cues."""

from typing import Literal, NamedTuple

Format = Literal["srt", "vtt"]
DisplayMode = Literal["original", "translation", "bilingual"]
Order = Literal["originalFirst", "translationFirst"]
MEDIA_TYPES = {"srt": "application/x-subrip", "vtt": "text/vtt"}


def _timestamp(seconds: float, separator: str) -> str:
    millis = round(seconds * 1000)
    hours, millis = divmod(millis, 3_600_000)
    minutes, millis = divmod(millis, 60_000)
    secs, millis = divmod(millis, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{separator}{millis:03d}"


class _Style(NamedTuple):
    separator: str
    numbered: bool
    header: str


_STYLES = {"srt": _Style(",", True, ""), "vtt": _Style(".", False, "WEBVTT\n")}


def _lines(cue: dict, mode: DisplayMode, order: Order) -> list[str]:
    """What a Cue shows in a Display Mode; nothing for an untranslated one in Translation."""
    translation = cue.get("translation")
    if mode == "original":
        return [cue["text"]]
    if mode == "translation":
        return [translation] if translation else []
    pair = [cue["text"], translation] if order == "originalFirst" else [translation, cue["text"]]
    return [line for line in pair if line]


def order_of(project: dict) -> Order:
    """Bilingual row order from the Subtitle Style; original first until one is chosen."""
    return (project.get("style") or {}).get("order", "originalFirst")


def render(cues: list[dict], kind: Format, mode: DisplayMode = "original", order: Order = "originalFirst") -> str:
    """A subtitle file for a Display Mode, numbered in time order whatever order Cues arrive in."""
    style = _STYLES[kind]
    blocks = []
    shown = [(cue, lines) for cue in sorted(cues, key=lambda c: c["start"]) if (lines := _lines(cue, mode, order))]
    for number, (cue, lines) in enumerate(shown, start=1):
        timing = f"{_timestamp(cue['start'], style.separator)} --> {_timestamp(cue['end'], style.separator)}"
        heading = [str(number), timing] if style.numbered else [timing]
        blocks.append("\n".join([*heading, *lines]) + "\n")
    body = "\n".join(blocks)
    if style.header:
        return style.header + (f"\n{body}" if body else "")
    return body


def filename(project: dict, kind: Format, mode: DisplayMode = "original") -> str:
    """`<project>.<lang>.<ext>`, with `bi` as the language of a bilingual file."""
    language = {"original": project.get("sourceLang"), "translation": project.get("targetLang"), "bilingual": "bi"}[mode]
    parts = [project.get("name") or "subtitles", language, kind]
    return ".".join(p for p in parts if p)
