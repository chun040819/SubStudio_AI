"""Previewed, lossless Cue resegmentation (p1-expansion #24)."""

import json

from app import segmentation
from tests.project_api import update_project
from tests.test_frames import project_with_slides
from tests.test_job_checkpoints import wait_for_job

ENGLISH = "we measured the model again and again, and the model again and again was faster than before"


def make(client, tmp_path, *cues):
    return project_with_slides(client, tmp_path, cues=list(cues))


def cues_of(client, url):
    return client.get(url).json()["cues"]


def preview(client, url, **body):
    response = client.post(f"{url}/segmentation/preview", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def apply(client, url, proposal, **body):
    return client.post(
        f"{url}/segmentation/apply",
        headers={"If-Match": f'"{proposal["revisionId"]}"'},
        json={"digest": proposal["digest"], "changeIds": [c["changeId"] for c in proposal["changes"]], **body},
    )


def test_preview_proposes_boundaries_within_default_limits_and_changes_nothing(client, tmp_path):
    url = make(client, tmp_path, (1, 13, ENGLISH))
    before = client.get(url).json()

    proposal = preview(client, url)

    assert proposal["limits"] == {
        "cjkPerLine": 16, "latinPerLine": 42, "lines": 2, "minSeconds": 1.0, "maxSeconds": 7.0,
        "cjkPerSecond": 10.0, "latinPerSecond": 20.0,
    }
    (change,) = proposal["changes"]
    after = change["after"]
    assert change["kind"] == "split" and len(after) == 2
    assert "".join(c["text"] for c in after) == ENGLISH  # exact text, repeated phrases included
    assert after[0]["text"].rstrip().endswith(",")  # a clause boundary, not mid-phrase
    assert all(len(c["text"].strip()) <= 84 and 1 <= c["end"] - c["start"] <= 7 for c in after)
    assert after[0]["start"] == 1 and after[-1]["end"] == 13
    assert after[0]["end"] <= after[1]["start"]
    assert {c["timing"] for c in after} == {"estimated"}
    assert client.get(url).json() == before


def test_apply_commits_one_revision_keeps_text_and_flags_translations_stale(client, tmp_path):
    url = make(client, tmp_path, (1, 13, ENGLISH), (14, 16, "a short closing line"))
    cues = cues_of(client, url)
    cues[0]["translation"] = "我們一次又一次測量模型"
    assert update_project(client, url, json={"cues": cues}).status_code == 200
    original = cues_of(client, url)

    proposal = preview(client, url)
    response = apply(client, url, proposal)

    assert response.status_code == 200, response.text
    first, second, untouched = response.json()["cues"]
    assert first["text"] + second["text"] == ENGLISH
    assert first["id"] == original[0]["id"] and second["id"] not in {c["id"] for c in original}
    assert second["parentCueIds"] == [original[0]["id"]]
    assert first["translation"] == "我們一次又一次測量模型"
    assert first["translationStale"] and second["translationStale"]
    assert untouched == original[1]

    undone = client.post(f"{url}/history/undo", headers={"If-Match": response.headers["ETag"]})
    assert undone.json()["cues"] == original


def generated(client, gateway, tmp_path, *segments, language="en"):
    """A Project whose Cues come from ASR, so their boundaries are not the user's."""
    url = project_with_slides(client, tmp_path)
    gateway.transcript = {
        "language": language, "segments": [{"start": a, "end": b, "text": t} for a, b, t in segments],
    }
    response = client.post(f"{url}/jobs", json={"type": "generate", "params": {}})
    assert response.status_code == 202, response.text
    wait_for_job(client, f"/api/jobs/{response.json()['jobId']}", "done")
    return url


def texts(change):
    return [c["text"] for c in change["after"]]


def test_mixed_text_keeps_every_character_and_never_cuts_a_latin_word_or_emoji(client, tmp_path):
    text = "今天我們用 LoRA 微調模型，微調模型之後推論速度提升三倍👨‍👩‍👧，而且 LoRA 讓 memory footprint 更省更省"
    url = make(client, tmp_path, (0, 14, text))

    (change,) = preview(client, url)["changes"]

    pieces = texts(change)
    assert "".join(pieces) == text and len(pieces) > 1
    for word in ("LoRA", "memory", "footprint", "👨‍👩‍👧"):
        assert sum(p.count(word) for p in pieces) == text.count(word)
    assert not any(p.startswith(("，", "。")) for p in pieces)


def test_glossary_terms_protected_text_and_annotations_are_not_cut(client, gateway, tmp_path):
    text = "一二三四五六七八九十甲乙丙丁戊己庚辛壬癸子丑寅卯辰巳午未申酉戌亥天地玄黃"
    url = make(client, tmp_path, (0, 6, text))
    cue = cues_of(client, url)[0]
    limits = {"cjkPerLine": 10}
    unguarded = texts(preview(client, url, limits=limits)["changes"][0])
    cut = len(unguarded[0])
    term, held, marked = text[cut - 2 : cut + 1], text[cut + 1 : cut + 3], text[cut - 4 : cut - 2]
    assert client.put(f"{url}/glossary", json={"entries": [{"canonical": term}]}).status_code == 200
    current = client.get(url)
    locked_reply = client.post(
        f"{url}/cues/{cue['id']}/protections", headers={"If-Match": current.headers["ETag"]},
        json={"start": cut + 1, "end": cut + 3, "text": text},
    )
    assert locked_reply.status_code == 201, locked_reply.text
    gateway.llm_script = [json.dumps({"items": [{"id": cue["id"], "role": "Normal", "priority": 0, "spans": [
        {"text": marked, "category": "term", "priority": 50, "reason": "x"},
    ]}]})]
    job = client.post(f"{url}/jobs", json={"type": "semantics", "params": {}}).json()
    wait_for_job(client, f"/api/jobs/{job['jobId']}", "done")

    proposal = preview(client, url, limits=limits)
    pieces = texts(proposal["changes"][0])

    for kept in (term, held, marked):
        assert any(kept in piece for piece in pieces), (kept, pieces)
    applied = apply(client, url, proposal, limits=limits).json()["cues"]
    (locked,) = [(c, p) for c in applied for p in c.get("protectedRanges", [])]
    assert locked[0]["text"][locked[1]["start"] : locked[1]["end"]] == held and not locked[1]["flagged"]


def test_reliable_alignment_places_boundaries_between_words(client, tmp_path):
    words = "alpha bravo charlie delta echo foxtrot golf hotel india juliett kilo lima mike november oscar papa".split()
    text = " ".join(words)
    url = make(client, tmp_path, (0, 16, text))
    cue = cues_of(client, url)[0]
    current = client.get(url)
    aligned = client.post(
        f"{url}/cues/{cue['id']}/alignment", headers={"If-Match": current.headers["ETag"]}, json={},
    )
    assert aligned.json()["status"] == "aligned", aligned.text  # the fake spreads words one per second

    proposal = preview(client, url)
    after = proposal["changes"][0]["after"]

    assert {c["timing"] for c in after} == {"aligned"}
    boundary = len(after[0]["text"].split())
    assert after[0]["end"] == boundary and after[1]["start"] == boundary
    applied = apply(client, url, proposal).json()["cues"]
    states = client.get(f"{url}/alignment").json()["cues"]
    assert all(states[c["id"]]["fineCuts"] for c in applied)


def test_short_asr_cues_merge_but_hand_made_boundaries_stay(client, gateway, tmp_path):
    url = generated(client, gateway, tmp_path, (1, 3, "we start"), (3.2, 5.2, "right here"))
    original = cues_of(client, url)
    assert len(original) == 2
    limits = {"minSeconds": 3}

    proposal = preview(client, url, limits=limits)
    (change,) = proposal["changes"]
    assert change["kind"] == "merge" and texts(change) == ["we start right here"]
    assert (change["after"][0]["start"], change["after"][0]["end"]) == (1, 5.2)

    edited = [{**original[0], "end": 2.9}, original[1]]
    assert update_project(client, url, json={"cues": edited}).status_code == 200
    assert "merge" not in [c["kind"] for c in preview(client, url, limits=limits)["changes"]]


def test_a_short_cue_is_held_into_silence_or_kept_short_with_a_warning(client, gateway, tmp_path):
    url = generated(client, gateway, tmp_path, (1, 2, "hello there"), (8, 10, "general remarks"))

    (change,) = preview(client, url, limits={"minSeconds": 1.5})["changes"]

    assert change["kind"] == "retime" and not change["translationStale"]
    assert (change["after"][0]["start"], change["after"][0]["end"]) == (1, 2.5)
    assert texts(change) == ["hello there"]

    (tmp_path / "manual").mkdir()
    manual = make(client, tmp_path / "manual", (1, 1.4, "yes"), (1.4, 3, "no"))
    proposal = preview(client, manual)
    assert proposal["changes"] == []
    assert proposal["warnings"][0]["warnings"] == ["tooShort"]


def test_saved_limits_become_the_project_default_and_outdated_previews_are_refused(client, tmp_path):
    url = make(client, tmp_path, (1, 13, ENGLISH))
    limits = {"latinPerLine": 30}
    stale = preview(client, url, limits=limits)
    assert update_project(client, url, json={"name": "renamed"}).status_code == 200

    assert apply(client, url, stale, limits=limits).status_code == 412
    fresh = preview(client, url, limits=limits)
    assert apply(client, url, {**fresh, "digest": "0"}, limits=limits).status_code == 409
    assert apply(client, url, fresh, limits=limits).status_code == 200

    assert preview(client, url)["limits"]["latinPerLine"] == 30
    assert client.post(f"{url}/segmentation/preview", json={"limits": {"lines": 3}}).status_code == 422
    assert client.post(f"{url}/segmentation/preview", json={"cueIds": ["nope"]}).status_code == 422


def test_leading_whitespace_and_combining_marks_never_make_empty_or_broken_pieces(client, tmp_path):
    accented = "é"
    text = "  " + accented * 90 + " tail " + accented * 30
    url = make(client, tmp_path, (0, 8, text))

    proposal = preview(client, url)
    pieces = proposal["changes"][0]["after"]

    assert "".join(p["text"] for p in pieces) == text
    assert all(p["text"].strip() and p["end"] > p["start"] for p in pieces)
    assert not any(p["text"].startswith("́") for p in pieces)
    assert apply(client, url, proposal).status_code == 200


def test_explicit_newlines_count_as_lines(client, tmp_path):
    url = make(client, tmp_path, (0, 6, "one\ntwo\nthree\nfour\nfive"))

    (change,) = preview(client, url)["changes"]

    assert len(change["after"]) > 1
    assert all(len(p.strip().split("\n")) <= 2 for p in texts(change))


def test_split_protections_name_their_new_cue_and_only_chosen_changes_apply(client, tmp_path):
    url = make(client, tmp_path, (1, 13, ENGLISH), (14, 26, ENGLISH))
    cue = cues_of(client, url)[0]
    at = ENGLISH.index("faster")
    locked = client.post(
        f"{url}/cues/{cue['id']}/protections", headers={"If-Match": client.get(url).headers["ETag"]},
        json={"start": at, "end": at + 6, "text": ENGLISH},
    )
    assert locked.status_code == 201, locked.text
    other = cues_of(client, url)[1]

    proposal = preview(client, url)
    applied = apply(client, url, proposal, changeIds=[cue["id"]]).json()["cues"]

    assert applied[-1] == other
    ((holder, held),) = [(c, p) for c in applied for p in c.get("protectedRanges", [])]
    assert holder["id"] != cue["id"] and held["cueId"] == holder["id"]


def test_flagged_protections_survive_a_split():
    lost = {"id": "p_1", "cueId": "c", "row": 0, "start": 500, "end": 505, "text": "gone!", "hash": "h", "flagged": True}
    source = {"id": "c", "start": 0, "end": 10, "text": "alpha bravo", "protectedRanges": [lost]}

    pieces = [
        segmentation._piece_cue(source, segmentation.Piece(*span), index, f"c{index}")
        for index, span in enumerate([(0, 6, 0, 5), (6, 11, 5, 10)])
    ]

    assert [p["id"] for c in pieces for p in c.get("protectedRanges", [])] == ["p_1"]


def test_long_translations_are_warned_and_limits_can_be_saved_without_a_change(client, tmp_path):
    url = make(client, tmp_path, (1, 3, "short line"))
    cues = cues_of(client, url)
    cues[0]["translation"] = "很長的翻譯" * 10
    assert update_project(client, url, json={"cues": cues}).status_code == 200
    limits = {"latinPerLine": 30}

    proposal = preview(client, url, limits=limits)

    assert proposal["changes"] == []
    assert proposal["warnings"][0]["warnings"] == ["translationTooLong"]
    assert apply(client, url, proposal, limits=limits).status_code == 200
    assert preview(client, url)["limits"]["latinPerLine"] == 30
    assert apply(client, url, preview(client, url)).status_code == 422
