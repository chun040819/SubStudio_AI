"""Previewed, lossless Cue resegmentation (p1-expansion #24).

Proposes new Cue boundaries within reading limits and commits the chosen ones as
one revision. No model is called: boundaries come from punctuation, spaces and,
where reliable, word alignment. Protected text, Project Glossary terms and cached
semantic annotations are never cut. A boundary the user made is never removed.

Text is never rewritten. A split hands every character to exactly one piece; a
merge joins two Cues with the space their boundary stood for, where Latin words
need one. Timing from alignment is marked "aligned"; otherwise it is shared out by
reading weight and marked "estimated", which never justifies timed word effects.
"""

import unicodedata
from typing import NamedTuple, TypeVar

import regex
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app import analysis, cuesync, glossary, protection, semantics
from app.cues import mint_cue_id
from app.projects import ProjectStore

MERGE_GAP = 1.0
_NO_LINE_START = ("Pe", "Pf", "Po")
_OPENERS = ("Ps", "Pi")


class SegmentationConflict(Exception):
    pass


class InvalidSegmentation(ValueError):
    pass


class ReadingLimits(BaseModel):
    """Per line and per second, counted separately for wide (Chinese) and other (English) characters."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    cjkPerLine: int = Field(16, ge=4, le=100)
    latinPerLine: int = Field(42, ge=10, le=200)
    lines: int = Field(2, ge=1, le=2)
    minSeconds: float = Field(1.0, gt=0, le=10)
    maxSeconds: float = Field(7.0, ge=1, le=60)
    cjkPerSecond: float = Field(10.0, ge=1, le=100)
    latinPerSecond: float = Field(20.0, ge=1, le=200)

    @model_validator(mode="after")
    def _ordered(self):
        if self.maxSeconds <= self.minSeconds:
            raise ValueError("maxSeconds must exceed minSeconds")
        return self


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cueIds: list[str] = []
    """Cues to resegment; left out, every Cue."""
    limits: ReadingLimits | None = None
    """Left out, the Project's saved limits, else the defaults. Applying saves what is given."""


class Apply(Request):
    digest: str
    changeIds: list[str]
    """Empty only to save `limits` without changing a Cue."""

    @model_validator(mode="after")
    def _does_something(self):
        if not self.changeIds and self.limits is None:
            raise ValueError("Choose a change or give limits to save")
        return self


# --- measuring text --------------------------------------------------------------------------


def _wide(char: str) -> bool:
    return unicodedata.east_asian_width(char[0]) in ("W", "F")


def _counts(text: str) -> tuple[int, int]:
    """Wide and other characters, by grapheme, ignoring outer whitespace."""
    graphemes = regex.findall(r"\X", text.strip())
    wide = sum(map(_wide, graphemes))
    return wide, len(graphemes) - wide


def _reading_seconds(text: str, limits: ReadingLimits) -> float:
    wide, other = _counts(text)
    return wide / limits.cjkPerSecond + other / limits.latinPerSecond


def _fill(text: str, limits: ReadingLimits) -> float:
    """Share of one line the text takes."""
    wide, other = _counts(text)
    return wide / limits.cjkPerLine + other / limits.latinPerLine


def _separator(left: str, right: str) -> str:
    """The space a Cue boundary stood for, when the two texts would otherwise glue words together."""
    if not left or not right or left[-1].isspace() or right[0].isspace() or _wide(left[-1]) or _wide(right[0]):
        return ""
    return " "


def join_text(texts: list[str]) -> str:
    """Join adjacent Cue text without gluing Latin words together."""
    joined = ""
    for text in texts:
        joined += _separator(joined, text) + text
    return joined


# --- where a Cue may be cut ------------------------------------------------------------------


def _boundaries(text: str) -> list[int]:
    """Offsets where a new piece may start: after whitespace, or beside a wide character."""
    offsets, ends = [], [m.end() for m in regex.finditer(r"\X", text)]
    for at in ends[:-1]:
        before, after = text[at - 1], text[at]
        if not text[:at].strip() or not text[at:].strip():
            continue  # a piece of nothing but spaces has no time of its own
        if after.isspace() or unicodedata.category(after) in _NO_LINE_START or unicodedata.category(before) in _OPENERS:
            continue
        if before.isspace() or _wide(before) or _wide(after):
            offsets.append(at)
    return offsets


def _kept_whole(cue: dict, terms: list[str], annotated: list[tuple[int, int]]) -> list[tuple[int, int]]:
    ranges = [(p["start"], p["end"]) for p in cue.get("protectedRanges", []) if not p["flagged"]]
    for term in terms:
        ranges.extend(m.span() for m in regex.finditer(regex.escape(term), cue["text"], regex.IGNORECASE))
    return ranges + annotated


def _break_penalty(text: str, at: int) -> float:
    before = text[:at].rstrip()
    if before and before[-1] in "。！？.!?…":
        return 0.0
    if before and before[-1] in "，、；：,;:":
        return 1.0
    return 4.0 if text[at - 1].isspace() else 6.0


# --- splitting one Cue -----------------------------------------------------------------------


class Piece(NamedTuple):
    first: int
    last: int
    """Offsets of the piece in its Cue's text."""
    start: float
    end: float


def _lines_needed(text: str, breaks: list[int], first: int, last: int, limits: ReadingLimits) -> int:
    """Lines a renderer would show the piece on: its own line breaks, and wraps that never cut a word."""
    total = 0
    for row in regex.finditer(r"[^\n]+", text[first:last].strip()):
        offset = first + len(text[first:last]) - len(text[first:last].lstrip())
        begin, end = offset + row.start(), offset + row.end()
        lines, line_start, previous = 1, begin, begin
        for at in [*(b for b in breaks if begin < b < end), end]:
            if _fill(text[line_start:at], limits) > 1 and previous > line_start:
                lines, line_start = lines + 1, previous
            previous = at
        total += lines if _fill(text[line_start:end], limits) <= 1 else lines + 1
    return max(total, 1)


def _too_many_lines(text: str, limits: ReadingLimits) -> bool:
    return _lines_needed(text, _boundaries(text), 0, len(text), limits) > limits.lines


def _timer(cue: dict, words: list[cuesync.Word] | None, limits: ReadingLimits):
    """The Source Time of a piece: from its words, else its share of the Cue by reading weight."""
    text = cue["text"]
    if words:
        def aligned(first: int, last: int) -> tuple[float, float]:
            held = [w for w in words if first <= w.span_start < last]
            start = cue["start"] if first == 0 else held[0].start / 1_000_000
            end = cue["end"] if last == len(text) else held[-1].end / 1_000_000
            return start, end

        return aligned
    total = _reading_seconds(text, limits) or 1.0
    length = cue["end"] - cue["start"]

    def estimated(first: int, last: int) -> tuple[float, float]:
        at = lambda offset: cue["start"] + length * _reading_seconds(text[:offset], limits) / total
        return (at(first) if first else cue["start"]), (at(last) if last < len(text) else cue["end"])

    return estimated


def _split(cue: dict, keep: list[tuple[int, int]], limits: ReadingLimits) -> tuple[list[Piece], str]:
    """The fewest pieces that fit, cutting at the best boundaries; and how their times were found."""
    text = cue["text"]
    words = cuesync.timed_spans(cue)
    breaks = _boundaries(text)
    usable = [b for b in breaks if not any(s < b < e for s, e in keep)]
    if words:
        starts = {w.span_start for w in words[1:]}
        usable = [b for b in usable if b in starts]
    time = _timer(cue, words, limits)
    points = [0, *usable, len(text)]
    whole = _fill(text, limits) or 1.0
    # best[j]: (limit violations, cost, previous point) for the text up to points[j].
    best: list[tuple[int, float, int]] = [(0, 0.0, 0)]
    for j in range(1, len(points)):
        found = None
        for i in range(j - 1, -1, -1):
            first, last = points[i], points[j]
            lines = _lines_needed(text, breaks, first, last, limits)
            start, end = time(first, last)
            seconds = end - start
            violations = (
                10 * max(0, lines - limits.lines)
                + (seconds > limits.maxSeconds + 1e-6)
                + (seconds < limits.minSeconds - 1e-6)
            )
            cost = 10.0 + (_break_penalty(text, last) if last < len(text) else 0.0)
            cost += 4 * (_fill(text[first:last], limits) / whole) ** 2
            option = (best[i][0] + violations, best[i][1] + cost, i)
            if found is None or option[:2] < found[:2]:
                found = option
            if lines > limits.lines + 1:
                break  # longer pieces only get worse
        assert found is not None
        best.append(found)
    cuts, j = [], len(points) - 1
    while j:
        cuts.append((points[best[j][2]], points[j]))
        j = best[j][2]
    pieces = [Piece(first, last, *time(first, last)) for first, last in reversed(cuts)]
    return pieces, "aligned" if words else "estimated"


# --- proposing -------------------------------------------------------------------------------


def _manual(cue: dict) -> bool:
    """Whether the user may have placed this Cue's boundaries: made or edited by hand, or of unknown origin."""
    return not cue.get("asrRunId") or bool(cue.get("asrProtected"))


def _mergeable(a: dict, b: dict, limits: ReadingLimits) -> bool:
    text = join_text([a["text"], b["text"]])
    return (
        not _manual(a) and not _manual(b)
        and a.get("asrRunId") == b.get("asrRunId")
        and 0 <= b["start"] - a["end"] <= MERGE_GAP
        and min(a["end"] - a["start"], b["end"] - b["start"]) < limits.minSeconds
        and b["end"] - a["start"] <= limits.maxSeconds
        and not _too_many_lines(text, limits)
    )


def _shifted(ranges: list[dict], first: int, last: int, offset: int) -> list[dict]:
    return [
        {**r, "start": r["start"] - first + offset, "end": r["end"] - first + offset}
        for r in ranges if first <= r["start"] < last
    ]


def _rebound(cue: dict, record: dict, *names: str) -> dict:
    """The Cue with an alignment record moved onto its new text or times; model and settings stay."""
    now = analysis.fingerprint([cue], cue["id"], "alignment")
    return analysis.record(cue, "alignment", {**record["deps"], **{name: now[name] for name in names}})


def _realigned(piece: dict, source: dict, first: int, last: int) -> dict:
    """The piece with its share of the source Cue's word times, still bound to what it was computed from."""
    words = cuesync.timed_spans(source)
    if not words:
        return piece
    raw = analysis.timed_words(source) or []
    held = [
        {**item, **({"from": w.text_start - first, "to": w.text_end - first} if "from" in item else {})}
        for item, w in zip(raw, words) if first <= w.span_start < last
    ]
    if not isinstance(source.get("alignment"), dict):
        return {**piece, "words": held}
    piece = {**piece, "alignment": {**source["alignment"], "words": held, "textHash": protection.text_hash(piece["text"])}}
    return _rebound(piece, source["analysis"]["alignment"], "text", "source", "range")


_DERIVED = ("words", "alignment", "analysis", "protectedRanges")


def _piece_cue(source: dict, piece: Piece, index: int, ident: str) -> dict:
    """One piece of a split Cue. The first keeps the Cue's ID and Translation."""
    text = source["text"][piece.first : piece.last]
    cue = {k: v for k, v in source.items() if k not in _DERIVED}
    cue.update(id=ident, start=round(piece.start, 6), end=round(piece.end, 6), text=text)
    held = source.get("protectedRanges", [])
    ranges = _shifted([p for p in held if not p["flagged"]], piece.first, piece.last, 0)
    if not index:  # flagged ones point nowhere reliable; keep them for the user to unlock
        ranges += [p for p in held if p["flagged"]]
    if ranges:
        cue["protectedRanges"] = [{**p, "cueId": ident} for p in ranges]
    cue["parentCueIds"] = [source["id"]]
    cue["translationStale"] = bool(source.get("translation") or source.get("translationStale"))
    if index:
        cue.update(translation=None, translationEdited=False)
    elif record := source.get("analysis", {}).get("translation"):
        cue["analysis"] = {"translation": record}
    return _realigned(cue, source, piece.first, piece.last)


def _merged(a: dict, b: dict) -> dict:
    text = join_text([a["text"], b["text"]])
    offset = len(text) - len(b["text"])
    cue = {k: v for k, v in a.items() if k not in _DERIVED}
    translation = join_text([t for t in (a.get("translation"), b.get("translation")) if t]) or None
    cue.update(
        end=b["end"], text=text, translation=translation,
        translationStale=bool(translation or a.get("translationStale") or b.get("translationStale")),
        translationEdited=bool(a.get("translationEdited") or b.get("translationEdited")),
        parentCueIds=list(dict.fromkeys([
            *a.get("parentCueIds", [a["id"]]), *b.get("parentCueIds", [b["id"]])
        ])),
    )
    later_ranges = [
        {**p, "cueId": a["id"], "start": p["start"] + offset, "end": p["end"] + offset}
        for p in b.get("protectedRanges", [])
    ]
    if ranges := [*a.get("protectedRanges", []), *later_ranges]:
        cue["protectedRanges"] = ranges
    first, second = cuesync.timed_spans(a), cuesync.timed_spans(b)
    if first and second:
        held = analysis.timed_words(a) or []
        later = [
            {**w, **({"from": w["from"] + offset, "to": w["to"] + offset} if "from" in w else {})}
            for w in analysis.timed_words(b) or []
        ]
        words = [*held, *later]
        if isinstance(a.get("alignment"), dict) and isinstance(b.get("alignment"), dict):
            cue["alignment"] = {**a["alignment"], "words": words, "textHash": protection.text_hash(text)}
            cue = _rebound(cue, a["analysis"]["alignment"], "text", "source", "range")
        else:
            cue["words"] = words
    return cue


def _retimed(cue: dict, following: float, limit: float, limits: ReadingLimits) -> dict:
    """The Cue held longer, into the silence after it, when it is too short or too fast to read."""
    wanted = min(max(limits.minSeconds, _reading_seconds(cue["text"], limits)), limits.maxSeconds)
    end = round(min(cue["start"] + wanted, following, limit), 6)
    if end <= cue["end"] + 1e-3:
        return cue
    held = {**cue, "end": end}
    if isinstance(cue.get("alignment"), dict) and cuesync.timed_spans(cue):
        held = _rebound(held, cue["analysis"]["alignment"], "range")
    return held


def _warnings(cue: dict, limits: ReadingLimits) -> list[str]:
    text, seconds = cue["text"], cue["end"] - cue["start"]
    found = []
    if _too_many_lines(text, limits):
        found.append("lineTooLong")
    if (translation := cue.get("translation")) and _too_many_lines(translation, limits):
        found.append("translationTooLong")
    if seconds < limits.minSeconds - 1e-3:
        found.append("tooShort")
    if seconds > limits.maxSeconds + 1e-3:
        found.append("tooLong")
    if _reading_seconds(text, limits) > seconds + 1e-3:
        found.append("tooFast")
    return found


class _Group(NamedTuple):
    before: list[dict]
    after: list[dict]
    timing: str


def _propose(store: ProjectStore, project_id: str, project: dict, request: Request) -> tuple[list[_Group], list[dict]]:
    """Every change, and warnings for Cues left as they are. New Cues have placeholder IDs."""
    limits = request.limits
    assert limits is not None
    cues = sorted(project.get("cues") or [], key=lambda c: c["start"])
    ids = {cue["id"] for cue in cues}
    if missing := [i for i in request.cueIds if i not in ids]:
        raise InvalidSegmentation(f"Unknown Cue {', '.join(missing)}")
    wanted = set(request.cueIds) or ids
    terms = [
        term for entry in glossary.read(store, project_id)["items"]
        for term in (entry["canonical"], *entry["aliases"], *entry["variants"])
    ]
    annotated = semantics.marked_ranges(store, project_id, cues)
    length = project["video"]["durationSec"]
    groups: list[_Group] = []
    unfixed: list[dict] = []
    index = 0
    while index < len(cues):
        cue = cues[index]
        following = cues[index + 1] if index + 1 < len(cues) else None
        if cue["id"] not in wanted:
            index += 1
            continue
        if following and following["id"] in wanted and _mergeable(cue, following, limits):
            groups.append(_Group([cue, following], [_merged(cue, following)], "kept"))
            index += 2
            continue
        next_start = following["start"] if following else length
        pieces, timing = [Piece(0, len(cue["text"]), cue["start"], cue["end"])], "kept"
        oversized = {"lineTooLong", "tooLong"} & set(_warnings(cue, limits))
        if oversized and cue["text"].strip():
            split, how = _split(cue, _kept_whole(cue, terms, annotated.get(cue["id"], [])), limits)
            if len(split) > 1:
                pieces, timing = split, how
        after = [cue] if len(pieces) == 1 else [
            _piece_cue(cue, piece, n, cue["id"] if not n else f"{cue['id']}+{n}")
            for n, piece in enumerate(pieces)
        ]
        if not _manual(cue):
            last = after[-1]
            after[-1] = _retimed(last, next_start, length, limits)
        if len(after) > 1 or after[0]["end"] != cue["end"]:
            groups.append(_Group([cue], after, timing))
        elif found := _warnings(cue, limits):
            unfixed.append({"cueId": cue["id"], "warnings": found})
        index += 1
    return groups, unfixed


def _shown(cue: dict) -> dict:
    return {key: cue[key] for key in ("id", "start", "end", "text")}


def _document(project: dict, request: Request, groups: list[_Group], kept: list[dict]) -> dict:
    assert request.limits is not None
    changes = [
        {
            "changeId": g.before[0]["id"],
            "kind": "merge" if len(g.before) > 1 else "split" if len(g.after) > 1 else "retime",
            "before": [_shown(c) for c in g.before],
            "after": [
                {**_shown(c), "timing": g.timing, "warnings": _warnings(c, request.limits)} for c in g.after
            ],
            "translationStale": any(c["translationStale"] for c in g.after),
        }
        for g in groups
    ]
    limits = request.limits.model_dump()
    return {
        "revisionId": project.get("revisionId"), "limits": limits, "changes": changes, "warnings": kept,
        "digest": analysis.digest(project.get("revisionId"), limits, changes),
    }


_R = TypeVar("_R", bound=Request)


def _effective(project: dict, request: _R) -> _R:
    limits = request.limits or ReadingLimits(**project.get("readingLimits", {}))
    return request.model_copy(update={"limits": limits})


def preview(store: ProjectStore, project_id: str, request: Request) -> dict:
    """Proposed boundaries. Reading only: nothing is stored."""
    project = store.read(project_id)
    request = _effective(project, request)
    return _document(project, request, *_propose(store, project_id, project, request))


def _check(before: list[dict], after: list[dict], length: float) -> None:
    """Last guard before committing: same text, and times that are ordered and legal."""
    if join_text([c["text"] for c in before]) != join_text([c["text"] for c in after]):
        raise SegmentationConflict("The proposal would change the text, so nothing was applied")
    held = {cue["id"]: cue for cue in before}
    latest = max((cue["end"] for cue in before), default=0)
    for index, cue in enumerate(after):
        if held.get(cue["id"]) == cue:
            continue  # untouched Cues keep whatever times they had
        following = after[index + 1]["start"] if index + 1 < len(after) else max(length, latest)
        previous = after[index - 1]["end"] if index else 0.0
        original = held.get(cue["id"], cue)
        if not (
            0 <= cue["start"] < cue["end"] <= max(following, original["end"]) + 1e-6
            and cue["start"] >= min(previous, original["start"]) - 1e-6
        ):
            raise SegmentationConflict("The proposal has illegal Cue times, so nothing was applied")


def apply(store: ProjectStore, project_id: str, decision: Apply, expected: str) -> dict:
    """Commit the chosen changes as one revision (one Undo)."""
    project = store.read(project_id)
    override = decision.limits
    decision = _effective(project, decision)
    groups, kept = _propose(store, project_id, project, decision)
    if _document(project, decision, groups, kept)["digest"] != decision.digest:
        raise SegmentationConflict("The proposal is out of date. Preview again before applying")
    by_change = {g.before[0]["id"]: g for g in groups}
    if unknown := [i for i in decision.changeIds if i not in by_change]:
        raise InvalidSegmentation(f"Unknown change {', '.join(unknown)}")
    result, number = _materialize(project, [by_change[i] for i in decision.changeIds])
    store.update(project_id, expected=expected, actor="user", kind="resegment", cues=result, nextCueNumber=number,
                 **({"readingLimits": override.model_dump()} if override else {}))
    return store.read(project_id)



def _materialize(project: dict, groups: list[_Group]) -> tuple[list[dict], int]:
    cues = sorted(project.get("cues") or [], key=lambda c: c["start"])
    chosen = {group.before[0]["id"]: group for group in groups}
    replaced = {c["id"] for g in chosen.values() for c in g.before}
    number = project.get("nextCueNumber", 1)
    taken = {cue["id"] for cue in cues}
    result: list[dict] = []
    for cue in cues:
        if cue["id"] not in replaced:
            result.append(cue)
            continue
        if cue["id"] not in chosen:
            continue  # merged into the Cue before it
        for index, made in enumerate(chosen[cue["id"]].after):
            if index:
                while mint_cue_id(number) in taken:
                    number += 1
                made = {**made, "id": mint_cue_id(number)}
                if ranges := made.get("protectedRanges"):
                    made["protectedRanges"] = [{**p, "cueId": made["id"]} for p in ranges]
                number += 1
            result.append(made)
    _check(cues, result, project["video"]["durationSec"])
    return result, number


def scoped_cues(
    store: ProjectStore, project_id: str, project: dict, cue_ids: list[str],
) -> tuple[list[dict], int, list[str]]:
    """Reuse lossless segmentation while keeping reviewed settings and boundaries intact."""
    request = _effective(project, Request(cueIds=cue_ids))
    groups, kept = _propose(store, project_id, project, request)
    accepted, warnings = [], [f"{item['cueId']}: {', '.join(item['warnings'])}" for item in kept]
    for group in groups:
        blocked = [cue["id"] for cue in group.before if _manual(cue) or cue.get("translationEdited")
                   or cue.get("highlights") or cue.get("highlightStyle") or cue.get("plainCaption")]
        if blocked:
            warnings.extend(f"{cue_id}: protected boundary or manual override" for cue_id in blocked)
        else:
            accepted.append(group)
    result, number = _materialize(project, accepted)
    return result, number, warnings
