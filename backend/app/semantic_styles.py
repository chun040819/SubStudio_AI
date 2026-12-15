"""Semantic Styles and emphasis intensity (p1-expansion #25).

Annotations (semantics.py) say which words matter; this module decides how many of them
a Cue shows and how they look. It reads the cached annotations only, so switching a
Semantic Style, a base Preset or the intensity never reaches the model (ADR 0016).

Per Cue, intensity permits 0/1/2/3 automatic spans with coverage targets of 0/15/30/50%
of its text. Whole terms are never trimmed, so a single long term may exceed the target (the first
pick is always allowed), and a short Cue ignores coverage but not the span count. Manual marks are kept exactly,
outside those limits, and automatic spans never overlap them.
"""

from typing import Literal

import regex

from app import bilingual, highlights, semantics, style
from app.projects import ProjectStore

IntensityName = Literal["off", "low", "medium", "high"]
SemanticStyleName = Literal["minimal", "social", "educational", "business", "podcast"]

DEFAULT_INTENSITY: IntensityName = "medium"
DEFAULT_SEMANTIC_STYLE: SemanticStyleName = "minimal"

# name: (automatic spans per Cue, coverage target as a share of the Cue's text)
INTENSITIES: dict[str, tuple[int, float]] = {
    "off": (0, 0.0),
    "low": (1, 0.15),
    "medium": (2, 0.30),
    "high": (3, 0.50),
}

# Each Semantic Style: how its emphasis looks, and which annotation categories it favours.
# Favoured categories gain rank, so they win a limited slot over a higher-priority general term.
SEMANTIC_STYLES: dict[str, dict] = {
    "minimal": {
        "emphasis": {"color": "#FFFFFF", "scale": 1.0, "bold": True, "motion": "none"},
        "favours": {},
    },
    "social": {
        "emphasis": {"color": "#FFE066", "scale": 1.2, "bold": True, "motion": "pop"},
        "favours": {"callToAction": 30, "contrast": 20, "number": 15},
    },
    "educational": {
        "emphasis": {"color": "#7DD3FC", "scale": 1.05, "bold": True, "motion": "none"},
        "favours": {"term": 30, "concept": 30, "comparison": 15},
    },
    "business": {
        "emphasis": {"color": "#86EFAC", "scale": 1.1, "bold": True, "motion": "none"},
        "favours": {"number": 30, "conclusion": 30, "comparison": 15},
    },
    "podcast": {
        "emphasis": {"color": "#F5E6C8", "scale": 1.0, "bold": False, "motion": "fade"},
        "favours": {"entity": 20, "contrast": 15},
    },
}
SHORT_CUE = 10  # non-space characters; at or below this a Cue is exempt from coverage targets
MANUAL = highlights.MANUAL


class InvalidSemanticStyleRequest(ValueError):
    pass


def catalogue() -> dict:
    """What `/api/styles` offers besides the base Presets."""
    return {
        "semanticStyles": SEMANTIC_STYLES,
        "defaultSemanticStyle": DEFAULT_SEMANTIC_STYLE,
        "intensities": {
            name: {"maxSpans": spans, "coverage": coverage} for name, (spans, coverage) in INTENSITIES.items()
        },
        "defaultIntensity": DEFAULT_INTENSITY,
    }


def resolve(preset: str, semantic_style: str, intensity: str) -> dict:
    """Validate a combination; any Preset pairs with any Semantic Style and intensity."""
    if preset not in style.PRESETS:
        raise InvalidSemanticStyleRequest(f"Unknown Preset {preset}")
    if semantic_style not in SEMANTIC_STYLES:
        raise InvalidSemanticStyleRequest(f"Unknown Semantic Style {semantic_style}")
    if intensity not in INTENSITIES:
        raise InvalidSemanticStyleRequest(f"Unknown intensity {intensity}")
    spans, coverage = INTENSITIES[intensity]
    return {
        "preset": preset, "semanticStyle": semantic_style, "intensity": intensity,
        "maxSpans": spans, "coverage": coverage,
        "emphasis": SEMANTIC_STYLES[semantic_style]["emphasis"],
    }


def _width(text: str) -> int:
    return len(regex.sub(r"\s", "", text))


def select(text: str, annotations: list[dict], semantic_style: str, intensity: str) -> list[dict]:
    """The annotations to emphasise in one Cue, in reading order.

    `annotations` carry `range`, `category`, `priority` and `origin`. Manual ones always
    stay; automatic ones fill what intensity allows, best first, skipping any that would
    push coverage past the target (except the first, which is a whole term).
    """
    limit, target = INTENSITIES[intensity]
    favours = SEMANTIC_STYLES[semantic_style]["favours"]
    manual = [a for a in annotations if a["origin"] == MANUAL]
    taken = [(a["range"]["start"], a["range"]["end"]) for a in manual]
    automatic = sorted(
        (a for a in annotations if a["origin"] != MANUAL),
        key=lambda a: (-(a["priority"] + favours.get(a["category"], 0)), a["range"]["start"]),
    )
    total = _width(text)
    picked: list[dict] = []
    covered = 0
    for annotation in automatic:
        if len(picked) >= limit:
            break
        start, end = annotation["range"]["start"], annotation["range"]["end"]
        if any(start < b and a < end for a, b in taken):
            continue
        size = _width(text[start:end])
        if picked and total > SHORT_CUE and covered + size > target * total:
            continue
        picked.append(annotation)
        taken.append((start, end))
        covered += size
    return sorted([*manual, *picked], key=lambda a: a["range"]["start"])


HIGHLIGHTS = ("original", "translation", "bilingual")


def _translated(annotations: list[dict], marks: dict[str, tuple[int, int]], translation: str) -> list[dict]:
    """The annotations that have a verified place in the Translation, moved onto its text."""
    return [
        {**a, "range": {"start": marks[a["id"]][0], "end": marks[a["id"]][1]}, "text": translation[marks[a["id"]][0] : marks[a["id"]][1]]}
        for a in annotations if a["id"] in marks and a["origin"] != MANUAL
    ]


def _linked_spans(chosen: list[dict], annotations: list[dict], marks: dict[str, tuple[int, int]],
                  translation: str) -> list[dict]:
    automatic = _translated(chosen, marks, translation)
    # An Agent mark can reuse an existing exact bilingual link. An unmatched or ambiguous
    # range remains original-only. A later manual edit clears the Agent marker.
    by_range: dict[tuple[int, int], list[dict]] = {}
    for item in annotations:
        span = (item["range"]["start"], item["range"]["end"])
        by_range.setdefault(span, []).append(item)
    for item in chosen:
        if not item.get("agent"):
            continue
        span = (item["range"]["start"], item["range"]["end"])
        matches = by_range.get(span) or []
        if len(matches) == 1 and matches[0]["id"] in marks:
            start, end = marks[matches[0]["id"]]
            if not any(start < other["range"]["end"] and other["range"]["start"] < end for other in automatic):
                automatic.append({**item, "range": {"start": start, "end": end}, "text": translation[start:end]})
    return sorted(automatic, key=lambda item: item["range"]["start"])


def _spans(cue: dict, annotations: list[dict], choice: dict) -> list[dict]:
    """One Cue's emphasis with every property resolved: manual range, manual Cue, semantic style, base style."""
    if cue.get("plainCaption"):
        return []
    removed = highlights.removed_ranges(cue)
    kept = [
        a for a in annotations
        if a["origin"] == MANUAL or not any(a["range"]["start"] < b and s < a["range"]["end"] for s, b in removed)
    ]
    chosen = select(cue["text"], [*kept, *highlights.manual_annotations(cue)], choice["semanticStyle"], choice["intensity"])
    cue_locked = cue.get("highlightStyle") or {}
    spans = []
    for annotation in chosen:
        locked = annotation.get("locked") or {}
        properties, sources = highlights.resolve(locked, cue_locked, choice["emphasis"], choice["preset"])
        spans.append({**annotation, "properties": properties, "sources": sources})
    return spans


def apply(
    store: ProjectStore, project_id: str, model: str, preset: str, semantic_style: str, intensity: str,
    highlight: str = "original", linked: bool = True, *, project: dict | None = None,
) -> dict:
    """Emphasis per analysed Cue for one combination. Reads cached annotations; never calls a model.

    `highlight` says which rows carry marks. Linked, the Translation shows the equivalents of the
    original marks chosen; independent, it picks its own marks from the matched terms within its own limits.
    Marks whose match is uncertain or stale are never shown.
    """
    if highlight not in HIGHLIGHTS:
        raise InvalidSemanticStyleRequest(f"Unknown highlight {highlight}")
    choice = resolve(preset, semantic_style, intensity)
    project = project if project is not None else store.read(project_id)
    cues = {cue["id"]: cue for cue in project.get("cues") or []}
    analysed = semantics.read(store, project_id, model, project=project)["items"]
    links = (
        bilingual.read(store, project_id, cues, {i["cueId"]: i["annotations"] for i in analysed})
        if highlight != "original" else {}
    )
    items = []
    for item in analysed:
        cue = cues[item["cueId"]]
        chosen = _spans(cue, item["annotations"], choice)
        entry = {
            "cueId": item["cueId"], "role": item["role"], "priority": item["priority"],
            "spans": chosen if highlight != "translation" else [], "validity": item["validity"],
        }
        if highlight != "original":
            link = links.get(item["cueId"])
            translation = cue.get("translation") or ""
            marks = link["marks"] if link else {}
            if linked:
                moved = _linked_spans(chosen, item["annotations"], marks, translation)
            else:
                moved = select(translation, _translated(item["annotations"], marks, translation), semantic_style, intensity)
            entry["translationSpans"] = moved
            entry["translationValidity"] = {
                "status": link["status"] if link else ("unlinked" if translation else "none"),
            }
        items.append(entry)
    seen = {item["cueId"] for item in items}
    for cue in cues.values():  # manual choices on a Cue the model never analysed still show
        if cue["id"] not in seen and (cue.get("highlights") or cue.get("highlightStyle")):
            entry = {
                "cueId": cue["id"], "role": "Normal", "priority": 0,
                "spans": _spans(cue, [], choice) if highlight != "translation" else [],
                "validity": {"status": "unanalysed", "reasons": []},
            }
            if highlight != "original":
                entry["translationSpans"] = []
                entry["translationValidity"] = {"status": "unlinked" if cue.get("translation") else "none"}
            items.append(entry)
    items.sort(key=lambda item: cues[item["cueId"]]["start"])
    return {**choice, "highlight": highlight, "linked": linked, "style": style.PRESETS[preset], "items": items}
