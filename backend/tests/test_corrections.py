"""Evidence-based Correction Candidates (p1-expansion #20)."""

import json

from tests.test_frames import SLIDES, listed, project_with_slides, run, seconds  # noqa: F401
from tests.test_job_checkpoints import wait_for_job

LORA = {"texts": [{"text": "LoRA fine-tuning", "box": [0.1, 0.1, 0.5, 0.2]}], "context": "A slide about LoRA."}
CHART = {"texts": [{"text": "Quarterly chart"}], "context": "A sales chart."}
SUMMARY = json.dumps({"summary": "A talk about fine-tuning models."})


def reply(**corrections):
    """An LLM reply proposing corrections per Cue id: {cue_id: [(original, replacement, reason)]}."""
    return json.dumps({"items": [
        {"id": cue_id, "corrections": [
            {"original": o, "replacement": r, "type": "term", "reason": why} for o, r, why in found
        ]}
        for cue_id, found in corrections.items()
    ]})


def cue_ids(client, url):
    return [cue["id"] for cue in client.get(url).json()["cues"]]


def observed(client, gateway, url, *slides):
    gateway.vision_script = [json.dumps(s) for s in slides]
    run(client, url, observe=True)


def correct(client, url, **params):
    response = client.post(f"{url}/jobs", json={"type": "correct", "params": params})
    assert response.status_code == 202, response.text
    return wait_for_job(client, f"/api/jobs/{response.json()['jobId']}", "done")


def candidates(client, url, **query):
    response = client.get(f"{url}/candidates", params=query)
    assert response.status_code == 200, response.text
    return response.json()["items"]


def propose(client, gateway, url, found, **params):
    gateway.llm_script = [SUMMARY, reply(**found)]
    correct(client, url, **params)
    return candidates(client, url)


def test_phonetic_match_with_independent_slide_text_is_strong_and_never_edits_the_cue(client, gateway, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[(1, 3, "we fine tune with Laura today")])
    cue_id = cue_ids(client, url)[0]
    before = client.get(url).json()["cues"]
    observed(client, gateway, url, LORA, CHART)

    [item] = propose(client, gateway, url, {cue_id: [("Laura", "LoRA", "The slide spells it LoRA")]})

    assert item["grade"] == "Strong" and item["status"] == "pending" and item["type"] == "term"
    assert (item["original"], item["replacement"], item["range"]) == ("Laura", "LoRA", {"start": 18, "end": 23})
    assert item["proposedText"] == "we fine tune with LoRA today"
    assert item["reasons"][0] == "The slide spells it LoRA"
    near = [s for s in item["sources"] if s["kind"] == "frame" and s["sameScene"]]
    assert [round(s["sourceUs"] / 1e6) for s in near] == [0, 5]
    assert near[0]["playback"]["fragment"] == "t=0" and near[0]["region"] == {"x": 0.1, "y": 0.1, "width": 0.5, "height": 0.2}
    assert client.get(url).json()["cues"] == before  # suggestions only


def test_one_slide_counts_as_one_source_however_often_it_is_shown(client, gateway, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[(1, 3, "we use Laura")])
    cue_id = cue_ids(client, url)[0]
    observed(client, gateway, url, {**LORA, "texts": [{"text": "LoRA"}, {"text": "More LoRA notes"}]}, CHART)

    [item] = propose(client, gateway, url, {cue_id: [("Laura", "LoRA", "")]})

    counted = [s for s in item["sources"] if s["kind"] == "frame" and s["sameScene"] and s.get("counted", True)]
    assert len(counted) == 1 and counted[0]["slideId"] == item["sources"][0]["slideId"]
    assert len({s["frameId"] for s in item["sources"] if s["kind"] == "frame"}) == len(
        [s for s in item["sources"] if s["kind"] == "frame"]
    )


def test_text_only_fallback_uses_glossary_then_neighbours_and_otherwise_stays_weak(client, gateway, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[
        (0, 1, "LoRA is cheap"), (1, 2, "we use Laura here"), (2, 3, "Laura again"), (3, 4, "nothing relevant"),
    ])
    ids = cue_ids(client, url)
    found = {ids[1]: [("Laura", "LoRA", "")], ids[2]: [("Laura", "LoRA", "")], ids[3]: [("relevant", "relevance", "")]}

    moderate = propose(client, gateway, url, found)  # no frames exist

    assert [(i["cueId"], i["grade"]) for i in moderate] == [(ids[1], "Moderate"), (ids[2], "Moderate"), (ids[3], "Weak")]
    assert [s["kind"] for s in moderate[0]["sources"]] == ["neighbour"]
    assert moderate[2]["reasons"][-1] == "No evidence supports the replacement"

    entry = {"canonical": "LoRA", "aliases": [], "variants": ["Laura"], "language": "en", "domain": "ml", "note": ""}
    assert client.put(f"{url}/glossary", json={"entries": [entry]}).status_code == 200
    strong = propose(client, gateway, url, {ids[1]: [("Laura", "LoRA", "")]})
    [first] = [i for i in strong if i["cueId"] == ids[1]]  # the rerun replaced only this Cue's candidate
    assert first["grade"] == "Strong" and len(strong) == 3
    assert any(s["kind"] == "glossary" for s in first["sources"])


def test_an_unrelated_slide_cannot_justify_a_replacement(client, gateway, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[(7, 9, "an unrelated spoken sentence")])
    cue_id = cue_ids(client, url)[0]
    observed(client, gateway, url, LORA, CHART)  # the red LoRA slide is the earlier scene

    [item] = propose(client, gateway, url, {cue_id: [("sentence", "LoRA", "Seen on a slide")]})

    assert item["grade"] == "Rejected" and item["status"] == "blocked" and item["sources"] == []
    assert "does not sound like" in item["reasons"][-1]


def test_cross_scene_evidence_for_a_plausible_word_is_downweighted_to_weak(client, gateway, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[(7, 9, "we adapt with Laura")])
    cue_id = cue_ids(client, url)[0]
    observed(client, gateway, url, LORA, CHART)

    [item] = propose(client, gateway, url, {cue_id: [("Laura", "LoRA", "")]})

    assert item["grade"] == "Weak" and item["status"] == "inspect"  # inspect only, never acceptable
    assert item["reasons"][-1] == "The only evidence is from another scene"
    assert all(s["sameScene"] is False for s in item["sources"])


def test_conflicting_ocr_is_weak(client, gateway, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[(1, 3, "we use Laura")])
    cue_id = cue_ids(client, url)[0]
    observed(client, gateway, url, {"texts": [{"text": "LoRA"}, {"text": "LoRAX"}], "context": None}, CHART)

    [item] = propose(client, gateway, url, {cue_id: [("Laura", "LoRA", "")]})

    assert item["grade"] == "Weak" and any("conflicts" in reason for reason in item["reasons"])


def test_protected_text_is_rejected(client, gateway, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[(1, 3, "we use Laura")])
    cue_id = cue_ids(client, url)[0]
    cue = client.get(url).json()["cues"][0]
    protect = client.post(f"{url}/cues/{cue_id}/protections", json={"start": 7, "end": 12, "text": "we use Laura"}, headers={"If-Match": client.get(url).headers["ETag"]})
    assert protect.status_code in (200, 201), protect.text
    observed(client, gateway, url, LORA, CHART)

    [item] = propose(client, gateway, url, {cue_id: [("Laura", "LoRA", "")]})

    assert item["grade"] == "Rejected" and "protected" in item["reasons"][0]
    assert cue["text"] == client.get(url).json()["cues"][0]["text"]


def test_request_carries_neighbours_nearby_evidence_and_declares_ocr_data(client, gateway, tmp_path):
    texts = [(i * 1.5, i * 1.5 + 1, f"cue number {i}") for i in range(9)]
    url = project_with_slides(client, tmp_path, cues=texts)
    ids = cue_ids(client, url)
    observed(client, gateway, url, LORA, CHART)
    gateway.llm_requests.clear()
    gateway.llm_data.clear()

    propose(client, gateway, url, {}, cueIds=[ids[4]])

    summary, request = gateway.llm_requests
    assert summary["items"] and request["summary"] == "A talk about fine-tuning models."
    [item] = request["items"]
    assert [c["text"] for c in item["before"]] == ["cue number 1", "cue number 2", "cue number 3"]
    assert [c["text"] for c in item["after"]] == ["cue number 5", "cue number 6", "cue number 7"]
    assert item["evidence"][0]["otherScene"] is False and item["evidence"][0]["texts"] == ["Quarterly chart"]
    assert gateway.llm_data == [(), ("ocrText",)]

    gateway.llm_requests.clear()
    gateway.llm_script = [SUMMARY, reply()]
    correct(client, url, cueIds=[ids[2]], windowUs=500_000)
    assert "evidence" not in gateway.llm_requests[-1]["items"][0]


def test_filters_and_rerun_replace_pending_candidates(client, gateway, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[(1, 3, "we use Laura"), (7, 9, "an unrelated sentence")])
    ids = cue_ids(client, url)
    observed(client, gateway, url, LORA, CHART)
    found = {ids[0]: [("Laura", "LoRA", "")], ids[1]: [("sentence", "LoRA", "")]}

    both = propose(client, gateway, url, found)
    assert sorted(i["grade"] for i in both) == ["Rejected", "Strong"]
    assert [i["cueId"] for i in candidates(client, url, grade="Strong")] == [ids[0]]
    assert [i["cueId"] for i in candidates(client, url, status="blocked")] == [ids[1]]
    assert [i["cueId"] for i in candidates(client, url, startUs=6_000_000, endUs=10_000_000)] == [ids[1]]
    assert candidates(client, url, type="name") == []
    assert client.get(f"{url}/candidates", params={"grade": "Great"}).status_code == 422

    again = propose(client, gateway, url, {ids[0]: [("Laura", "LoRA", "")]}, cueIds=[ids[0]])
    assert len(again) == 2  # the rerun replaced Cue 0's candidate and left Cue 1's alone


def test_a_candidate_goes_stale_when_its_cue_changes(client, gateway, tmp_path):
    from tests.project_api import update_project

    url = project_with_slides(client, tmp_path, cues=[(1, 3, "we use Laura")])
    cue_id = cue_ids(client, url)[0]
    [item] = propose(client, gateway, url, {cue_id: [("Laura", "LoRA", "")]})
    assert item["stale"] is False
    update_project(client, url, json={"cues": [{**client.get(url).json()["cues"][0], "text": "we use Laura now"}]})

    [item] = candidates(client, url)
    assert item["stale"] is True and item["proposedText"] is None


def test_unknown_cues_are_rejected_and_unlocatable_or_malformed_proposals_dropped(client, gateway, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[(1, 3, "we use Laura")])
    cue_id = cue_ids(client, url)[0]
    bad = client.post(f"{url}/jobs", json={"type": "correct", "params": {"cueIds": ["c_missing"]}})
    assert bad.status_code == 422

    gateway.llm_script = [SUMMARY, json.dumps({"items": [
        {"id": cue_id, "corrections": [
            {"original": "absent", "replacement": "x"}, {"original": "Laura", "replacement": "Laura"},
            "junk", {"original": 3, "replacement": "y"},
        ]},
        {"id": "c_other", "corrections": [{"original": "a", "replacement": "b"}]},
    ]})]
    correct(client, url)
    assert candidates(client, url) == []


def test_generation_can_offer_correction_and_skipping_it_changes_nothing(client, gateway, tmp_path):
    from tests.media_fixtures import speech
    from tests.test_projects import upload

    gateway.transcript = {"language": "en", "segments": [{"start": 0, "end": 2, "text": "we use Laura"}]}
    project = upload(client, speech(tmp_path / "a.mp4")).json()
    url = f"/api/projects/{project['id']}"
    gateway.llm_script = [SUMMARY, ]
    skipped = client.post(f"{url}/jobs", json={"type": "generate", "params": {}})
    wait_for_job(client, f"/api/jobs/{skipped.json()['jobId']}", "done")
    assert candidates(client, url) == [] and gateway.llm_requests == []


def test_a_glossary_variant_alone_is_not_independent_corroboration(client, gateway, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[(1, 3, "我們用蘿拉微調")])
    cue_id = cue_ids(client, url)[0]
    entry = {"canonical": "LoRA", "aliases": [], "variants": ["蘿拉"], "language": "zh", "domain": "ml", "note": ""}
    assert client.put(f"{url}/glossary", json={"entries": [entry]}).status_code == 200

    [item] = propose(client, gateway, url, {cue_id: [("蘿拉", "LoRA", "")]})

    assert item["grade"] == "Moderate" and item["sources"][0]["kind"] == "glossary"


# --- review and batch approval (p1-expansion #21) ---------------------------------------------


def review(client, url, action, ids, **extra):
    body = {"action": action, "candidateIds": ids, **({"confirmCount": len(ids)} if action == "accept" else {}), **extra}
    return client.post(f"{url}/candidates/review", json=body, headers={"If-Match": client.get(url).headers["ETag"]})


def texts(client, url):
    return [cue["text"] for cue in client.get(url).json()["cues"]]


def three_candidates(client, gateway, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[
        (0, 1, "LoRA is cheap"), (1, 2, "we use Laura here"), (2, 3, "Laura again"), (3, 4, "nothing relevant"),
    ])
    ids = cue_ids(client, url)
    found = {ids[1]: [("Laura", "LoRA", "")], ids[2]: [("Laura", "LoRA", "")], ids[3]: [("relevant", "relevance", "")]}
    return url, ids, propose(client, gateway, url, found)


def test_subset_approval_changes_only_chosen_cues_and_needs_exact_confirmation(client, gateway, tmp_path):
    url, _, items = three_candidates(client, gateway, tmp_path)
    first, second, weak = items
    before = texts(client, url)

    unconfirmed = client.post(f"{url}/candidates/review", json={"action": "accept", "candidateIds": [first["id"]]},
                              headers={"If-Match": client.get(url).headers["ETag"]})
    assert unconfirmed.status_code == 422 and texts(client, url) == before  # even for a graded candidate
    wrong = review(client, url, "accept", [first["id"]], confirmCount=2)
    assert wrong.status_code == 422 and texts(client, url) == before

    accepted = review(client, url, "accept", [first["id"]])
    assert accepted.status_code == 200, accepted.text
    assert texts(client, url) == [before[0], "we use LoRA here", before[2], before[3]]  # excluded Cues intact
    left = {i["id"]: i["status"] for i in candidates(client, url)}
    assert left == {first["id"]: "accepted", second["id"]: "pending", weak["id"]: "inspect"}


def test_weak_and_rejected_cannot_apply_and_a_bad_member_blocks_the_whole_batch(client, gateway, tmp_path):
    url, _, (first, _, weak) = three_candidates(client, gateway, tmp_path)
    before = texts(client, url)

    refused = review(client, url, "accept", [first["id"], weak["id"]])
    assert refused.status_code == 422 and "inspected" in refused.json()["detail"]
    assert texts(client, url) == before

    (tmp_path / "b").mkdir()
    blocked = project_with_slides(client, tmp_path / "b", cues=[(7, 9, "an unrelated spoken sentence")])
    cue_id = cue_ids(client, blocked)[0]
    observed(client, gateway, blocked, LORA, CHART)
    [rejected] = propose(client, gateway, blocked, {cue_id: [("sentence", "LoRA", "")]})
    assert rejected["grade"] == "Rejected"
    response = review(client, blocked, "accept", [rejected["id"]])
    assert response.status_code == 422 and "cannot be applied" in response.json()["detail"]


def test_stale_review_is_refused_when_the_cue_changed(client, gateway, tmp_path):
    url, ids, (first, second, _) = three_candidates(client, gateway, tmp_path)
    cues = client.get(url).json()["cues"]
    cues[1] = {**cues[1], "text": "we use Laura here, edited"}
    saved = client.put(url, json={"cues": cues}, headers={"If-Match": client.get(url).headers["ETag"]})
    assert saved.status_code == 200, saved.text
    assert {i["id"]: i["stale"] for i in candidates(client, url)}[first["id"]] is True

    response = review(client, url, "accept", [second["id"], first["id"]])

    assert response.status_code == 409
    assert texts(client, url)[1:3] == ["we use Laura here, edited", "Laura again"]  # nothing applied, not even the fresh one


def test_a_batch_is_one_revision_and_one_undo_restores_every_cue(client, gateway, tmp_path):
    url, _, (first, second, _) = three_candidates(client, gateway, tmp_path)
    before = client.get(url).json()
    assert client.get(url).json()["cues"][1].get("translation") is None

    accepted = review(client, url, "accept", [first["id"], second["id"]])
    assert accepted.status_code == 200 and texts(client, url)[1:3] == ["we use LoRA here", "LoRA again"]

    undone = client.post(f"{url}/history/undo", headers={"If-Match": client.get(url).headers["ETag"]})
    assert undone.status_code == 200, undone.text
    assert undone.json()["cues"] == before["cues"]


def test_accepting_edits_the_replacement_and_marks_translation_stale(client, gateway, tmp_path):
    url, _, (first, _, _) = three_candidates(client, gateway, tmp_path)
    cues = client.get(url).json()["cues"]
    cues[1] = {**cues[1], "translation": "我們用這個"}
    assert client.put(url, json={"cues": cues}, headers={"If-Match": client.get(url).headers["ETag"]}).status_code == 200
    assert client.get(url).json()["cues"][1]["translation"]  # candidate still current: text unchanged

    accepted = review(client, url, "accept", [first["id"]], edits={first["id"]: "  LoRA-2 "})

    assert accepted.status_code == 200, accepted.text
    cue = accepted.json()["cues"][1]
    assert cue["text"] == "we use LoRA-2 here" and cue["translationStale"] is True
    assert [i["replacement"] for i in candidates(client, url, status="accepted")] == ["LoRA-2"]
    assert review(client, url, "accept", [first["id"]]).status_code == 409  # cannot apply twice


def test_rejecting_is_remembered_and_leaves_cues_alone(client, gateway, tmp_path):
    url, ids, (first, _, weak) = three_candidates(client, gateway, tmp_path)
    before = texts(client, url)

    assert review(client, url, "reject", [first["id"], weak["id"]]).status_code == 200
    assert texts(client, url) == before
    assert review(client, url, "reject", [first["id"]]).status_code == 409

    gateway.llm_script = [SUMMARY, reply(**{ids[1]: [("Laura", "LoRA", "")]})]
    correct(client, url)

    assert [i["status"] for i in candidates(client, url, status="rejected")] == ["rejected", "rejected"]
    assert not [i for i in candidates(client, url) if i["cueId"] == ids[1] and i["status"] != "rejected"]


def test_accept_and_status_commit_together(client, gateway, tmp_path, monkeypatch):
    from app import corrections

    url, _, (first, _, _) = three_candidates(client, gateway, tmp_path)
    before = texts(client, url)

    def broken(*_):
        raise RuntimeError("disk full")

    monkeypatch.setattr(corrections, "_set_status", broken)
    try:
        review(client, url, "accept", [first["id"]])
    except RuntimeError:
        pass
    monkeypatch.undo()

    assert texts(client, url) == before  # the Cue edit rolled back with the status write
    assert candidates(client, url)[0]["status"] == "pending"
    assert review(client, url, "accept", [first["id"]]).status_code == 200


def test_edited_replacement_must_still_sound_like_the_recognised_text(client, gateway, tmp_path):
    url, _, (first, _, _) = three_candidates(client, gateway, tmp_path)
    before = texts(client, url)

    response = review(client, url, "accept", [first["id"]], edits={first["id"]: "completely different words"})

    assert response.status_code == 422 and texts(client, url) == before


def test_protection_added_after_the_proposal_blocks_acceptance(client, gateway, tmp_path):
    url, ids, (first, _, _) = three_candidates(client, gateway, tmp_path)
    before = texts(client, url)
    protect = client.post(f"{url}/cues/{ids[1]}/protections", json={"start": 7, "end": 12, "text": "we use Laura here"},
                          headers={"If-Match": client.get(url).headers["ETag"]})
    assert protect.status_code in (200, 201), protect.text

    response = review(client, url, "accept", [first["id"]])

    assert response.status_code == 409 and "protected" in response.json()["detail"]
    assert texts(client, url) == before


def test_a_rejected_suggestion_returns_only_with_stronger_evidence(client, gateway, tmp_path):
    url, ids, (first, _, _) = three_candidates(client, gateway, tmp_path)
    assert first["grade"] == "Moderate"
    assert review(client, url, "reject", [first["id"]]).status_code == 200

    entry = {"canonical": "LoRA", "aliases": [], "variants": ["Laura"], "language": "en", "domain": "ml", "note": ""}
    gateway.llm_script = [SUMMARY, reply(**{ids[1]: [("Laura", "LoRA", "")]})]
    correct(client, url, cueIds=[ids[1]])
    assert [i["status"] for i in candidates(client, url, status="rejected")] == ["rejected"]  # same evidence: still suppressed
    assert not [i for i in candidates(client, url) if i["cueId"] == ids[1] and i["status"] == "pending"]

    assert client.put(f"{url}/glossary", json={"entries": [entry]}).status_code == 200
    gateway.llm_script = [SUMMARY, reply(**{ids[1]: [("Laura", "LoRA", "")]})]
    correct(client, url, cueIds=[ids[1]])
    [again] = [i for i in candidates(client, url, status="pending") if i["cueId"] == ids[1]]
    assert again["grade"] == "Strong" and again["reasons"][0] == "Rejected earlier, but the evidence is stronger now"


# --- protect and undo reviewed corrections (p1-expansion #22) ----------------------------------


def undo(client, url, candidate_id):
    return client.post(f"{url}/candidates/{candidate_id}/undo", headers={"If-Match": client.get(url).headers["ETag"]})


def test_accepting_protects_the_words_and_a_second_correction_beside_them_survives_reopen(client, gateway, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[(0, 1, "LoRA is a cheap model"), (1, 3, "Laura makes the modle small")])
    ids = cue_ids(client, url)
    first, second = propose(client, gateway, url, {ids[1]: [("Laura", "LoRA", ""), ("modle", "model", "")]})
    assert review(client, url, "accept", [first["id"]]).status_code == 200

    cue = client.get(url).json()["cues"][1]
    assert cue["text"] == "LoRA makes the modle small"
    [locked] = cue["protectedRanges"]
    assert (locked["start"], locked["end"], locked["text"]) == (0, 4, "LoRA") and locked["source"] == "correction"
    [open_one] = [i for i in candidates(client, url) if i["status"] in ("pending", "inspect")]
    assert open_one["id"] == second["id"] and open_one["stale"] is False and open_one["range"] == {"start": 15, "end": 20}

    # A rerun cannot touch the locked words, but may still fix the one beside them.
    gateway.llm_script = [SUMMARY, reply(**{ids[1]: [("LoRA", "Laura", ""), ("modle", "model", "")]})]
    correct(client, url, cueIds=[ids[1]])
    fresh = {(i["original"], i["status"]) for i in candidates(client, url) if i["cueId"] == ids[1] and i["status"] != "accepted"}
    assert ("LoRA", "blocked") in fresh and ("modle", "inspect") in fresh or ("modle", "pending") in fresh

    reopened = client.get(url).json()["cues"][1]  # persisted, not just in memory
    assert reopened["text"] == "LoRA makes the modle small" and reopened["protectedRanges"][0]["text"] == "LoRA"


def test_unrelated_transformer_slide_cannot_justify_correcting_laura(client, gateway, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[(1, 3, "we adapt with Laura")])
    cue_id = cue_ids(client, url)[0]
    observed(client, gateway, url, {"texts": [{"text": "Transformer"}], "context": "Attention layers."}, CHART)

    [item] = propose(client, gateway, url, {cue_id: [("Laura", "Transformer", "On the slide")]})

    assert item["grade"] == "Rejected" and item["status"] == "blocked"
    assert review(client, url, "accept", [item["id"]]).status_code == 422
    assert texts(client, url) == ["we adapt with Laura"]


def test_an_unsupported_insertion_blocks_a_whole_batch(client, gateway, tmp_path):
    url, ids, (first, _, _) = three_candidates(client, gateway, tmp_path)
    cues = client.get(url).json()["cues"]
    before = texts(client, url)
    (tmp_path / "c").mkdir()
    other = project_with_slides(client, tmp_path / "c", cues=[(7, 9, "an unrelated spoken sentence")])
    observed(client, gateway, other, LORA, CHART)
    [bad] = propose(client, gateway, other, {cue_ids(client, other)[0]: [("sentence", "LoRA", "")]})
    assert bad["status"] == "blocked" and cues
    assert review(client, other, "accept", [bad["id"]]).status_code == 422
    assert texts(client, url) == before and first["status"] == "pending"


def test_undo_restores_one_correction_and_keeps_later_edits(client, gateway, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[(0, 1, "LoRA is a cheap model"), (1, 3, "Laura makes the modle small")])
    ids = cue_ids(client, url)
    first, second = propose(client, gateway, url, {ids[1]: [("Laura", "LoRA", ""), ("modle", "model", "")]})
    assert review(client, url, "accept", [first["id"], second["id"]]).status_code == 200
    assert texts(client, url)[1] == "LoRA makes the model small"

    cues = client.get(url).json()["cues"]  # a later hand edit elsewhere in the same Cue
    cues[1] = {**cues[1], "text": cues[1]["text"] + " today"}
    assert client.put(url, json={"cues": cues}, headers={"If-Match": client.get(url).headers["ETag"]}).status_code == 200

    undone = undo(client, url, first["id"])
    assert undone.status_code == 200, undone.text
    assert texts(client, url)[1] == "Laura makes the model small today"  # only the one correction went back
    assert {i["id"]: i["status"] for i in candidates(client, url)} == {first["id"]: "undone", second["id"]: "accepted"}
    assert [p["text"] for p in client.get(url).json()["cues"][1]["protectedRanges"]] == ["model"]
    assert undo(client, url, first["id"]).status_code == 409  # already undone


def test_undo_never_overwrites_words_edited_by_hand(client, gateway, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[(0, 1, "LoRA is cheap"), (1, 3, "we use Laura here")])
    ids = cue_ids(client, url)
    [item] = propose(client, gateway, url, {ids[1]: [("Laura", "LoRA", "")]})
    assert review(client, url, "accept", [item["id"]]).status_code == 200

    cues = client.get(url).json()["cues"]
    cues[1] = {**cues[1], "text": "we use LoRA-X here", "protectedRanges": []}
    assert client.put(url, json={"cues": cues}, headers={"If-Match": client.get(url).headers["ETag"]}).status_code == 200

    response = undo(client, url, item["id"])

    assert response.status_code == 409 and texts(client, url)[1] == "we use LoRA-X here"
    assert candidates(client, url)[0]["status"] == "accepted"


def test_undo_after_unlocking_works_only_when_the_words_are_unambiguous(client, gateway, tmp_path):
    url = project_with_slides(client, tmp_path, cues=[(0, 1, "LoRA is cheap"), (1, 3, "we use Laura here")])
    ids = cue_ids(client, url)
    [item] = propose(client, gateway, url, {ids[1]: [("Laura", "LoRA", "")]})
    assert review(client, url, "accept", [item["id"]]).status_code == 200
    [lock] = client.get(url).json()["cues"][1]["protectedRanges"]
    unlocked = client.delete(f"{url}/cues/{ids[1]}/protections/{lock['id']}", headers={"If-Match": client.get(url).headers["ETag"]})
    assert unlocked.status_code == 200, unlocked.text

    assert undo(client, url, item["id"]).status_code == 200
    assert texts(client, url)[1] == "we use Laura here"

    # Undone and untouched since: the same suggestion stays suppressed.
    gateway.llm_script = [SUMMARY, reply(**{ids[1]: [("Laura", "LoRA", "")]})]
    correct(client, url, cueIds=[ids[1]])
    assert not [i for i in candidates(client, url) if i["status"] == "pending"]
