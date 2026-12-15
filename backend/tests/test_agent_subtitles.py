"""Conversational subtitle edits through the Project API."""

import json

from tests.project_api import set_ai_grant
from tests.test_agent import setup
from tests.test_assistant import project


def test_two_selected_cues_can_recolor_terms_then_undo(client, tmp_path, monkeypatch, gateway):

    url, conversation = setup(client, tmp_path)
    before = project(client, url)
    first, second, unrelated = before["cues"]
    set_ai_grant(client, f"{url}/ai", "planning", "subtitleText")

    def plan(_system, payload, _check):
        turn = json.loads(payload)
        assert [cue["id"] for cue in turn["cues"]] == [first["id"], second["id"]]
        return json.dumps({"tool": "highlight_terms", "args": {
            "terms": ["LoRA", "模型"], "color": "#FFD400" if "黃色" in turn["request"] else "#FF0000",
        }})

    monkeypatch.setattr(gateway, "plan_json", plan, raising=False)

    def edit(text, revision, scope=None):
        body = {"text": text, "edit": True, "revisionId": revision}
        if scope:
            body["scope"] = {"cueIds": scope}
        response = client.post(f"{conversation}/messages", json=body)
        assert response.status_code == 201, response.text
        proposal = response.json()["toolResult"]
        preview = proposal["data"]["envelope"]
        assert preview["status"] == "needsApproval", preview
        assert preview["affectedIds"] == [first["id"], second["id"]]
        assert project(client, url)["revisionId"] == revision
        approved = client.post(f"{conversation}/approvals", json={
            "messageId": proposal["id"], "digest": preview["result"]["digest"],
        })
        assert approved.status_code == 200, approved.text
        return project(client, url)

    yellow = edit("把術語標成黃色", before["revisionId"], [first["id"], second["id"]])
    red = edit("改成紅色", yellow["revisionId"])
    for stage, color in ((yellow, "#FFD400"), (red, "#FF0000")):
        assert [cue["highlights"][0]["properties"]["color"] for cue in stage["cues"][:2]] == [color, color]
        assert stage["cues"][2] == unrelated
    undone = client.post(f"{url}/history/undo", headers={"If-Match": f'"{red["revisionId"]}"'})
    assert undone.status_code == 200
    assert project(client, url)["cues"] == yellow["cues"]


def test_protected_text_in_the_second_cue_is_reported_without_a_proposal(client, tmp_path):
    from tests.test_agent import call, outcome, run

    url, conversation = setup(client, tmp_path)
    cue = project(client, url)["cues"][1]
    revision = project(client, url)["revisionId"]
    protect = client.post(f"{url}/cues/{cue['id']}/protections", headers={"If-Match": f'"{revision}"'},
                          json={"start": 7, "end": 9, "text": cue["text"]})
    assert protect.status_code == 201, protect.text
    before = project(client, url)
    result = outcome(run(client, url, conversation, call("protected", "edit_cues", operations=[{
        "op": "replace", "range": {"cueId": cue["id"], "start": 7, "end": 9, "text": "模型"}, "text": "架構",
    }]), scope={"cueIds": [cue["id"]]}))
    assert result["error"]["code"] == "PROTECTED_TEXT"
    assert result["affectedIds"] == [cue["id"]]
    assert project(client, url) == before


def test_structural_preview_preserves_text_and_binds_approval_to_revision(client, tmp_path):
    from tests.project_api import update_project
    from tests.test_agent import call, outcome, run

    url, conversation = setup(client, tmp_path, [(0, .4, "先介紹 LoRA 微調"), (.4, .8, "模型"), (.8, 1.2, "其他")])
    before = project(client, url)
    first, second, third = before["cues"]
    scope = {"cueIds": [first["id"], second["id"]]}
    payload = call("split", "edit_cues", operations=[
        {"op": "split", "cueId": first["id"], "at": .2, "offset": 4},
        {"op": "retime", "cueId": second["id"], "start": .45, "end": .8},
    ])
    proposed = run(client, url, conversation, payload, scope=scope)
    preview = outcome(proposed)
    assert preview["status"] == "needsApproval", preview
    assert project(client, url) == before
    approval = {"messageId": proposed.json()["message"]["id"], "digest": preview["result"]["digest"]}
    assert client.post(f"{conversation}/approvals", json={**approval, "digest": "wrong"}).status_code == 409
    applied = client.post(f"{conversation}/approvals", json=approval)
    assert applied.status_code == 200, applied.text
    after = project(client, url)
    assert [cue["text"] for cue in after["cues"][:2]] == ["先介紹 ", "LoRA 微調"]
    assert after["cues"][2]["start"] == .45 and after["cues"][3] == third
    assert client.post(f"{conversation}/approvals", json=approval).json() == applied.json()
    assert project(client, url) == after

    proposed = run(client, url, conversation, call("merge", "edit_cues", operations=[
        {"op": "merge", "cueIds": [cue["id"] for cue in after["cues"][:2]]},
    ]))
    # The confirmed split establishes reviewed boundaries. Ask for a fresh edit after unlocking.
    assert outcome(proposed)["error"]["code"] == "PROTECTED_CUE"
    pending = run(client, url, conversation, call("remove", "edit_cues", operations=[
        {"op": "delete", "cueId": third["id"]},
    ]))
    digest = outcome(pending)["result"]["digest"]
    assert update_project(client, url, json={"name": "New name"}).status_code == 200
    stale = client.post(f"{conversation}/approvals", json={"messageId": pending.json()["message"]["id"], "digest": digest})
    assert stale.status_code == 412
    assert project(client, url)["cues"] == after["cues"]


def test_agent_marks_follow_only_verified_bilingual_matches(client, tmp_path, gateway):
    from tests.test_agent import call, outcome, run
    from tests.test_assistant import chat
    from tests.test_bilingual_highlights import link, setup as bilingual_project, style

    url, first, _ = bilingual_project(client, gateway, tmp_path)
    link(client, url, gateway, first, {"三倍": "three times", "LoRA": ("LoRA", "low")})
    conversation = chat(client, url)
    staged = run(client, url, conversation, call("color", "highlight_terms", terms=["三倍", "LoRA"],
                 color="#FFD400"), scope={"cueIds": [first]})
    proposal = outcome(staged)
    approved = client.post(f"{conversation}/approvals", json={
        "messageId": staged.json()["message"]["id"], "digest": proposal["result"]["digest"],
    })
    assert approved.status_code == 200, approved.text

    item = style(client, url, highlight="bilingual", intensity="off")[first]
    assert [span["text"] for span in item["spans"]] == ["三倍", "LoRA", "LoRA"]
    assert [(span["text"], span["properties"]["color"]) for span in item["translationSpans"]] == [
        ("three times", "#FFD400"),
    ]


def test_explicit_cue_id_wins_over_selection_and_routes_correction_review(client, tmp_path, gateway, monkeypatch):
    from tests.test_assistant import say

    url, conversation = setup(client, tmp_path)
    first, second, _ = project(client, url)["cues"]
    set_ai_grant(client, f"{url}/ai", "planning", "subtitleText")

    def plan(_system, payload, _check):
        assert [cue["id"] for cue in json.loads(payload)["cues"]] == [second["id"]]
        return '{"tool":"review_corrections","args":{}}'

    monkeypatch.setattr(gateway, "plan_json", plan, raising=False)
    result = say(client, url, conversation, f"檢查 {second['id']} 的辨識錯字", edit=True,
                 scope={"cueIds": [first["id"]]})
    assert result.status_code == 201, result.text
    assert result.json()["toolResult"]["data"]["envelope"]["result"]["correctionReview"] == [second["id"]]


def test_interval_limits_retiming_and_accepted_replacement_stays_protected(client, tmp_path):
    from tests.test_agent import call, outcome, run

    url, conversation = setup(client, tmp_path, [(0, .4, "LoRA"), (.7, 1.1, "其他")])
    first = project(client, url)["cues"][0]
    ident = first["id"]
    interval = {"interval": {"startUs": 0, "endUs": 450_000, "timeBase": "source"}}
    refused = run(client, url, conversation, call("retime", "edit_cues", operations=[
        {"op": "retime", "cueId": ident, "start": 0, "end": .6},
    ]), scope=interval)
    assert outcome(refused)["error"]["code"] == "OUTSIDE_SCOPE"

    def replace(call_id, before, after):
        return run(client, url, conversation, call(call_id, "edit_cues", operations=[{
            "op": "replace", "range": {"cueId": ident, "start": 0, "end": len(before), "text": before}, "text": after,
        }]), scope={"cueIds": [ident]})

    staged = replace("replace", "LoRA", "QLoRA")
    preview = outcome(staged)
    applied = client.post(f"{conversation}/approvals", json={
        "messageId": staged.json()["message"]["id"], "digest": preview["result"]["digest"],
    })
    assert applied.status_code == 200, applied.text
    assert outcome(replace("overwrite", "QLoRA", "LoRA"))["error"]["code"] == "PROTECTED_TEXT"
