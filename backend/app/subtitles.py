"""Plain subtitle files (SRT, VTT) written from a Project's Cues."""

from typing import Literal

Format = Literal["srt", "vtt"]
MEDIA_TYPES = {"srt": "application/x-subrip", "vtt": "text/vtt"}


def _timestamp(seconds: float, separator: str) -> str:
    millis = round(seconds * 1000)
    hours, millis = divmod(millis, 3_600_000)
    minutes, millis = divmod(millis, 60_000)
    secs, millis = divmod(millis, 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}{separator}{millis:03d}"


def render(cues: list[dict], kind: Format) -> str:
    """Original-text subtitle file, Cues in time order."""
    separator = "," if kind == "srt" else "."
    blocks = []
    for number, cue in enumerate(sorted(cues, key=lambda c: c["start"]), start=1):
        timing = f"{_timestamp(cue['start'], separator)} --> {_timestamp(cue['end'], separator)}"
        lines = [str(number), timing] if kind == "srt" else [timing]
        blocks.append("\n".join([*lines, cue["text"]]) + "\n")
    body = "\n".join(blocks)
    if kind == "vtt":
        return "WEBVTT\n" + (f"\n{body}" if body else "")
    return body


def filename(project: dict, kind: Format) -> str:
    parts = [project.get("name") or "subtitles", project.get("sourceLang"), kind]
    return ".".join(p for p in parts if p)
