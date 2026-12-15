"""Local, conservative filler review using verified word boundaries."""

import re

from app import cuesync, timeline

BUILT_INS = ("嗯", "呃", "那個", "那个", "就是", "um", "uh", "erm", "uhm", "you know", "like", "well", "I mean")
CONTEXTUAL = {"那個", "那个", "就是", "you know", "like", "well", "i mean"}
PAUSE = re.compile(r"[,，、。.!！?？;；:：…—]")
ONLY_PAUSE = re.compile(r"[\s,，、。.!！?？;；:：…—]*")


def _pattern(terms: list[str]) -> re.Pattern:
    patterns = []
    for term in sorted(terms, key=len, reverse=True):
        body = r"\s+".join(map(re.escape, term.split()))
        # Use a Latin boundary so mixed-script Cues such as 「這是 um 測試」 work.
        if term[0].isascii() and term[0].isalnum():
            body = r"(?<![a-z0-9_'])" + body
        if term[-1].isascii() and term[-1].isalnum():
            body += r"(?![a-z0-9_'])"
        patterns.append(body)
    return re.compile("|".join(patterns), re.IGNORECASE)


def _detached(text: str, start: int, end: int) -> bool:
    left, right = text[:start].rstrip(), text[end:].lstrip()
    return (not left or bool(PAUSE.fullmatch(left[-1]))) and (not right or bool(PAUSE.fullmatch(right[0])))


def _timing(cue: dict, words: list[cuesync.Word] | None, start: int, end: int) -> tuple[timeline.Interval | None, str | None]:
    if words is None:
        return None, "ALIGNMENT_REQUIRED"
    matched = [word for word in words if word.text_start < end and word.text_end > start]
    if not matched or (matched[0].text_start, matched[-1].text_end) != (start, end):
        return None, "PARTIAL_WORD"
    interval = matched[0].start, matched[-1].end
    if any(not item["flagged"] and item["start"] < end and item["end"] > start
           for item in cue.get("protectedRanges") or []):
        return interval, "PROTECTED_TEXT"
    return interval, None


def detect(cues: list[dict], edl: timeline.Timeline, custom_terms: list[str]) -> list[dict]:
    pattern = _pattern(list(dict.fromkeys(" ".join(term.casefold().split()) for term in (*BUILT_INS, *custom_terms) if term.strip())))
    protected = _pattern(list(CONTEXTUAL))
    cue_ranges = [(cue["id"], timeline.microseconds(cue["start"]), timeline.microseconds(cue["end"])) for cue in cues]
    candidates = []
    for cue in cues:
        text = cue["text"]
        if not list(timeline.subtract((timeline.microseconds(cue["start"]), timeline.microseconds(cue["end"])), edl.cuts)):
            continue
        meaningful = [hit.span() for hit in protected.finditer(text) if not _detached(text, *hit.span())]
        matches = [hit for hit in pattern.finditer(text)
                   if not any(left < hit.end() and right > hit.start() for left, right in meaningful)]
        if not matches:
            continue
        words = cuesync.timed_spans(cue) if isinstance(cue.get("alignment"), dict) else None
        repeats = set()
        for index, (left, right) in enumerate(zip(matches, matches[1:])):
            if left.group().casefold() == right.group().casefold() and ONLY_PAUSE.fullmatch(text[left.end():right.start()]):
                repeats.update((index, index + 1))
        for index, hit in enumerate(matches):
            start, end = hit.span()
            interval, reason = _timing(cue, words, start, end)
            if interval:
                remaining = list(timeline.subtract(interval, edl.cuts))
                if not remaining:
                    continue
                if remaining != [interval] or not 0 <= interval[0] < interval[1] <= edl.source_us:
                    reason = "PARTIAL_WORD"
                elif any(cid != cue["id"] and left < interval[1] and right > interval[0]
                         for cid, left, right in cue_ranges):
                    reason = "OVERLAPPING_CUE"
            candidates.append({
                "id": f"{cue['id']}:{start}:{end}", "cueId": cue["id"], "cueText": text,
                "term": hit.group(), "from": start, "to": end, "repeated": index in repeats, "reason": reason,
                "range": {"startUs": interval[0], "endUs": interval[1]} if interval and not reason else None,
            })
    return candidates
