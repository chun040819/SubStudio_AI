"""Controlled word-level effects (p1-expansion #28)."""

import pytest

from app import alignment, effects
from tests.test_semantics import SPEED, analyse, reply, span, two_cues

WORDS = ["推論速度", "提升", "三倍", "而且", "LoRA", "讓", "LoRA", "更省"]
SPANS = [span("推論速度", "term", 40), span("三倍", "number", 90)]


def words(times=None):
    """Even 0.25 s words across the 2 s Cue; `times` overrides (start, end) per word."""
    return [
        {"word": text, "start": (times or {}).get(i, (i * 0.25, i * 0.25 + 0.25))[0],
         "end": (times or {}).get(i, (i * 0.25, i * 0.25 + 0.25))[1], "confidence": 0.9}
        for i, text in enumerate(WORDS)
    ]


def prepare(client, gateway, tmp_path, aligned=None):
    url, (first, second) = two_cues(client, tmp_path)
    gateway.llm_script = [reply(**{first: ("Highlight", 80, SPANS), second: ("Normal", 0, [])})]
    analyse(client, url)
    if aligned is not None:
        gateway.align_reply = {"words": aligned}
        project = client.get(url)
        result = client.post(f"{url}/cues/{first}/alignment", headers={"If-Match": project.headers["ETag"]}, json={})
        assert result.status_code == 200, result.text
    return url, first


def plan(client, url, **query):
    response = client.get(f"{url}/effects", params={"intensity": "high", **query})
    assert response.status_code == 200, response.text
    return response.json()


def spans_of(body, cue):
    return next(item for item in body["items"] if item["cueId"] == cue)["spans"]


def test_styles_lists_the_five_effects(client):
    body = client.get("/api/styles").json()
    assert list(body["effects"]) == ["none", "fade", "pop", "colorReveal", "karaoke"]
    assert body["effects"]["karaoke"]["speechDriven"] and not body["effects"]["fade"]["speechDriven"]


@pytest.mark.parametrize("effect", ["none", "fade", "pop"])
def test_motion_only_effects_need_no_alignment(client, gateway, tmp_path, effect):
    url, first = prepare(client, gateway, tmp_path)
    found = spans_of(plan(client, url, effect=effect), first)
    assert [s["effect"] for s in found] == [effect, effect]
    assert not any(s["fallback"] for s in found)


@pytest.mark.parametrize("effect", ["colorReveal", "karaoke"])
def test_speech_driven_effects_follow_aligned_words(client, gateway, tmp_path, effect):
    url, first = prepare(client, gateway, tmp_path, words())
    found = spans_of(plan(client, url, effect=effect), first)
    assert [s["effect"] for s in found] == [effect, effect] and not any(s["fallback"] for s in found)
    assert [s["text"] for s in found] == ["推論速度", "三倍"]
    assert (found[0]["timing"]["start"], found[0]["timing"]["end"]) == (1.0, 1.25)
    assert (found[1]["timing"]["start"], found[1]["timing"]["end"]) == (1.5, 1.75)


@pytest.mark.parametrize("effect", ["colorReveal", "karaoke"])
def test_without_reliable_alignment_the_spans_stay_static(client, gateway, tmp_path, effect):
    never = prepare(client, gateway, tmp_path)
    found = spans_of(plan(client, never[0], effect=effect), never[1])
    assert [(s["effect"], s["fallback"]) for s in found] == [("none", True)] * 2
    assert "Not aligned" in found[0]["reason"] and "timing" not in found[0]


def test_unreliable_alignment_falls_back_to_static(client, gateway, tmp_path):
    bad = words({0: (0.0, 0.0)})  # zero-length interval is rejected, leaving a fallback alignment
    url, first = prepare(client, gateway, tmp_path, bad)
    found = spans_of(plan(client, url, effect="karaoke"), first)
    assert all(s["effect"] == "none" and s["fallback"] for s in found)


def test_invalid_stored_timing_is_not_trusted(client, gateway, tmp_path):
    cue = {"start": 1.0, "end": 3.0, "text": "推論速度提升"}
    word = lambda start, end: {"from": 0, "to": 4, "start": start, "end": end}
    for bad in [word(float("nan"), 2.0), word(2.0, 1.5), word(0.2, 1.1), word(1.0, 9.0), {"from": 0, "to": 4}]:
        state = {"fineCuts": True, "words": [bad]}
        timing, why = effects.span_timing(cue, state, 0, 4)
        assert timing is None and "Invalid" in why, bad
    assert effects.span_timing(cue, {"fineCuts": True, "words": [word(1.0, 1.5)]}, 5, 8)[0] is None


def test_seeking_across_words_is_stateless_in_both_directions(client, gateway, tmp_path):
    url, first = prepare(client, gateway, tmp_path, words())
    reveal = lambda at, **q: spans_of(plan(client, url, effect="colorReveal", at=at, **q), first)[0]["progress"]["revealed"]
    # first span covers 1.0-1.25 s
    seen = [reveal(at) for at in (0.5, 1.125, 3.0, 1.0625, 0.0)]
    assert seen == [0.0, pytest.approx(0.5), 1.0, pytest.approx(0.25), 0.0]
    karaoke = spans_of(plan(client, url, effect="karaoke", at=1.6), first)
    assert [w["progress"] for w in karaoke[0]["progress"]["words"]] == [1.0]  # 推論速度 already sung
    assert [w["progress"] for w in karaoke[1]["progress"]["words"]] == [pytest.approx(0.4)]  # 三倍 mid-word


def test_disabling_animation_keeps_text_and_spans_unchanged(client, gateway, tmp_path):
    url, first = prepare(client, gateway, tmp_path, words())
    on = spans_of(plan(client, url, effect="karaoke"), first)
    off_body = plan(client, url, effect="karaoke", animate="false")
    off = spans_of(off_body, first)
    assert off_body["animated"] is False
    assert [(s["range"], s["text"]) for s in off] == [(s["range"], s["text"]) for s in on]
    assert all(s["effect"] == "none" and not s["fallback"] and "timing" not in s for s in off)
    cues = client.get(url).json()["cues"]
    assert cues[0]["text"] == SPEED  # nothing about the Cue changed


@pytest.mark.parametrize("query", [{"css": ".x{color:red}"}, {"ass": "{\\k20}"}, {"keyframes": "x"}, {"effect": "spin"}])
def test_generated_css_ass_and_unknown_effects_are_rejected(client, gateway, tmp_path, query):
    url, _ = prepare(client, gateway, tmp_path)
    assert client.get(f"{url}/effects", params=query).status_code == 422


def test_model_supplied_render_code_never_reaches_the_plan(client, gateway, tmp_path):
    url, (first, second) = two_cues(client, tmp_path)
    hostile = span("三倍", "number", 90, css="*{display:none}", ass="{\\pos(0,0)}")
    gateway.llm_script = [reply(**{first: ("Highlight", 80, [hostile]), second: ("Normal", 0, [])})]
    analyse(client, url)
    found = spans_of(plan(client, url, effect="pop"), first)
    assert set(found[0]) <= {"range", "text", "category", "origin", "effect", "requested", "fallback"}
    assert "display:none" not in str(found) and "pos(0,0)" not in str(found)


def test_switching_effects_makes_no_provider_calls(client, gateway, tmp_path):
    url, first = prepare(client, gateway, tmp_path, words())
    calls = len(gateway.llm_requests)
    for effect in effects.EFFECTS:
        plan(client, url, effect=effect)
    assert len(gateway.llm_requests) == calls


def test_overlapping_stored_words_are_not_trusted():
    cue = {"start": 1.0, "end": 3.0, "text": "推論速度提升"}
    state = {"fineCuts": True, "words": [
        {"from": 0, "to": 4, "start": 1.0, "end": 2.0}, {"from": 4, "to": 6, "start": 1.2, "end": 2.5},
    ]}
    timing, why = effects.span_timing(cue, state, 0, 6)
    assert timing is None and "Invalid" in why


def test_words_must_cover_the_whole_span():
    cue = {"start": 1.0, "end": 3.0, "text": "推論速度，提升"}
    first = {"from": 0, "to": 4, "start": 1.0, "end": 1.5}
    assert effects.span_timing(cue, {"fineCuts": True, "words": [first]}, 0, 7)[0] is None  # 提升 unaligned
    second = {"from": 5, "to": 7, "start": 1.5, "end": 2.0}
    timing, _ = effects.span_timing(cue, {"fineCuts": True, "words": [first, second]}, 0, 7)  # gap is punctuation
    assert timing is not None
    assert (timing["start"], timing["end"], len(timing["words"])) == (1.0, 2.0, 2)


def test_multi_word_karaoke_span_advances_word_by_word(client, gateway, tmp_path):
    url, (first, second) = two_cues(client, tmp_path)
    gateway.llm_script = [reply(**{first: ("Highlight", 80, [span("推論速度提升三倍", "term", 90)]), second: ("Normal", 0, [])})]
    analyse(client, url)
    gateway.align_reply = {"words": words()}
    project = client.get(url)
    assert client.post(f"{url}/cues/{first}/alignment", headers={"If-Match": project.headers["ETag"]}, json={}).status_code == 200
    got = spans_of(plan(client, url, effect="karaoke", at=1.6), first)[0]
    assert [w["progress"] for w in got["progress"]["words"]] == [1.0, 1.0, pytest.approx(0.4)]
    assert plan(client, url, effect="karaoke", at=1.1)["items"][0]["spans"][0]["progress"]["words"][1]["progress"] == 0.0


def test_animation_off_with_none_effect_is_not_reported_as_a_reason(client, gateway, tmp_path):
    url, first = prepare(client, gateway, tmp_path)
    found = spans_of(plan(client, url, effect="none", animate="false"), first)
    assert all("reason" not in s and not s["fallback"] for s in found)
