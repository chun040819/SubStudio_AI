"""Prepare scoped subtitle changes without publishing a Project revision."""

from collections import defaultdict
from secrets import token_hex
from typing import Annotated, Literal

import regex
from pydantic import BaseModel, ConfigDict, Field

from app import analysis, highlights, protection, segmentation, timeline, translate
from app.assistant import TextRange
from app.cues import mint_cue_id, to_taiwan

Text = Annotated[str, Field(max_length=2000)]
Time = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Replace(Args):
    op: Literal["replace"]
    range: TextRange
    text: Text


class Add(Args):
    op: Literal["add"]
    start: Time
    end: Time
    text: Text


class Delete(Args):
    op: Literal["delete"]
    cueId: str


class Retime(Args):
    op: Literal["retime"]
    cueId: str
    start: Time
    end: Time


class Split(Args):
    op: Literal["split"]
    cueId: str
    offset: Annotated[int, Field(gt=0)]
    at: Time


class Merge(Args):
    op: Literal["merge"]
    cueIds: list[str] = Field(min_length=2, max_length=20)


Operation = Annotated[Replace | Add | Delete | Retime | Split | Merge, Field(discriminator="op")]


class CueEditArgs(Args):
    operations: list[Operation] = Field(min_length=1, max_length=20)


class HighlightArgs(Args):
    terms: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(min_length=1, max_length=20)
    color: str = Field(pattern=r"^#[a-fA-F0-9]{6}$")


class TranslationItem(Args):
    cueId: str
    text: Annotated[str, Field(min_length=1, max_length=4000)]


class TranslationArgs(Args):
    target: translate.Target
    items: list[TranslationItem] = Field(min_length=1, max_length=20)


class ResegmentArgs(Args):
    pass


class Conflict(ValueError):
    def __init__(self, code: str, message: str, *cue_ids: str):
        super().__init__(message)
        self.code, self.cue_ids = code, list(cue_ids)


def _manual(cue: dict) -> bool:
    return bool(cue.get("protectedRanges") or cue.get("highlights") or cue.get("highlightStyle")
                or cue.get("plainCaption") or cue.get("translationEdited") or cue.get("asrProtected"))


def _grapheme_boundary(text: str, offset: int) -> bool:
    return offset == 0 or any(match.end() == offset for match in regex.finditer(r"\X", text))


def cue_edits(
    project: dict, scope: list[dict], selected: TextRange | None, args: CueEditArgs, *, bounded: bool,
    time_scope: list[tuple[int, int]] | None = None,
) -> tuple[list[dict], int]:
    original = {cue["id"]: cue for cue in project.get("cues") or []}
    allowed = {cue["id"] for cue in scope}
    ordered_ids = list(original)
    changed = original.copy()
    structural: set[str] = set()
    timed: set[str] = set()
    replacements: dict[str, list[Replace]] = defaultdict(list)
    length = project["video"]["durationSec"]
    number = project.get("nextCueNumber", 1)

    def mint() -> str:
        nonlocal number
        while mint_cue_id(number) in original:
            number += 1
        ident = mint_cue_id(number)
        number += 1
        timed.add(ident)
        return ident

    def require(ids: list[str]) -> list[dict]:
        for ident in ids:
            if ident not in original:
                raise Conflict("NOT_FOUND", "A Cue is not in this Project", ident)
            if ident not in allowed:
                raise Conflict("OUTSIDE_SCOPE", "A Cue is outside the selected scope", ident)
        return [original[ident] for ident in ids]

    for op in args.operations:
        if isinstance(op, Replace):
            ident = op.range.cueId
            require([ident])
            replacements[ident].append(op)
            continue
        if selected:
            raise Conflict("OUTSIDE_SCOPE", "Select whole Cues to change their boundaries", selected.cueId)
        if isinstance(op, Add):
            if not op.text.strip():
                raise Conflict("INVALID_TEXT", "A new Cue needs text")
            if bounded and scope and not (
                min(cue["start"] for cue in scope) <= op.start < op.end <= max(cue["end"] for cue in scope)
            ):
                raise Conflict("OUTSIDE_SCOPE", "New Cue is outside the selected time span")
            ident = mint()
            changed[ident] = {"id": ident, "text": op.text, "start": op.start, "end": op.end}
            continue
        ids = op.cueIds if isinstance(op, Merge) else [op.cueId]
        cues = require(ids)
        if structural.intersection(ids) or len(set(ids)) != len(ids):
            raise Conflict("OVERLAP", "Use one structural operation per Cue", *ids)
        structural.update(ids)
        if blocked := [cue["id"] for cue in cues if (
            cue.get("asrProtected") if isinstance(op, Retime) else _manual(cue)
        )]:
            raise Conflict("PROTECTED_CUE", "The operation would affect reviewed text, timing or style", *blocked)
        cue = cues[0]
        ident = cue["id"]
        if isinstance(op, Delete):
            del changed[ident]
        elif isinstance(op, Retime):
            changed[ident] = {**cue, "start": op.start, "end": op.end, "asrProtected": True}
            timed.add(ident)
        elif isinstance(op, Split):
            if not (0 < op.offset < len(cue["text"]) and _grapheme_boundary(cue["text"], op.offset)
                    and cue["start"] < op.at < cue["end"]):
                raise Conflict("INVALID_SPLIT", "Split inside the text and the Cue time interval", ident)
            left, right = cue["text"][:op.offset], cue["text"][op.offset:]
            if not left.strip() or not right.strip():
                raise Conflict("INVALID_SPLIT", "Both resulting Cues need text", ident)
            other = mint()
            changed[ident] = {**cue, "text": left, "end": op.at,
                              "translationStale": bool(cue.get("translation")), "asrProtected": True}
            changed[other] = {"id": other, "text": right, "start": op.at, "end": cue["end"],
                              "parentCueIds": [ident], "asrProtected": True}
            timed.add(ident)
        else:
            first = ordered_ids.index(ident)
            if ordered_ids[first:first + len(ids)] != ids:
                raise Conflict("INVALID_MERGE", "Merge consecutive Cues in timeline order", *ids)
            translations = segmentation.join_text([c.get("translation") or "" for c in cues])
            changed[ident] = {**cue, "text": segmentation.join_text([c["text"] for c in cues]), "end": cues[-1]["end"],
                              "translation": translations or None, "translationStale": bool(translations),
                              "parentCueIds": ids, "asrProtected": True}
            for removed in ids[1:]:
                del changed[removed]
            timed.add(ident)

    for ident, operations in replacements.items():
        if ident in structural:
            raise Conflict("OVERLAP", "Preview text and structural changes separately for this Cue", ident)
        cue = original[ident]
        text = cue["text"]
        last = len(text)
        locked = cue.get("protectedRanges") or []
        marks = cue.get("highlights") or []
        for op in sorted(operations, key=lambda item: item.range.start, reverse=True):
            start, end = op.range.start, op.range.end
            if end > len(cue["text"]) or cue["text"][start:end] != op.range.text:
                raise Conflict("STALE_SELECTION", "The selected text changed", ident)
            if selected and not selected.start <= start < end <= selected.end:
                raise Conflict("OUTSIDE_SCOPE", "Replacement is outside the selected text", ident)
            if end > last:
                raise Conflict("OVERLAP", "Two replacements cover the same text", ident)
            if not (_grapheme_boundary(cue["text"], start) and _grapheme_boundary(cue["text"], end)):
                raise Conflict("INVALID_TEXT", "A replacement must cover whole characters", ident)
            if protection.overlaps(locked, start, end) or protection.overlaps(marks, start, end):
                raise Conflict("PROTECTED_TEXT", f"Protected text at offsets {start}–{end}: {op.range.text}", ident)
            text = text[:start] + op.text + text[end:]
            delta = len(op.text) - (end - start)
            locked = _shift_ranges(locked, end, delta)
            marks = _shift_ranges(marks, end, delta)
            if op.text.strip() and op.text != op.range.text:
                if len(locked) >= protection.MAX_PROTECTIONS:
                    raise Conflict("PROTECTED_TEXT", "The Cue has reached its protection limit", ident)
                lock = protection.make(ident, ordered_ids.index(ident), text, start, start + len(op.text), f"p_{token_hex(4)}")
                locked.append({**lock, "source": "agent"})
            last = start
        if text == cue["text"]:
            continue
        if not text.strip():
            raise Conflict("INVALID_TEXT", "A Cue needs text", ident)
        updated = {**cue, "text": text, "translationStale": bool(cue.get("translation")), "asrProtected": True}
        if locked:
            updated["protectedRanges"] = sorted(locked, key=lambda mark: mark["start"])
        if cue.get("highlights"):
            updated["highlights"] = marks
        changed[ident] = updated

    for ident in sorted(timed):
        cue = changed[ident]
        if not 0 <= cue["start"] < cue["end"] <= length:
            raise Conflict("INVALID_TIME", "Cue timing must be inside the source video", ident)
        start, end = (timeline.microseconds(cue[key]) for key in ("start", "end"))
        if start >= end:
            raise Conflict("INVALID_TIME", "Cue timing must be inside the source video", ident)
        if time_scope is not None and not any(lo <= start < end <= hi for lo, hi in time_scope):
            raise Conflict("OUTSIDE_SCOPE", "The resulting Cue timing is outside the selected Source Time range", ident)
        for other in changed.values():
            if other["id"] != ident and start < timeline.microseconds(other["end"]) and timeline.microseconds(other["start"]) < end:
                raise Conflict("OVERLAP", "The timing would overlap another Cue", ident, other["id"])
        changed[ident] = {**cue, **timeline.bounds((start, end))}
    return sorted(changed.values(), key=lambda cue: cue["start"]), number


def _shift_ranges(ranges: list[dict], end: int, delta: int) -> list[dict]:
    return [
        {**mark, "start": mark["start"] + delta, "end": mark["end"] + delta}
        if not mark.get("flagged") and mark["start"] >= end else mark
        for mark in ranges
    ]


def emphasize(project: dict, scope: list[dict], selected: TextRange | None, args: HighlightArgs) -> tuple[list[dict], list[str]]:
    patterns = [
        regex.compile((r"(?<![A-Za-z0-9_])" if term[0].isascii() and term[0].isalnum() else "")
                      + regex.escape(term)
                      + (r"(?![A-Za-z0-9_])" if term[-1].isascii() and term[-1].isalnum() else ""), regex.I)
        for term in dict.fromkeys(term.strip() for term in args.terms) if term
    ]
    updated, warnings = {}, []
    for cue in scope:
        ident, text = cue["id"], cue["text"]
        marks = list(cue.get("highlights") or [])
        color = args.color.upper()
        matches = sorted({match.span() for pattern in patterns for match in pattern.finditer(text)})
        for start, end in matches:
            if selected and not selected.start <= start < end <= selected.end:
                continue
            if not (_grapheme_boundary(text, start) and _grapheme_boundary(text, end)):
                continue
            overlap = [mark for mark in marks if not mark.get("flagged") and start < mark["end"] and mark["start"] < end]
            existing = next((mark for mark in overlap if mark.get("agent") and (mark["start"], mark["end"]) == (start, end)), None)
            if (cue.get("plainCaption") or "color" in (cue.get("highlightStyle") or {})
                    or any(mark is not existing for mark in overlap)):
                warnings.append(f"{ident}: preserved manual emphasis on {text[start:end]}")
                continue
            properties = {"color": color}
            if existing:
                marks[marks.index(existing)] = {**existing, "properties": {**existing["properties"], **properties}}
            elif len(marks) < highlights.MAX_HIGHLIGHTS:
                marks.append({**highlights.make(cue, 0, start, end, "span", None, properties), "agent": True})
            else:
                warnings.append(f"{ident}: highlight limit reached")
        if marks != (cue.get("highlights") or []):
            updated[ident] = {**cue, "highlights": marks}
    return [updated.get(cue["id"], cue) for cue in project["cues"]], warnings


def translations(project: dict, scope: list[dict], args: TranslationArgs, model: str) -> tuple[list[dict], list[str]]:
    original = {cue["id"]: cue for cue in project["cues"]}
    allowed = {cue["id"] for cue in scope}
    items = {item.cueId: item.text.strip() for item in args.items}
    if len(items) != len(args.items) or not all(items.values()):
        raise Conflict("INVALID_TEXT", "Provide one nonempty Translation per Cue")
    if outside := items.keys() - allowed:
        raise Conflict("OUTSIDE_SCOPE", "A Translation is outside the selected scope", *sorted(outside))
    if project.get("targetLang") != args.target and any(
        cue.get("translation") and (ident not in items or cue.get("translationEdited")) for ident, cue in original.items()
    ):
        raise Conflict("TARGET_LANGUAGE", "Existing Translations use a different Project language")
    warnings = [f"{ident}: preserved manual Translation" for ident in items if original[ident].get("translationEdited")]
    proposed = {ident: to_taiwan(value) if args.target == "zh-TW" else value for ident, value in items.items()
                if not original[ident].get("translationEdited")}
    env = translate.environment(model, args.target)
    cues = [
        {**cue, "translation": proposed[cue["id"]], "translationStale": False, "translationEdited": False}
        if cue["id"] in proposed else cue for cue in project["cues"]
    ]
    return [
        analysis.record(cue, "translation", analysis.fingerprint(cues, cue["id"], "translation", env))
        if cue["id"] in proposed else cue for cue in cues
    ], warnings
