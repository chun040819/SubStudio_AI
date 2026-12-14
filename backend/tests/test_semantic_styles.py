"""Semantic Styles and emphasis intensity (p1-expansion #25)."""

import itertools
from contextlib import closing

import pytest

from app import frames, semantic_styles, semantics, style
from app.projects import ProjectStore
from tests.test_semantics import analyse, reply, span, two_cues

PRESETS = ["shortform", "lecture", "cinema"]
STYLES = ["minimal", "social", "educational", "business", "podcast"]
LEVELS = {"off": 0, "low": 1, "medium": 2, "high": 3}
LONG = "推論速度提升三倍，而且 LoRA 讓訓練更省，結論是值得採用"


def ann(start, end, priority=50, category="term", origin="model"):
    return {"range": {"start": start, "end": end}, "category": category, "priority": priority, "origin": origin}


def emphasis(client, url, **query):
    response = client.get(f"{url}/semantic-style", params=query)
    assert response.status_code == 200, response.text
    return {item["cueId"]: item for item in response.json()["items"]}


def analysed(client, gateway, tmp_path, spans):
    url, (first, second) = two_cues(client, tmp_path)
    gateway.llm_script = [reply(**{first: ("Highlight", 80, spans), second: ("Normal", 0, [])})]
    analyse(client, url)
    return url, first, second


def test_styles_endpoint_lists_semantic_styles_and_intensities(client):
    body = client.get("/api/styles").json()
    assert list(body["semanticStyles"]) == STYLES
    assert body["defaultIntensity"] == "medium" and body["defaultSemanticStyle"] == "minimal"
    assert {k: v["maxSpans"] for k, v in body["intensities"].items()} == LEVELS
    assert {k: v["coverage"] for k, v in body["intensities"].items()} == {"off": 0, "low": 0.15, "medium": 0.3, "high": 0.5}


@pytest.mark.parametrize("preset,semantic_style", list(itertools.product(PRESETS, STYLES)))
def test_all_fifteen_combinations_cap_spans_per_intensity_without_new_model_calls(
    client, gateway, tmp_path, preset, semantic_style
):
    spans = [span("推論速度", "term", 40), span("三倍", "number", 90), span("LoRA", "concept", 30)]
    url, first, second = analysed(client, gateway, tmp_path, spans)
    calls = len(gateway.llm_requests)

    for level, count in LEVELS.items():
        found = emphasis(client, url, preset=preset, semanticStyle=semantic_style, intensity=level)
        assert len(found[first]["spans"]) <= count
        assert found[second]["spans"] == []  # a Normal Cue stays an ordinary caption
    top = client.get(f"{url}/semantic-style", params={"preset": preset, "semanticStyle": semantic_style, "intensity": "high"}).json()
    assert top["preset"] == preset and top["style"] == style.PRESETS[preset]
    assert top["emphasis"] == semantic_styles.SEMANTIC_STYLES[semantic_style]["emphasis"]
    assert len(gateway.llm_requests) == calls  # switching never reaches the provider


def test_default_is_medium_and_lecture_minimal(client, gateway, tmp_path):
    url, first, _ = analysed(client, gateway, tmp_path, [span("三倍", "number", 90)])
    body = client.get(f"{url}/semantic-style").json()
    assert (body["preset"], body["semanticStyle"], body["intensity"]) == ("lecture", "minimal", "medium")


@pytest.mark.parametrize("query", [{"preset": "x"}, {"semanticStyle": "x"}, {"intensity": "x"}])
def test_unknown_choice_is_rejected(client, gateway, tmp_path, query):
    url, _, _ = analysed(client, gateway, tmp_path, [])
    assert client.get(f"{url}/semantic-style", params=query).status_code == 422


def test_off_selects_nothing_but_keeps_manual_marks():
    marks = [ann(0, 2, origin="manual"), ann(4, 6, 90)]
    assert semantic_styles.select(LONG, marks, "social", "off") == [marks[0]]


def test_intensity_limits_automatic_spans_by_count_and_coverage():
    text = "A" * 10 + " " + "B" * 10 + " " + "C" * 10 + " " + "D" * 10  # 40 non-space chars
    marks = [ann(0, 10, 90), ann(11, 21, 80), ann(22, 32, 70), ann(33, 43, 60)]
    counts = {level: len(semantic_styles.select(text, marks, "minimal", level)) for level in LEVELS}
    # low: the first whole term only; medium: 12 chars allowed so 10 fits, 20 does not; high: 20 allowed, 3 spans max
    assert counts == {"off": 0, "low": 1, "medium": 1, "high": 2}


def test_short_cue_and_whole_term_may_exceed_coverage_but_are_never_trimmed():
    marks = [ann(0, 4, 90)]
    chosen = semantic_styles.select("三倍速度", marks, "minimal", "low")  # 100% of a short Cue
    assert chosen == marks and chosen[0]["range"] == {"start": 0, "end": 4}


def test_short_cue_fills_its_span_count_despite_coverage():
    marks = [ann(0, 2, 90), ann(3, 5, 80), ann(6, 8, 70)]
    assert len(semantic_styles.select("三倍 速度 結論", marks, "minimal", "high")) == 3


def test_smaller_span_fills_when_a_larger_one_would_overshoot():
    text = "x" * 40
    marks = [ann(0, 20, 90), ann(20, 24, 80)]  # 20 chars is 50% of 40: over medium's 30%
    marks[1]["range"] = {"start": 20, "end": 24}
    chosen = semantic_styles.select(text, marks, "minimal", "medium")
    assert [a["range"]["start"] for a in chosen] == [0]  # first pick is allowed whole
    assert semantic_styles.select(text, [ann(0, 20, 10), ann(20, 24, 80)], "minimal", "medium")[0]["range"]["start"] == 20


def test_manual_marks_are_outside_limits_and_block_overlapping_automatic_spans():
    marks = [ann(0, 3, 10, origin="manual"), ann(5, 8, 10, origin="manual"), ann(2, 6, 99), ann(10, 12, 50), ann(14, 16, 40)]
    chosen = semantic_styles.select(LONG, marks, "minimal", "medium")
    starts = [a["range"]["start"] for a in chosen]
    assert starts == [0, 5, 10, 14]  # both manual marks stay; overlapping 2-6 dropped; 2 automatic fit


def test_style_favours_its_categories_for_scarce_slots():
    marks = [ann(0, 2, 60, "term"), ann(4, 6, 50, "number")]
    pick = lambda name: semantic_styles.select("x" * 100, marks, name, "low")[0]["category"]
    assert pick("minimal") == "term"
    assert pick("business") == "number"


def test_manual_annotation_survives_through_the_endpoint(client, gateway, settings, tmp_path):
    url, first, _ = analysed(client, gateway, tmp_path, [span("三倍", "number", 90), span("推論速度", "term", 40)])
    store = ProjectStore(settings)
    with closing(semantics._connect(frames.database(store, url.rsplit("/", 1)[1]))) as db:
        db.execute("insert into annotation values ('a_m', ?, 0, 2, 'term', 1, '', 'manual')", (first,))
        db.commit()
    found = emphasis(client, url, intensity="low")[first]["spans"]
    assert [s["origin"] for s in found].count("manual") == 1
    assert len(found) == 2  # the manual mark plus one automatic span
