"""Plain subtitle files (SRT, VTT) written from a Project's Cues, and the rows each Cue shows."""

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


RowKind = Literal["original", "translation"]


def rows(cue: dict, mode: DisplayMode, order: Order) -> list[tuple[RowKind, str]]:
    """What a Cue shows in a Display Mode; nothing for an untranslated one in Translation."""
    original: tuple[RowKind, str] = ("original", cue["text"])
    translation = cue.get("translation")
    translated: tuple[RowKind, str] | None = ("translation", translation) if translation else None
    if mode == "original":
        return [original]
    if mode == "translation":
        return [translated] if translated else []
    pair = [original, translated] if order == "originalFirst" else [translated, original]
    return [row for row in pair if row and row[1]]


def in_time_order(cues: list[dict], mode: DisplayMode, order: Order) -> list[tuple[dict, list[tuple[RowKind, str]]]]:
    """Cues that show anything in a Display Mode, by start time, with their rows."""
    return [(cue, shown) for cue in sorted(cues, key=lambda c: c["start"]) if (shown := rows(cue, mode, order))]


def render(cues: list[dict], kind: Format, mode: DisplayMode = "original", order: Order = "originalFirst") -> str:
    """A subtitle file for a Display Mode, numbered in time order whatever order Cues arrive in."""
    style = _STYLES[kind]
    blocks = []
    for number, (cue, shown) in enumerate(in_time_order(cues, mode, order), start=1):
        lines = [text for _, text in shown]
        timing = f"{_timestamp(cue['start'], style.separator)} --> {_timestamp(cue['end'], style.separator)}"
        heading = [str(number), timing] if style.numbered else [timing]
        blocks.append("\n".join([*heading, *lines]) + "\n")
    body = "\n".join(blocks)
    if style.header:
        return style.header + (f"\n{body}" if body else "")
    return body


def filename(project: dict, kind: str, mode: DisplayMode = "original") -> str:
    """`<project>.<lang>.<ext>`, with `bi` as the language of a bilingual file."""
    language = {"original": project.get("sourceLang"), "translation": project.get("targetLang"), "bilingual": "bi"}[mode]
    parts = [project.get("name") or "subtitles", language, kind]
    return ".".join(p for p in parts if p)
