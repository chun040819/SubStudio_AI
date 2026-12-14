"""Ranked semantic annotations (p1-expansion #23)."""

import json

from app import semantics
from app.gateway import GatewayError
from tests.project_api import update_project
from tests.test_frames import project_with_slides  # noqa: F401
from tests.test_job_checkpoints import wait_for_job

SPEED = "推論速度提升三倍，而且 LoRA 讓 LoRA 更省"


def reply(**cues):
    """An LLM reply per Cue id: {cue_id: (role, priority, [span dicts])}."""
    return json.dumps({"items": [
        {"id": cue_id, "role": role, "priority": priority, "spans": spans}
        for cue_id, (role, priority, spans) in cues.items()
    ]})


def span(text, category="term", priority=50, reason="because", **extra):
    return {"text": text, "category": category, "priority": priority, "reason": reason, **extra}


def analyse(client, url, **params):
    response = client.post(f"{url}/jobs", json={"type": "semantics", "params": params})
    assert response.status_code == 202, response.text
    return wait_for_job(client, f"/api/jobs/{response.json()['jobId']}", "done")


def annotations(client, url):
    response = client.get(f"{url}/annotations")
    assert response.status_code == 200, response.text
    return {item["cueId"]: item for item in response.json()["items"]}


def two_cues(client, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[(1, 3, SPEED), (4, 6, "好的，我們繼續")])
    return url, [cue["id"] for cue in client.get(url).json()["cues"]]


def test_number_outranks_term_normal_cue_has_zero_marks_and_text_is_untouched(client, gateway, tmp_path):
    url, (first, second) = two_cues(client, tmp_path)
    before = client.get(url).json()["cues"]
    gateway.llm_script = [reply(**{
        first: ("Highlight", 80, [
            span("推論速度", "term", 40, "the topic"),
            span("三倍", "number", 90, "the decisive figure"),
            span("LoRA", "concept", 30, "second one", occurrence=1),
        ]),
        second: ("Normal", 0, []),
    })]

    analyse(client, url)
    found = annotations(client, url)

    top = found[first]
    assert (top["role"], top["priority"]) == ("Highlight", 80)
    assert [(a["text"], a["rank"], a["category"]) for a in top["annotations"]] == [
        ("三倍", 1, "number"), ("推論速度", 2, "term"), ("LoRA", 3, "concept"),
    ]
    assert top["annotations"][0]["reason"] == "the decisive figure"
    lora = top["annotations"][2]["range"]
    assert lora["start"] == SPEED.rfind("LoRA")  # the second occurrence, not the first
    assert found[second]["role"] == "Normal" and found[second]["annotations"] == []
    assert client.get(url).json()["cues"] == before  # text identity: analysis never edits a Cue
    assert found[first]["validity"]["status"] == "valid"


def test_cached_results_cost_no_second_model_call_until_a_dependency_changes(client, gateway, tmp_path):
    url, (first, second) = two_cues(client, tmp_path)
    gateway.llm_script = [reply(**{first: ("Normal", 0, [span("三倍", "number")]), second: ("Normal", 0, [])})]
    analyse(client, url)
    calls = len(gateway.llm_requests)

    analyse(client, url)  # nothing changed
    assert len(gateway.llm_requests) == calls
    assert annotations(client, url)[first]["annotations"][0]["text"] == "三倍"

    project = client.get(url)
    edited = [{**c, "text": c["text"] + "！"} if c["id"] == second else c for c in project.json()["cues"]]
    assert update_project(client, url, json={"cues": edited}).status_code == 200
    stale = annotations(client, url)
    assert stale[second]["validity"]["status"] == "stale" and stale[second]["annotations"] == []

    gateway.llm_script = [reply(**{first: ("Normal", 0, []), second: ("Normal", 0, [])})]
    analyse(client, url, cueIds=[second])
    assert [item["id"] for item in gateway.llm_requests[-1]["items"]] == [second]
    assert annotations(client, url)[second]["validity"]["status"] == "valid"


def test_failure_keeps_plain_captions_and_reports_the_error(client, gateway, tmp_path):
    url, _ = two_cues(client, tmp_path)
    before = client.get(url).json()["cues"]
    gateway.llm_script = [GatewayError("The AI service is unavailable")]

    response = client.post(f"{url}/jobs", json={"type": "semantics", "params": {}})
    job = wait_for_job(client, f"/api/jobs/{response.json()['jobId']}", "failed")

    assert "unavailable" in job["error"]
    assert annotations(client, url) == {}
    assert client.get(url).json()["cues"] == before


def test_unknown_cue_is_rejected(client, gateway, tmp_path):
    url, _ = two_cues(client, tmp_path)
    response = client.post(f"{url}/jobs", json={"type": "semantics", "params": {"cueIds": ["nope"]}})
    assert response.status_code == 422


def test_validation_drops_inexact_split_overlapping_and_malformed_spans():
    text = "éclair 👨‍👩‍👧 LoRA 三倍"
    kept = semantics.validate(text, [
        span("e"),                       # splits a combining sequence
        span("👨"),                      # splits a ZWJ emoji
        span("lora"),                    # not an exact occurrence
        span("LoRA", occurrence=1),      # there is only one
        span("LoRA", category="mystery"),
        span("LoRA", priority=0),
        span("LoRA", priority=True),
        span("三倍", "number", 90),
        span("三", "number", 10),        # overlaps the higher-ranked 三倍
        span("👨‍👩‍👧", "entity", 20),
        span("éclair", "term", 70),
        "junk",
    ])
    assert [text[s["start"] : s["end"]] for s in kept] == ["三倍", "éclair", "👨‍👩‍👧"]


def test_parse_reply_skips_malformed_roles_and_ignores_foreign_or_repeated_ids():
    parsed = semantics.parse_reply(
        json.dumps({"items": [
            {"id": "a", "role": "Villain", "priority": 5, "spans": []},
            {"id": "c", "role": "Normal", "priority": 999},
            {"id": "b", "role": "Conclusion", "priority": 70, "spans": [span("結論")]},
            {"id": "b", "role": "Normal"},
            {"id": "zzz", "role": "Highlight"},
        ]}),
        {"a": "x", "b": "結論是三倍", "c": "y"},
    )
    assert "a" not in parsed and "c" not in parsed  # malformed: unanswered, never cached as plain
    assert parsed["b"]["role"] == "Conclusion" and len(parsed["b"]["spans"]) == 1 and "zzz" not in parsed
    assert semantics.parse_reply("not json", {"a": "x"}) == {}


def test_reading_and_restyling_make_no_model_call(client, gateway, tmp_path):
    url, (first, second) = two_cues(client, tmp_path)
    gateway.llm_script = [reply(**{first: ("Normal", 0, [span("三倍", "number")]), second: ("Normal", 0, [])})]
    analyse(client, url)
    calls = len(gateway.llm_requests)

    annotations(client, url)
    style = {**client.get(url).json()["style"], "bold": True}
    assert update_project(client, url, json={"style": style}).status_code == 200
    assert len(gateway.llm_requests) == calls
    assert annotations(client, url)[first]["validity"]["status"] == "valid"
