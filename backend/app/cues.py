"""Cue shaping: a pure function from ASR segments to Cues."""

import re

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
_SILENT_SHARE = 0.8
_CJK = {"zh", "ja"}
_BREAK = re.compile(r"(?<=[，。！？、；：…])|(?<=[,.!?;:])\s+")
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


def shape(
    segments: list[dict],
    language: str | None,
    first_number: int,
    silences: list[tuple[float, float]] = (),
) -> list[dict]:
    """Readable Cues in time order, never overlapping, numbered from `first_number`.

    Lines fit the language's length limit, Cues last 1-7 s, long segments split at
    punctuation with char-proportional timing, and phantoms in silence are dropped.
    """
    cjk = language in _CJK
    limit = 16 if cjk else 42
    joiner = "" if cjk else " "
    spans: list[list] = []
    previous_end = 0.0
    for segment in sorted(segments, key=lambda s: s["start"]):
        text = " ".join(segment["text"].split())
        if language == "zh":
            text = _to_taiwan.convert(text)
        if not text or _key(text) in _HALLUCINATIONS or _silent(segment, silences):
            continue
        start = max(segment["start"], previous_end)
        end = max(segment["end"], start + _MIN_SECONDS)
        for piece in _split(text, start, end, limit, joiner):
            spans.append(piece)
        previous_end = end
    spans = _merge_short(spans, limit, joiner)
    cues = []
    for index, (start, end, text) in enumerate(spans):
        cues.append(
            {
                "id": f"c_{first_number + index:04d}",
                "start": round(start, 3),
                "end": round(min(end, start + _MAX_SECONDS), 3),
                "text": text,
                "translation": None,
                "translationStale": False,
                "translationEdited": False,
            }
        )
    return cues


def _silent(segment: dict, silences) -> bool:
    length = segment["end"] - segment["start"]
    if length <= 0:
        return False
    hushed = sum(max(0.0, min(e, segment["end"]) - max(s, segment["start"])) for s, e in silences)
    return hushed >= _SILENT_SHARE * length


def _split(text: str, start: float, end: float, limit: int, joiner: str) -> list[list]:
    """Pack clauses into lines that fit both limits; time each by its share of characters."""
    units = [u.strip() for u in _BREAK.split(text) if u.strip()]
    pieces: list[str] = []
    for unit in units:
        pieces.extend(_cut(unit, limit, joiner) if len(unit) > limit else [unit])
    total = sum(len(p) for p in pieces)
    seconds = (end - start) / total
    lines: list[str] = []
    for piece in pieces:
        if lines:
            joined = lines[-1] + joiner + piece
            if len(joined) <= limit and (len(joined) - len(joiner)) * seconds <= _MAX_SECONDS:
                lines[-1] = joined
                continue
        lines.append(piece)
    seconds = (end - start) / sum(len(line) for line in lines)
    spans, done = [], 0
    for line in lines:
        begin = start + seconds * done
        done += len(line)
        spans.append([begin, start + seconds * done, line])
    spans[-1][1] = end
    return spans


def _cut(unit: str, limit: int, joiner: str) -> list[str]:
    """A clause too long for one line: break between words, or mid-word as a last resort."""
    words = unit.split(" ") if joiner else list(unit)
    lines: list[str] = []
    for word in words:
        while len(word) > limit:
            lines.append(word[:limit])
            word = word[limit:]
        if lines and len(lines[-1] + joiner + word) <= limit:
            lines[-1] += joiner + word
        else:
            lines.append(word)
    return lines


def _merge_short(spans: list[list], limit: int, joiner: str) -> list[list]:
    """Fold Cues under a second into a neighbour, else stretch them toward a second."""
    def fits(a: list, b: list) -> bool:
        return (
            b[0] - a[1] <= _MERGE_GAP
            and len(a[2] + joiner + b[2]) <= limit
            and b[1] - a[0] <= _MAX_SECONDS
        )

    result: list[list] = []
    index = 0
    while index < len(spans):
        span = list(spans[index])
        following = spans[index + 1] if index + 1 < len(spans) else None
        if span[1] - span[0] < _SHORT_SECONDS:
            if result and fits(result[-1], span):
                result[-1] = [result[-1][0], span[1], result[-1][2] + joiner + span[2]]
                index += 1
                continue
            if following and fits(span, following):
                spans[index + 1] = [span[0], following[1], span[2] + joiner + following[2]]
                index += 1
                continue
            limit_end = following[0] if following else float("inf")
            span[1] = max(span[1], min(span[0] + _SHORT_SECONDS, limit_end))
        result.append(span)
        index += 1
    return result
