"""Plain subtitle files (SRT, VTT) written from a Project's Cues."""

from typing import Literal, NamedTuple

Format = Literal["srt", "vtt"]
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


def render(cues: list[dict], kind: Format) -> str:
    """Original-text subtitle file, numbered in time order whatever order Cues arrive in."""
    style = _STYLES[kind]
    blocks = []
    for number, cue in enumerate(sorted(cues, key=lambda c: c["start"]), start=1):
        timing = f"{_timestamp(cue['start'], style.separator)} --> {_timestamp(cue['end'], style.separator)}"
        lines = [str(number), timing] if style.numbered else [timing]
        blocks.append("\n".join([*lines, cue["text"]]) + "\n")
    body = "\n".join(blocks)
    if style.header:
        return style.header + (f"\n{body}" if body else "")
    return body


def filename(project: dict, kind: Format) -> str:
    parts = [project.get("name") or "subtitles", project.get("sourceLang"), kind]
    return ".".join(p for p in parts if p)
