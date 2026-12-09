"""Cue shaping: a pure function from ASR segments to Cues."""

import re
from collections.abc import Sequence
from typing import NamedTuple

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


def to_taiwan(text: str) -> str:
    """Chinese text in Traditional characters and Taiwan wording."""
    return _to_taiwan.convert(text)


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


_MAX_SECONDS = 7.0
_SHORT_SECONDS = 1.0
_MERGE_GAP = 1.0
# A segment counts as phantom when at least this share of it lies in silence.
_SILENT_SHARE = 0.8
_CJK = {"zh", "ja"}
# Characters per line. Japanese shares the Chinese limit for now (MVP scope).
_CJK_LINE_LIMIT = 16
_LATIN_LINE_LIMIT = 42
_BREAK = re.compile(r"(?<=[，。！？、；：…])|(?<=[,.!?;:])\s+")
# Known ASR hallucinations, dropped in every language (MVP scope).
_PHRASES = [
    "thanks for watching", "thank you for watching", "please subscribe",
    "subscribe to my channel", "like and subscribe", "see you next time",
    "请不吝点赞订阅转发打赏支持明镜与点点栏目", "字幕由amara.org社区提供", "谢谢观看", "感谢观看",
    "請不吝點贊訂閱轉發打賞支持明鏡與點點欄目",
]
_NOISE = re.compile(r"[\W_]+")


def _key(text: str) -> str:
    return _NOISE.sub("", _to_taiwan.convert(text).lower())


_HALLUCINATIONS = {_key(p) for p in _PHRASES}


class Span(NamedTuple):
    start: float
    end: float
    text: str


class LineRules(NamedTuple):
    """How long a line may be and how its words join, per language."""

    limit: int
    joiner: str

    @classmethod
    def for_language(cls, language: str | None) -> "LineRules":
        if language in _CJK:
            return cls(_CJK_LINE_LIMIT, "")
        return cls(_LATIN_LINE_LIMIT, " ")

    def words(self, text: str) -> list[str]:
        return text.split(" ") if self.joiner else list(text)


def mint_cue_id(number: int) -> str:
    return f"c_{number:04d}"


def shape(
    segments: list[dict],
    language: str | None,
    first_number: int,
    silences: Sequence[tuple[float, float]] = (),
) -> list[dict]:
    """Readable Cues in time order, never overlapping, numbered from `first_number`.

    Lines fit the language's length limit, Cues last 1-7 s, long segments split at
    punctuation (then between words) with char-proportional timing, and phantoms in
    silence are dropped.
    """
    rules = LineRules.for_language(language)
    spans: list[Span] = []
    previous_end = 0.0
    for segment in sorted(segments, key=lambda s: s["start"]):
        text = " ".join(segment["text"].split())
        if language == "zh":
            text = _to_taiwan.convert(text)
        if not text or _key(text) in _HALLUCINATIONS or _silent(segment, silences):
            continue
        start = max(segment["start"], previous_end)
        end = max(segment["end"], start + _MIN_SECONDS)
        spans.extend(_split(text, start, end, rules))
        previous_end = end
    spans = _merge_short(spans, rules)
    return [
        {
            "id": mint_cue_id(first_number + index),
            "start": round(span.start, 3),
            # A single word longer than 7 s cannot be split, so it is clipped.
            "end": round(min(span.end, span.start + _MAX_SECONDS), 3),
            "text": span.text,
            "translation": None,
            "translationStale": False,
            "translationEdited": False,
        }
        for index, span in enumerate(spans)
    ]


def _silent(segment: dict, silences: Sequence[tuple[float, float]]) -> bool:
    length = segment["end"] - segment["start"]
    if length <= 0:
        return False
    hushed = sum(max(0.0, min(e, segment["end"]) - max(s, segment["start"])) for s, e in silences)
    return hushed >= _SILENT_SHARE * length


def _split(text: str, start: float, end: float, rules: LineRules) -> list[Span]:
    """Pack clauses into lines that fit both limits; time each by its share of characters."""
    units = [u.strip() for u in _BREAK.split(text) if u.strip()]
    pieces: list[str] = []
    for unit in units:
        pieces.extend(_cut(unit, rules) if len(unit) > rules.limit else [unit])
    seconds = (end - start) / sum(len(p) for p in pieces)
    # A clause that would outlast a Cue is broken into words so no speech is clipped.
    pieces = [w for p in pieces for w in (rules.words(p) if len(p) * seconds > _MAX_SECONDS else [p]) if w]
    seconds = (end - start) / sum(len(p) for p in pieces)
    lines: list[str] = []
    for piece in pieces:
        if lines:
            joined = lines[-1] + rules.joiner + piece
            if len(joined) <= rules.limit and (len(joined) - len(rules.joiner)) * seconds <= _MAX_SECONDS:
                lines[-1] = joined
                continue
        lines.append(piece)
    seconds = (end - start) / sum(len(line) for line in lines)
    spans, done = [], 0
    for line in lines:
        begin = start + seconds * done
        done += len(line)
        spans.append(Span(begin, start + seconds * done, line))
    spans[-1] = spans[-1]._replace(end=end)
    return spans


def _cut(unit: str, rules: LineRules) -> list[str]:
    """A clause too long for one line: break between words, or mid-word as a last resort."""
    lines: list[str] = []
    for word in rules.words(unit):
        while len(word) > rules.limit:
            lines.append(word[: rules.limit])
            word = word[rules.limit :]
        if lines and len(lines[-1] + rules.joiner + word) <= rules.limit:
            lines[-1] += rules.joiner + word
        else:
            lines.append(word)
    return lines


def _merge_short(spans: list[Span], rules: LineRules) -> list[Span]:
    """Fold Cues under a second into a neighbour, else take time from the gap or the next Cue."""

    def fits(a: Span, b: Span) -> bool:
        return (
            b.start - a.end <= _MERGE_GAP
            and len(a.text + rules.joiner + b.text) <= rules.limit
            and b.end - a.start <= _MAX_SECONDS
        )

    def joined(a: Span, b: Span) -> Span:
        return Span(a.start, b.end, a.text + rules.joiner + b.text)

    spans = list(spans)
    result: list[Span] = []
    index = 0
    while index < len(spans):
        span = spans[index]
        following = spans[index + 1] if index + 1 < len(spans) else None
        if span.end - span.start < _SHORT_SECONDS:
            if result and fits(result[-1], span):
                result[-1] = joined(result[-1], span)
                index += 1
                continue
            if following and fits(span, following):
                spans[index + 1] = joined(span, following)
                index += 1
                continue
            wanted = span.start + _SHORT_SECONDS
            if following and following.start < wanted and following.end - wanted >= _SHORT_SECONDS:
                spans[index + 1] = following._replace(start=wanted)
                following = spans[index + 1]
            limit_end = following.start if following else float("inf")
            span = span._replace(end=max(span.end, min(wanted, limit_end)))
            if span.end - span.start < _SHORT_SECONDS and (result or following):
                # Last resort: join the nearer neighbour on an extra line.
                before = span.start - result[-1].end if result else float("inf")
                after = following.start - span.end if following else float("inf")
                if before <= after:
                    last = result[-1]
                    result[-1] = Span(last.start, span.end, last.text + "\n" + span.text)
                else:
                    # `after` is finite only when there is a following Span.
                    assert following is not None
                    spans[index + 1] = Span(span.start, following.end, span.text + "\n" + following.text)
                index += 1
                continue
        result.append(span)
        index += 1
    return result
