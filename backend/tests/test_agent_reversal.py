"""Reverse selected edits of a committed Agent task (p1-expansion #38)."""

import pytest

from tests.project_api import update_project
from tests.test_agent_plan import PLAN, act, english, planned, setup, stage  # noqa: F401  (english is an autouse fixture)
from tests.test_assistant import project
from tests.test_revision_history import restart


def committed(client, tmp_path, steps=PLAN):
    url, conversation = setup(client, tmp_path)
    before = project(client, url)
    plan = planned(stage(client, url, conversation, steps))
    assert act(client, conversation, plan, "commit", digest=plan["digest"]).status_code == 200
    return url, conversation, plan, before


def preview(client, conversation, plan, *ids):
    query = "&".join(f"stepIds={ident}" for ident in ids)
    return client.get(f"{conversation}/plans/{plan['planId']}/reversal?{query}")


def reverse(client, conversation, plan, shown, *ids):
    return client.post(f"{conversation}/plans/{plan['planId']}/reversal", json={"stepIds": list(ids), "digest": shown["digest"], "revisionId": shown["revisionId"]})


def test_removing_only_the_highlights_keeps_the_cuts_and_the_translation_and_can_be_redone(client, tmp_path):
    url, conversation, plan, before = committed(client, tmp_path)
    after = project(client, url)
    assert after["cues"][2]["highlights"]

    shown = preview(client, conversation, plan, "mark").json()
    assert shown["blockers"] == [] and shown["requires"] == [], shown["conflicts"]
    assert [change["cueId"] for change in shown["changes"]] == [after["cues"][0]["id"], after["cues"][2]["id"]]
    assert shown["cuts"]["changed"] is False
    assert project(client, url) == after  # a preview writes nothing

    done = reverse(client, conversation, plan, shown, "mark")
    assert done.status_code == 200, done.text
    now = project(client, url)
    assert not now["cues"][0].get("highlights") and not now["cues"][2].get("highlights")
    assert now["cutIntervals"] == after["cutIntervals"] and now["targetLang"] == "en"
    assert now["cues"][0]["translation"] == after["cues"][0]["translation"]
    assert now["revisionId"] != after["revisionId"]
    states = {step["id"]: step["state"] for step in done.json()["reversal"]["steps"]}
    assert states == {"cut": "active", "en": "active", "mark": "reversed"}

    again = reverse(client, conversation, plan, shown, "mark")  # a replay edits nothing again
    assert again.status_code == 200 and project(client, url)["revisionId"] == now["revisionId"]

    undone = client.post(f"{url}/history/undo", headers={"If-Match": f'"{now["revisionId"]}"'})  # Redo of the highlights
    assert undone.status_code == 200
    assert project(client, url)["cues"][2]["highlights"] == after["cues"][2]["highlights"]
    assert project(client, url)["canRedo"]
    listing = preview(client, conversation, plan).json()
    assert {step["id"]: step["state"] for step in listing["steps"]} == {"cut": "active", "en": "active", "mark": "active"}


def test_a_step_that_others_depend_on_cannot_be_reversed_alone(client, tmp_path):
    url, conversation, plan, before = committed(client, tmp_path)

    shown = preview(client, conversation, plan, "en").json()

    assert shown["blockers"] == ["DEPENDENCY"] and shown["requires"] == ["mark"] and shown["digest"] is None
    assert client.post(f"{conversation}/plans/{plan['planId']}/reversal", json={"stepIds": ["en"], "digest": "sha256:x"}).status_code == 422

    both = preview(client, conversation, plan, "en", "mark").json()
    assert both["blockers"] == [] and both["cuts"]["changed"] is False
    assert reverse(client, conversation, plan, both, "en", "mark").status_code == 200
    now = project(client, url)
    assert now.get("cutIntervals") and now["cues"][0].get("translation") is None and not now["cues"][2].get("highlights")


def test_the_whole_group_comes_back_through_one_compensating_revision(client, tmp_path):
    url, conversation, plan, before = committed(client, tmp_path)

    shown = preview(client, conversation, plan, "cut", "en", "mark").json()
    assert shown["cuts"]["afterDurationUs"] > shown["cuts"]["beforeDurationUs"]
    assert reverse(client, conversation, plan, shown, "cut", "en", "mark").status_code == 200

    now = project(client, url)
    assert now["cues"] == before["cues"] and not now.get("cutIntervals")
    assert now.get("targetLang") == before.get("targetLang")
    assert preview(client, conversation, plan, "mark").status_code == 422  # already reversed


def test_reversal_is_refused_after_a_later_edit_of_what_the_plan_touched(client, tmp_path):
    url, conversation, plan, before = committed(client, tmp_path)
    shown = preview(client, conversation, plan, "mark").json()
    current = project(client, url)
    edited = [{k: c[k] for k in ("id", "start", "end", "text")} | ({"text": "LoRA 改過"} if i == 2 else {})
              for i, c in enumerate(current["cues"])]
    assert update_project(client, url, json={"cues": edited}).status_code == 200

    stale = reverse(client, conversation, plan, shown, "mark")
    assert stale.status_code == 412  # the preview is bound to the revision it was made on

    fresh = preview(client, conversation, plan, "mark").json()
    if fresh["blockers"]:  # whatever the edit changed in the plan's own fields blocks the reversal
        assert fresh["blockers"] == ["CHANGED_SINCE"] and fresh["digest"] is None
        assert reverse(client, conversation, plan, fresh, "mark").status_code == 422


def test_an_uncommitted_or_foreign_plan_cannot_be_reversed(client, tmp_path):
    url, conversation = setup(client, tmp_path)
    plan = planned(stage(client, url, conversation))
    assert preview(client, conversation, plan, "mark").status_code == 409
    assert client.get(f"{conversation}/plans/plan_nope/reversal").status_code == 404


def test_a_compound_edit_spans_three_tool_families_and_is_undone_after_a_restart(client, settings, tmp_path):
    url, conversation, plan, before = committed(client, tmp_path)
    after = project(client, url)
    assert {step["tool"] for step in PLAN} == {"find_pauses", "translate_cues", "highlight_terms"}
    assert after["revisionId"] != before["revisionId"] and after["cutIntervals"] and after["targetLang"] == "en"
    assert after["cues"][2]["highlights"]

    with restart(settings) as reopened:
        reloaded = reopened.get(url).json()
        assert reloaded["revisionId"] == after["revisionId"] and reloaded["canUndo"]
        undone = reopened.post(f"{url}/history/undo", headers={"If-Match": f'"{after["revisionId"]}"'})
        assert undone.status_code == 200, undone.text
        restored = undone.json()
        assert restored["cues"] == before["cues"] and not restored.get("cutIntervals")
        assert restored.get("targetLang") == before.get("targetLang")  # one Undo reverts every step of the task
        redone = reopened.post(f"{url}/history/redo", headers={"If-Match": f'"{restored["revisionId"]}"'}).json()
        assert redone["cutIntervals"] == after["cutIntervals"] and redone["cues"][2]["highlights"] == after["cues"][2]["highlights"]
