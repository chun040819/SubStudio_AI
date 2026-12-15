"""Manual highlight choices and per-property locks (p1-expansion #26).

Automatic emphasis (semantic_styles.py) is recomputed whenever the Semantic Style, intensity
or annotations change. A manual choice must survive that, so it lives on the Cue itself, where
revisions, Undo and text-edit reanchoring already apply (ADR 0016):

- `highlights`: manual marks on one occurrence of text. `span` adds or keeps emphasis there and
  may lock individual properties; `plain` removes automatic emphasis from that range.
- `highlightStyle`: properties locked for every highlight of the Cue.
- `plainCaption`: the Cue shows no highlight at all.

Each property resolves on its own: manual range, then manual Cue, then Semantic Style, then base
style. A property nobody locked keeps following the style, so reanalysing updates it.
"""

import secrets
from typing import Any

import regex

from app import protection, style

MAX_HIGHLIGHTS = 50
PROPERTIES = ("color", "scale", "bold", "motion")
MOTIONS = ("none", "pop", "fade")
MANUAL = "manual"


class InvalidHighlight(ValueError):
    pass


class HighlightNotFound(Exception):
    pass


class ReviewRequired(Exception):
    pass


def check_properties(properties: dict[str, Any]) -> dict[str, Any]:
    """The supported properties with valid values. `None` is kept: it unlocks that property."""
    clean: dict[str, Any] = {}
    for name, value in properties.items():
        if name not in PROPERTIES:
            raise InvalidHighlight(f"{name} cannot be locked. Supported: {', '.join(PROPERTIES)}")
        if value is None:
            clean[name] = None
        elif name == "color" and isinstance(value, str) and regex.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            clean[name] = value.upper()
        elif name == "scale" and isinstance(value, (int, float)) and not isinstance(value, bool) and 0.5 <= value <= 2:
            clean[name] = float(value)
        elif name == "bold" and isinstance(value, bool):
            clean[name] = value
        elif name == "motion" and value in MOTIONS:
            clean[name] = value
        else:
            raise InvalidHighlight(f"{value!r} is not a valid {name}")
    return clean


def merge_properties(current: dict[str, Any], change: dict[str, Any]) -> dict[str, Any]:
    merged = {**current, **change}
    return {name: value for name, value in merged.items() if value is not None}


def check_importance(importance: object) -> int | None:
    if importance is None:
        return None
    if isinstance(importance, bool) or not isinstance(importance, int) or not 1 <= importance <= 100:
        raise InvalidHighlight("Importance is a whole number from 1 to 100")
    return importance


def make(cue: dict, row: int, start: int, end: int, kind: str, importance: int | None, properties: dict) -> dict:
    exact = cue["text"][start:end]
    if not exact.strip():
        raise InvalidHighlight("Select text to highlight, not only spaces")
    return {
        "id": f"h_{secrets.token_hex(4)}", "cueId": cue["id"], "row": row, "kind": kind,
        "start": start, "end": end, "text": exact, "hash": protection.text_hash(exact), "flagged": False,
        "importance": importance, "properties": merge_properties({}, properties),
    }


def selection(cue: dict, start: int, end: int, text: str) -> tuple[int, int]:
    if cue["text"] != text:
        raise InvalidHighlight("The Cue text changed. Select the text again")
    try:
        return protection.from_utf16(cue["text"], start, end)
    except protection.ProtectionError as error:
        raise InvalidHighlight(str(error)) from None


def active(cue: dict) -> list[dict]:
    return [h for h in cue.get("highlights") or [] if not h.get("flagged")]


def find(cue: dict, highlight_id: str) -> dict:
    found = next((h for h in cue.get("highlights") or [] if h["id"] == highlight_id), None)
    if found is None:
        raise HighlightNotFound("Highlight not found")
    return found


def overlapping(cue: dict, start: int, end: int) -> bool:
    return any(start < h["end"] and h["start"] < end for h in active(cue))


def manual_choices(cue: dict) -> int:
    """How many manual choices a plain-caption restoration would discard."""
    return len(cue.get("highlights") or []) + (1 if cue.get("highlightStyle") else 0)


def review(cue: dict) -> dict:
    """Every manual choice on a Cue, for the user to see before anything is reset."""
    return {
        "cueId": cue["id"], "plainCaption": bool(cue.get("plainCaption")),
        "cueProperties": dict(cue.get("highlightStyle") or {}),
        "items": [
            {
                "id": h["id"], "kind": h["kind"], "range": {"start": h["start"], "end": h["end"]}, "text": h["text"],
                "importance": h.get("importance"), "properties": dict(h["properties"]), "flagged": h["flagged"],
            }
            for h in cue.get("highlights") or []
        ],
        "manualCount": manual_choices(cue),
    }


def reanchor(cue: dict, after: str, row: int) -> list[dict]:
    """Highlights carried onto the Cue's edited text; one whose words were touched stops applying (flagged)."""
    return protection.reanchor(cue.get("highlights") or [], cue["text"], after, row=row)


def check_plain(kind: str, properties: dict, importance: object) -> None:
    if kind == "plain" and (properties or importance is not None):
        raise InvalidHighlight("A plain range has no properties or importance")


# --- resolving ----------------------------------------------------------------------------------


def base_values(preset: str) -> dict[str, Any]:
    base = style.PRESETS[preset]
    return {"color": base["original"]["color"], "scale": 1.0, "bold": base["bold"], "motion": "none"}


def resolve(
    manual_range: dict[str, Any], manual_cue: dict[str, Any], emphasis: dict[str, Any], preset: str,
) -> tuple[dict[str, Any], dict[str, str]]:
    """Each property from the first layer that sets it: manual range, manual Cue, semantic style, base style."""
    layers = (("manualRange", manual_range), ("manualCue", manual_cue), ("semanticStyle", emphasis),
              ("baseStyle", base_values(preset)))
    values: dict[str, Any] = {}
    sources: dict[str, str] = {}
    for name in PROPERTIES:
        for source, layer in layers:
            if layer.get(name) is not None:
                values[name], sources[name] = layer[name], source
                break
    return values, sources


def manual_annotations(cue: dict) -> list[dict]:
    """Manual `span` highlights shaped like annotations, so selection keeps them outside intensity limits."""
    return [
        {
            "id": h["id"], "range": {"start": h["start"], "end": h["end"]}, "text": h["text"], "category": MANUAL,
            "priority": h.get("importance") or 100, "reason": "Chosen by hand", "origin": MANUAL,
            "locked": dict(h["properties"]), **({"agent": True} if h.get("agent") else {}),
        }
        for h in active(cue) if h["kind"] == "span"
    ]


def removed_ranges(cue: dict) -> list[tuple[int, int]]:
    return [(h["start"], h["end"]) for h in active(cue) if h["kind"] == "plain"]
