"""Local, conservative filler review using verified word boundaries."""

import regex

from app import cuesync, timeline

BUILT_INS = ("嗯", "呃", "那個", "那个", "就是", "um", "uh", "erm", "uhm", "you know", "like", "well", "I mean")
CONTEXTUAL = {"那個", "那个", "就是", "you know", "like", "well", "i mean"}
PAUSE = regex.compile(r"[,，、。.!！?？;；:：…—]")
ONLY_PAUSE = regex.compile(r"[\s,，、。.!！?？;；:：…—]*")


def _pattern(terms: list[str]) -> regex.Pattern:
    patterns = []
    for term in sorted(terms, key=lambda term: (-len(term), term)):
        body = r"\s+".join(map(regex.escape, term.split()))
        # Use a Latin boundary so mixed-script Cues such as 「這是 um 測試」 work.
        if term[0].isascii() and term[0].isalnum():
            body = r"(?<![\p{Latin}\p{N}_'’])" + body
        if term[-1].isascii() and term[-1].isalnum():
            body += r"(?![\p{Latin}\p{N}_'’])"
        patterns.append(body)
    return regex.compile("|".join(patterns), regex.IGNORECASE)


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
        boundaries = {0, *(cluster.end() for cluster in regex.finditer(r"\X", text))}
        matches = [hit for hit in pattern.finditer(text) if hit.start() in boundaries and hit.end() in boundaries]
        if not matches:
            continue
        words = cuesync.timed_spans(cue) if isinstance(cue.get("alignment"), dict) else None
        repeats = set()
        for index, (left, right) in enumerate(zip(matches, matches[1:])):
            if left.group().casefold() == right.group().casefold() and ONLY_PAUSE.fullmatch(text[left.end():right.start()]):
                repeats.update((index, index + 1))
        for index, hit in enumerate(matches):
            start, end = hit.span()
            contextual = " ".join(hit.group().casefold().split()) in CONTEXTUAL
            if (index not in repeats or not contextual) and any(left < end and right > start for left, right in meaningful):
                continue
            interval, reason = _timing(cue, words, start, end)
            if contextual:
                reason = "CONTEXT_REQUIRED"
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


def select(candidates: list[dict], ids: list[str]) -> tuple[list[timeline.Interval], dict[str, str]]:
    by_id = {item["id"]: item for item in candidates if item["range"] is not None}
    if not set(ids) <= by_id.keys():
        raise timeline.InvalidTimeline("One or more selected fillers cannot be cut safely")
    chosen = [by_id[key] for key in sorted(set(ids))]
    ranges = timeline.merge([(item["range"]["startUs"], item["range"]["endUs"]) for item in chosen])
    return ranges, {item["id"]: item["cueText"] for item in chosen}


def needs_review(ranges: list[timeline.Interval], entries: list[dict], warnings: list[str]) -> bool:
    return "WORD_BOUNDARY" in warnings or any(
        entry["review"] and any(
            start < entry["source"]["endUs"] and end > entry["source"]["startUs"] for start, end in ranges
        ) for entry in entries
    )
