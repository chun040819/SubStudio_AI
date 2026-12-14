"""Bilingual highlights (p1-expansion #27)."""

import json

from tests.project_api import update_project
from tests.test_job_checkpoints import wait_for_job
from tests.test_semantics import SPEED, analyse, reply, span, two_cues

EN = "Training is three times cheaper with LoRA, and inference speed rises"


def match(term, text, confidence="high", occurrence=0):
    return {"term": term, "text": text, "occurrence": occurrence, "confidence": confidence}


def link_reply(**cues):
    return json.dumps({"items": [{"id": cue_id, "matches": matches} for cue_id, matches in cues.items()]})


def setup(client, gateway, tmp_path):
    url, (first, second) = two_cues(client, tmp_path)
    gateway.llm_script = [reply(**{
        first: ("Highlight", 80, [span("推論速度", "term", 40), span("三倍", "number", 90), span("LoRA", "concept", 30)]),
        second: ("Normal", 0, []),
    })]
    analyse(client, url)
    cues = [{**c, "translation": EN} if c["id"] == first else c for c in client.get(url).json()["cues"]]
    assert update_project(client, url, json={"cues": cues}).status_code == 200
    return url, first, second


def ids(client, url, cue_id):
    return {a["text"]: a["id"] for a in client.get(f"{url}/annotations").json()["items"][0]["annotations"]}


def link(client, url, gateway, first, matches, **params):
    ident = ids(client, url, first)
    gateway.llm_script = [link_reply(**{first: [match(ident[t], *rest) if isinstance(rest, tuple) else match(ident[t], rest) for t, rest in matches.items()]})]
    response = client.post(f"{url}/jobs", json={"type": "linkHighlights", "params": params})
    assert response.status_code == 202, response.text
    return wait_for_job(client, f"/api/jobs/{response.json()['jobId']}", "done")


def style(client, url, **query):
    response = client.get(f"{url}/semantic-style", params=query)
    assert response.status_code == 200, response.text
    return {item["cueId"]: item for item in response.json()["items"]}


def test_reordered_terms_link_and_uncertain_or_missing_ones_are_skipped(client, gateway, tmp_path):
    url, first, _ = setup(client, gateway, tmp_path)
    link(client, url, gateway, first, {
        "推論速度": "inference speed",                      # reordered: comes last in English
        "三倍": "three times",
        "LoRA": ("LoRA", "low"),                          # uncertain: dropped
    })
    item = style(client, url, highlight="bilingual", intensity="high")[first]
    assert [s["text"] for s in item["spans"]] == ["推論速度", "三倍", "LoRA"]
    texts = {s["text"]: (s["range"]["start"], s["range"]["end"]) for s in item["translationSpans"]}
    assert set(texts) == {"inference speed", "three times"}
    assert texts["three times"][0] < texts["inference speed"][0]
    assert all(EN[a:b] == t for t, (a, b) in texts.items())
    assert item["translationValidity"]["status"] == "valid"


def test_unverifiable_matches_are_dropped(client, gateway, tmp_path):
    url, first, _ = setup(client, gateway, tmp_path)
    link(client, url, gateway, first, {"三倍": "thrice", "推論速度": None})
    assert style(client, url, highlight="translation")[first]["translationSpans"] == []


def test_display_mode_picks_rows_without_new_model_calls(client, gateway, tmp_path):
    url, first, _ = setup(client, gateway, tmp_path)
    link(client, url, gateway, first, {"三倍": "three times"})
    calls = len(gateway.llm_requests)
    original = style(client, url, highlight="original")[first]
    assert original["spans"] and "translationSpans" not in original
    translated = style(client, url, highlight="translation")[first]
    assert translated["spans"] == [] and [s["text"] for s in translated["translationSpans"]] == ["three times"]
    assert style(client, url, highlight="bilingual")[first]["spans"]
    # Default follows the saved Display Mode.
    assert update_project(client, url, json={"displayMode": "bilingual"}).status_code == 200
    assert "translationSpans" in style(client, url)[first]
    assert len(gateway.llm_requests) == calls


def test_independent_marks_apply_own_limits_while_linked_follow_the_originals(client, gateway, tmp_path):
    url, first, _ = setup(client, gateway, tmp_path)
    link(client, url, gateway, first, {"推論速度": "inference speed", "三倍": "three times", "LoRA": "LoRA"})
    linked = style(client, url, highlight="bilingual", intensity="low")[first]
    assert [s["text"] for s in linked["spans"]] == ["三倍"]
    assert [s["text"] for s in linked["translationSpans"]] == ["three times"]
    both = style(client, url, highlight="bilingual", intensity="medium", linked="false")[first]
    assert 1 <= len(both["translationSpans"]) <= 2


def test_editing_a_translation_makes_its_marks_stale_but_keeps_original_marks(client, gateway, tmp_path):
    url, first, _ = setup(client, gateway, tmp_path)
    link(client, url, gateway, first, {"三倍": "three times"})
    cues = [{**c, "translation": "Triple the speed"} if c["id"] == first else c for c in client.get(url).json()["cues"]]
    assert update_project(client, url, json={"cues": cues}).status_code == 200
    item = style(client, url, highlight="bilingual")[first]
    assert item["translationSpans"] == [] and item["translationValidity"]["status"] == "stale"
    assert [s["text"] for s in item["spans"]] == ["推論速度", "三倍"]  # reading order; the originals stay


def test_cached_links_cost_no_second_model_call_and_force_reruns(client, gateway, tmp_path):
    url, first, _ = setup(client, gateway, tmp_path)
    link(client, url, gateway, first, {"三倍": "three times"})
    calls = len(gateway.llm_requests)
    link(client, url, gateway, first, {"三倍": "three times"})
    assert len(gateway.llm_requests) == calls
    link(client, url, gateway, first, {"三倍": "three times"}, force=True)
    assert len(gateway.llm_requests) == calls + 1


def test_unknown_highlight_and_cue_are_rejected(client, gateway, tmp_path):
    url, first, _ = setup(client, gateway, tmp_path)
    assert client.get(f"{url}/semantic-style", params={"highlight": "x"}).status_code == 422
    response = client.post(f"{url}/jobs", json={"type": "linkHighlights", "params": {"cueIds": ["nope"]}})
    assert response.status_code == 422


def test_reanalysis_that_moves_marks_makes_links_stale(client, gateway, tmp_path):
    url, first, second = setup(client, gateway, tmp_path)
    link(client, url, gateway, first, {"三倍": "three times"})
    gateway.llm_script = [reply(**{first: ("Highlight", 80, [span("三倍", "number", 90)]), second: ("Normal", 0, [])})]
    analyse(client, url, force=True)
    item = style(client, url, highlight="bilingual")[first]
    assert item["translationSpans"] == [] and item["translationValidity"]["status"] == "stale"
