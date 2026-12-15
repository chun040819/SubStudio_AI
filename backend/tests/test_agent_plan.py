"""Plan and commit a compound video edit (p1-expansion #37)."""

import json

import pytest

from app import agent_plan, assistant, pauses
from app.gateway import GatewayError
from tests.media_fixtures import tones
from tests.project_api import set_ai_grant, update_project
from tests.test_assistant import chat, project, say
from tests.test_projects import upload

PARTS = ((2, 0.8), (3, 0), (2, 0.8))  # a 3 s pause between two stretches of speech
CUES = [(0, 2, "先介紹 LoRA 微調"), (2.6, 4.4, "安靜"), (5, 7, "LoRA 讓成本降低")]
PLAN = [
    {"id": "cut", "tool": "find_pauses", "args": {}},
    {"id": "en", "tool": "translate_cues", "args": {"target": "en"}, "dependsOn": ["cut"]},
    {"id": "mark", "tool": "highlight_terms", "args": {"terms": ["LoRA"], "color": "#FFD400"}, "dependsOn": ["en"]},
]


def setup(client, tmp_path, parts=PARTS, cues=CUES, name="p"):
    url = f"/api/projects/{upload(client, tones(tmp_path / f'{name}.mp4', *parts)).json()['id']}"
    assert update_project(client, url, json={"cues": [{"start": a, "end": b, "text": t} for a, b, t in cues]}).status_code == 200
    set_ai_grant(client, f"{url}/ai", "translation", "subtitleText")
    return url, chat(client, url)


def stage(client, url, conversation, steps=PLAN, **fields):
    body = {"revisionId": project(client, url)["revisionId"], "scope": {"all": True}, "request": "compound", "steps": steps, **fields}
    return client.post(f"{conversation}/plans", json=body)


def act(client, conversation, plan, action, **fields):
    return client.post(f"{conversation}/plans/{plan['planId']}/actions",
                       json={"do": {"action": action, "expectedVersion": plan["version"], **fields}})


def planned(reply):
    assert reply.status_code in (200, 201), reply.text
    return reply.json()


@pytest.fixture(autouse=True)
def english(gateway, monkeypatch):
    """The fake model translates by prefixing the target; the plan does not send one, so say it here."""
    real = gateway.complete_json

    def complete(system, user, before_request, data=()):
        reply = real(system, user, before_request, data)
        try:
            items = json.loads(reply)["items"]
        except (ValueError, KeyError):
            return reply
        return json.dumps({"items": [{**item, "text": f"en:{item['text']}"} for item in items]})

    monkeypatch.setattr(gateway, "complete_json", complete)


@pytest.fixture
def detections(monkeypatch):
    """Counts how often the audio is analysed."""
    calls = []
    real = pauses.detect

    def counted(*args, **kwargs):
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(pauses, "detect", counted)
    return calls


def test_a_compound_plan_is_staged_reviewed_then_committed_and_undone_once(client, tmp_path):
    url, conversation = setup(client, tmp_path)
    before = project(client, url)

    plan = planned(stage(client, url, conversation))

    assert plan["status"] == "ready" and not plan["blockers"]
    assert [step["id"] for step in plan["steps"]] == ["cut", "en", "mark"]
    assert [step["state"] for step in plan["steps"]] == ["done"] * 3
    [card] = plan["cuts"]["cards"]
    assert card["kind"] == "pause" and card["selected"] and 2_400_000 < card["durationUs"] < 2_600_000
    assert plan["cuts"]["afterDurationUs"] == plan["cuts"]["beforeDurationUs"] - card["durationUs"]
    changed = {change["cueId"]: change for change in plan["changes"]}
    first, silent, last = before["cues"]
    assert silent["id"] not in changed  # the Cue inside the pause is cut away, so it is not translated
    assert changed[first["id"]]["after"]["translation"] == "en:先介紹 LoRA 微調"
    assert changed[last["id"]]["after"]["highlights"]
    assert project(client, url) == before  # nothing is written while the plan is reviewed

    committed = act(client, conversation, plan, "commit", digest=plan["digest"])
    assert committed.status_code == 200, committed.text
    after = project(client, url)
    assert after["revisionId"] != before["revisionId"] and after["targetLang"] == "en"
    assert after["cutIntervals"] and after["cues"][0]["translation"] == "en:先介紹 LoRA 微調"
    assert after["cues"][1].get("translation") is None
    assert committed.json()["plan"]["status"] == "committed"
    assert act(client, conversation, plan, "commit", digest=plan["digest"]).json()["receipt"]["id"] == committed.json()["receipt"]["id"]
    assert project(client, url)["revisionId"] == after["revisionId"]  # a replay edits nothing again

    undone = client.post(f"{url}/history/undo", headers={"If-Match": f'"{after["revisionId"]}"'})
    assert undone.status_code == 200
    restored = project(client, url)
    assert restored["cues"] == before["cues"] and restored.get("cutIntervals") == before.get("cutIntervals")
    assert restored.get("targetLang") == before.get("targetLang") and restored["canRedo"]


def test_deselecting_a_cut_recomputes_only_the_steps_that_depend_on_the_survivors(client, tmp_path, gateway, detections):
    url, conversation = setup(client, tmp_path)
    plan = planned(stage(client, url, conversation))
    assert len(gateway.llm_requests) == 1 and len(detections) == 1

    plan = planned(act(client, conversation, plan, "select", cutIds=[]))

    assert plan["cuts"]["selectedIds"] == [] and plan["cuts"]["afterDurationUs"] == plan["cuts"]["beforeDurationUs"]
    assert len(detections) == 1  # the audio is not analysed again
    assert len(gateway.llm_requests) == 2  # the Cue inside the pause now survives and needs a Translation
    ids = {change["cueId"] for change in plan["changes"]}
    assert project(client, url)["cues"][1]["id"] in ids
    plan = planned(act(client, conversation, plan, "select", cutIds=[card["id"] for card in plan["cuts"]["cards"]]))
    assert len(detections) == 1 and len(gateway.llm_requests) == 3 and plan["cuts"]["selectedIds"]
    stale = act(client, conversation, {**plan, "version": 1}, "select", cutIds=[])
    assert stale.status_code == 409
    assert act(client, conversation, plan, "select", cutIds=["nope"]).status_code == 422


def test_a_failed_translation_stages_nothing_and_retries_without_repeating_the_analysis(client, tmp_path, gateway, detections):
    url, conversation = setup(client, tmp_path)
    before = project(client, url)
    gateway.llm_script = [GatewayError("The translation model is down")]

    plan = planned(stage(client, url, conversation))

    assert plan["status"] == "failed"
    cut, en, mark = plan["steps"]
    assert (cut["state"], en["state"], mark["state"]) == ("done", "failed", "pending")
    assert en["error"]["code"] == "AI_REQUEST_FAILED" and "model is down" in en["error"]["message"]
    assert mark["blockedBy"] == "en"
    assert plan["digest"] is None and "INCOMPLETE" in plan["blockers"]
    assert project(client, url) == before
    assert act(client, conversation, plan, "commit", digest="sha256:x").status_code == 409

    retried = planned(act(client, conversation, plan, "retry"))

    assert retried["status"] == "ready" and len(detections) == 1
    assert retried["version"] == plan["version"] + 1 and retried["steps"][1]["attempts"] == 2
    committed = act(client, conversation, retried, "commit", digest=retried["digest"])
    assert committed.status_code == 200, committed.text
    after = project(client, url)
    assert after["cutIntervals"] and after["cues"][0]["translation"] == "en:先介紹 LoRA 微調"
    client.post(f"{url}/history/undo", headers={"If-Match": f'"{after["revisionId"]}"'})
    assert project(client, url)["cues"] == before["cues"] and project(client, url).get("cutIntervals") == before.get("cutIntervals")


def test_the_failed_step_can_be_removed_then_the_rest_is_revalidated(client, tmp_path, gateway):
    url, conversation = setup(client, tmp_path)
    gateway.llm_script = [GatewayError("The translation model is down")]
    plan = planned(stage(client, url, conversation))

    revised = planned(act(client, conversation, plan, "removeStep", stepId="en"))

    assert revised["status"] == "ready" and [step["id"] for step in revised["steps"]] == ["cut", "mark"]
    assert revised["steps"][1]["dependsOn"] == []
    assert all(change["after"].get("translation") is None for change in revised["changes"])
    assert revised["changes"] and revised["cuts"]["cards"]
    assert act(client, conversation, revised, "removeStep", stepId="ghost").status_code == 422


def test_discarding_commits_nothing_and_closes_the_plan(client, tmp_path):
    url, conversation = setup(client, tmp_path)
    before = project(client, url)
    plan = planned(stage(client, url, conversation))

    discarded = planned(act(client, conversation, plan, "discard"))

    assert discarded["status"] == "discarded" and project(client, url) == before
    assert act(client, conversation, discarded, "commit", digest=plan["digest"]).status_code == 409
    assert client.get(f"{conversation}/plans/{plan['planId']}").json()["status"] == "discarded"


def test_a_changed_revision_rejects_the_old_approval_until_the_plan_is_revalidated(client, tmp_path, gateway, detections):
    url, conversation = setup(client, tmp_path)
    plan = planned(stage(client, url, conversation))
    current = project(client, url)
    edited = [{**cue, "text": "嗯"} if index == 0 else cue for index, cue in enumerate(current["cues"])]
    assert update_project(client, url, json={"cues": [{k: v for k, v in c.items() if k in ("id", "start", "end", "text")} for c in edited]}).status_code == 200

    assert client.get(f"{conversation}/plans/{plan['planId']}").json()["stale"] is True
    assert act(client, conversation, plan, "commit", digest=plan["digest"]).status_code == 412
    assert act(client, conversation, plan, "select", cutIds=[]).status_code == 412

    fresh = planned(act(client, conversation, plan, "revalidate", revisionId=project(client, url)["revisionId"]))

    assert fresh["status"] == "ready" and fresh["digest"] != plan["digest"] and not fresh["stale"]
    assert len(detections) == 1  # a text edit does not repeat silence detection
    assert len(gateway.llm_requests) == 2  # only the edited Cue needs a new Translation
    assert act(client, conversation, plan, "commit", digest=plan["digest"]).status_code == 409
    assert act(client, conversation, fresh, "commit", digest=fresh["digest"]).status_code == 200


def test_an_empty_result_continues_the_independent_steps(client, tmp_path):
    url, conversation = setup(client, tmp_path, parts=((2, 0.8), (0.5, 0), (2, 0.8)), cues=[(0, 2, "LoRA"), (2.5, 4.5, "模型")])

    plan = planned(stage(client, url, conversation))

    assert plan["status"] == "ready" and plan["cuts"]["cards"] == []
    assert plan["steps"][0]["result"] == {"count": 0, "hasAudio": True}
    assert plan["changes"] and plan["blockers"] == []
    done = act(client, conversation, plan, "commit", digest=plan["digest"])
    assert done.status_code == 200 and project(client, url)["cues"][0]["translation"] == "en:LoRA"


def test_a_plan_with_nothing_to_apply_cannot_be_committed(client, tmp_path):
    url, conversation = setup(client, tmp_path, parts=((2, 0.8), (0.5, 0), (2, 0.8)), cues=[(0, 2, "LoRA")])
    plan = planned(stage(client, url, conversation, steps=[PLAN[0]]))

    assert plan["status"] == "ready" and plan["blockers"] == ["NOTHING_TO_APPLY"] and plan["empty"]
    assert act(client, conversation, plan, "commit", digest=plan["digest"]).status_code == 422


def test_unaligned_fillers_are_shown_but_cannot_be_cut(client, tmp_path):
    url, conversation = setup(client, tmp_path, cues=[(0, 2, "嗯 先介紹"), (5, 7, "好的")])

    plan = planned(stage(client, url, conversation, steps=[{"id": "um", "tool": "find_fillers", "args": {}}]))

    [card] = plan["cuts"]["cards"]
    assert card["kind"] == "filler" and card["term"] == "嗯" and not card["selectable"] and not card["selected"]
    assert card["reasons"] == ["ALIGNMENT_REQUIRED"] and plan["blockers"] == ["NOTHING_TO_APPLY"]
    assert act(client, conversation, plan, "select", cutIds=[card["id"]]).status_code == 422


def test_a_turn_pauses_when_the_call_budget_is_used_and_resumes_where_it_stopped(client, tmp_path, monkeypatch, gateway, detections):
    url, conversation = setup(client, tmp_path)
    monkeypatch.setattr(agent_plan, "LIMITS", agent_plan.Limits(calls=2))

    plan = planned(stage(client, url, conversation))

    assert plan["status"] == "paused" and plan["pause"]["reason"] == "CALL_LIMIT" and plan["pause"]["resumable"]
    assert [step["state"] for step in plan["steps"]] == ["done", "done", "pending"] and plan["usage"]["calls"] == 2
    assert plan["limits"] == {"calls": 2, "replans": 3, "retries": 2}
    assert act(client, conversation, plan, "commit", digest="x").status_code == 409

    resumed = planned(act(client, conversation, plan, "resume"))

    assert resumed["status"] == "ready" and resumed["pause"] is None and resumed["usage"]["calls"] == 1
    assert len(detections) == 1 and len(gateway.llm_requests) == 1


def test_transient_errors_are_retried_twice_then_the_plan_pauses_with_its_progress_kept(client, tmp_path, gateway, detections):
    url, conversation = setup(client, tmp_path)
    gateway.llm_script = [GatewayError("busy", retryable=True)] * 3

    plan = planned(stage(client, url, conversation))

    assert plan["status"] == "paused" and plan["pause"]["reason"] == "RETRY_LIMIT"
    assert plan["steps"][0]["state"] == "done" and plan["steps"][1]["attempts"] == 3 and plan["usage"]["retries"] == 2
    assert "busy" in plan["pause"]["message"]

    resumed = planned(act(client, conversation, plan, "resume"))

    assert resumed["status"] == "ready" and len(detections) == 1


def test_one_transient_error_recovers_within_the_turn(client, tmp_path, gateway):
    url, conversation = setup(client, tmp_path)
    gateway.llm_script = [GatewayError("busy", retryable=True)]

    plan = planned(stage(client, url, conversation))

    assert plan["status"] == "ready" and plan["usage"]["retries"] == 1 and plan["steps"][1]["attempts"] == 2


def _planner(monkeypatch, gateway, client, url, replies):
    set_ai_grant(client, f"{url}/ai", "planning", "subtitleText")
    seen = []

    def plan(_system, payload, _check):
        seen.append(json.loads(payload))
        return replies.pop(0) if replies else replies_default

    replies_default = json.dumps({"steps": [{"id": "cut", "tool": "find_pauses", "args": {"pacing": "custom", "thresholdSec": 1, "retainSec": 2}}]})
    monkeypatch.setattr(gateway, "plan_json", plan, raising=False)
    return seen


BAD = [{"id": "cut", "tool": "find_pauses", "args": {"pacing": "custom", "thresholdSec": 1, "retainSec": 2}}]


def test_a_refused_step_is_replanned_and_finished_steps_are_kept(client, tmp_path, monkeypatch, gateway, detections):
    url, conversation = setup(client, tmp_path)
    seen = _planner(monkeypatch, gateway, client, url, [json.dumps({"steps": [
        {"id": "cut2", "tool": "find_pauses", "args": {"pacing": "fast"}},
        {"id": "mark", "tool": "highlight_terms", "args": {"terms": ["LoRA"], "color": "#FFD400"}, "dependsOn": ["cut2"]},
    ]})])

    plan = planned(stage(client, url, conversation, steps=BAD + [PLAN[2] | {"dependsOn": ["cut"]}]))

    assert plan["status"] == "ready" and [step["id"] for step in plan["steps"]] == ["cut2", "mark"]
    assert plan["usage"]["replans"] == 1 and seen[0]["failed"]["error"]["code"] == "INVALID_PACING"
    assert plan["cuts"]["cards"]


def test_replans_stop_after_three_and_the_plan_pauses_with_a_reason(client, tmp_path, monkeypatch, gateway):
    url, conversation = setup(client, tmp_path)
    seen = _planner(monkeypatch, gateway, client, url, [])

    plan = planned(stage(client, url, conversation, steps=BAD))

    assert plan["status"] == "paused" and plan["pause"]["reason"] == "REPLAN_LIMIT"
    assert plan["usage"]["replans"] == 3 and len(seen) == 3


def test_an_invalid_plan_is_rejected_before_anything_runs(client, tmp_path, detections):
    url, conversation = setup(client, tmp_path)
    before = project(client, url)
    cut = {"id": "a", "tool": "find_pauses", "args": {}}
    bad = {
        "unknown": [{"id": "a", "tool": "shell", "args": {"cmd": "rm -rf /"}}],
        "ffmpeg": [{"id": "a", "tool": "ffmpeg", "args": {}}],
        "cycle": [cut | {"dependsOn": ["b"]}, {"id": "b", "tool": "find_fillers", "dependsOn": ["a"]}],
        "missing": [cut | {"dependsOn": ["ghost"]}],
        "self": [cut | {"dependsOn": ["a"]}],
        "twice": [cut, cut],
        "args": [{"id": "a", "tool": "translate_cues", "args": {"target": "xx"}}],
        "extra": [cut | {"args": {"path": "/etc/passwd"}}],
        "pacing": [cut | {"args": {"thresholdSec": 1}}],
    }
    for name, steps in bad.items():
        reply = stage(client, url, conversation, steps=steps)
        assert reply.status_code == 422, (name, reply.text)
    assert stage(client, url, conversation, steps=[cut | {"approved": True}]).status_code == 422
    assert not detections and project(client, url) == before


def test_a_plan_needs_an_explicit_target_and_stays_in_this_project(client, tmp_path):
    url, conversation = setup(client, tmp_path)
    other, _ = setup(client, tmp_path, name="other")
    body = {"revisionId": project(client, url)["revisionId"], "steps": PLAN[:1]}

    assert client.post(f"{conversation}/plans", json=body).status_code == 422
    foreign = project(client, other)["cues"][0]["id"]
    refused = client.post(f"{conversation}/plans", json={**body, "scope": {"cueIds": [foreign + "9"]}})
    assert refused.status_code == 422
    assert client.get(f"{other}/conversations/{conversation.rsplit('/', 1)[1]}/plans/nope").status_code == 404


def test_a_failing_commit_leaves_no_partial_change(client, tmp_path, monkeypatch):
    url, conversation = setup(client, tmp_path)
    before = project(client, url)
    plan = planned(stage(client, url, conversation))
    real = assistant.append_result_row

    def broken(db, conversation_id, **fields):
        if fields["kind"] == "plan":
            raise RuntimeError("disk full")
        return real(db, conversation_id, **fields)

    monkeypatch.setattr(assistant, "append_result_row", broken)
    with pytest.raises(RuntimeError, match="disk full"):
        act(client, conversation, plan, "commit", digest=plan["digest"])
    monkeypatch.undo()

    assert project(client, url) == before
    again = client.get(f"{conversation}/plans/{plan['planId']}").json()
    assert again["status"] == "ready" and again["version"] == plan["version"]
    assert act(client, conversation, again, "commit", digest=again["digest"]).status_code == 200


def test_a_conversation_request_can_become_a_plan_over_a_large_scope(client, tmp_path, monkeypatch, gateway):
    from app import agent

    url, conversation = setup(client, tmp_path)
    set_ai_grant(client, f"{url}/ai", "planning", "subtitleText")
    monkeypatch.setattr(agent, "MAX_RESULTS", 1)
    seen = []

    def plan(_system, payload, _check):
        seen.append(json.loads(payload))
        return json.dumps({"plan": {"steps": PLAN}})

    monkeypatch.setattr(gateway, "plan_json", plan, raising=False)
    reply = say(client, url, conversation, "移除停頓、翻成英文並標出術語", edit=True, scope={"all": True})

    assert reply.status_code == 201, reply.text
    made = reply.json()["plan"]
    assert made["status"] == "ready" and made["request"] == "移除停頓、翻成英文並標出術語"
    assert seen[0]["cues"] == [] and seen[0]["cueCount"] == 3  # a large target is not sent to the model
    assert [step["tool"] for step in made["steps"]] == ["find_pauses", "translate_cues", "highlight_terms"]

    monkeypatch.setattr(gateway, "plan_json", lambda *_: '{"tool":"review_corrections","args":{}}', raising=False)
    single = say(client, url, conversation, "檢查錯字", edit=True, scope={"all": True})
    assert single.json()["toolResult"]["data"]["envelope"]["error"]["code"] == "SCOPE_LIMIT"


def test_translation_without_consent_fails_the_step_and_asks_for_permission(client, tmp_path):
    url, conversation = setup(client, tmp_path)
    set_ai_grant(client, f"{url}/ai", "translation", "subtitleText", allowed=False)

    plan = planned(stage(client, url, conversation))

    assert plan["status"] == "failed" and plan["steps"][1]["error"]["code"] == "CONSENT_REQUIRED"
    assert plan["steps"][1]["attempts"] == 1
