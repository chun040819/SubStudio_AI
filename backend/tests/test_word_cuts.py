"""Words from forced alignment, projected across cuts (p1-expansion #16)."""

from itertools import pairwise
from random import Random

from app import cuesync, timeline
from tests.media_fixtures import long_video
from tests.project_api import update_project
from tests.test_draft_commit import commit, preview
from tests.test_job_checkpoints import wait_for_job
from tests.test_cue_sync import TEXT as STORED_TEXT, WORDS, cue as stored_cue, project_with, synced
from tests.test_projects import upload
from tests.test_timeline import apply, micros, stage, undo

TEXT = "alpha beta gamma delta"


def aligned_project(client, gateway, tmp_path, text=TEXT, words=None, translation=None):
    """A one-minute Project with one Cue at 20–24 s, aligned through the public API."""
    project = upload(client, long_video(tmp_path / "minute.mp4", 1)).json()
    url = f"/api/projects/{project['id']}"
    update_project(client, url, json={"cues": [{"start": 20, "end": 24, "text": text, "translation": translation}]})
    current = client.get(url)
    cue_id = current.json()["cues"][0]["id"]
    gateway.align_reply = {"words": words} if words else None
    reply = client.post(f"{url}/cues/{cue_id}/alignment", headers={"If-Match": current.headers["ETag"]}, json={})
    assert reply.json()["status"] == "aligned", reply.text
    return url, cue_id


def spoken(word, start, end):
    return {"word": word, "start": start, "end": end}


def times(item):
    return tuple(item[base][edge] / 1_000_000 for base in ("source", "preview") for edge in ("startUs", "endUs"))


def test_retained_words_keep_source_anchors_and_move_in_preview(client, gateway, tmp_path):
    url, cue_id = aligned_project(client, gateway, tmp_path)
    apply(client, url, "remove", [micros(10, 15)], timeBase="source")

    entry = synced(client, url)[cue_id]

    assert entry["status"] == "kept"
    [part] = entry["parts"]
    assert part["text"] == TEXT
    assert [w["text"] for w in part["words"]] == TEXT.split()
    assert times(part["words"][0]) == (20, 21, 15, 16)
    assert [part["text"][w["from"]:w["to"]] for w in part["words"]] == TEXT.split()


def test_removing_a_middle_word_splits_the_cue_once(client, gateway, tmp_path):
    url, cue_id = aligned_project(client, gateway, tmp_path, translation="甲乙丙丁")
    before = client.get(url).json()
    apply(client, url, "remove", [micros(22, 23)], timeBase="source")

    entry = synced(client, url)[cue_id]

    assert entry["status"] == "split" and not entry["review"]
    assert entry["text"] == "alpha beta delta"
    assert entry["translation"] == "甲乙丙丁" and entry["translationStale"]
    first, second = entry["parts"]
    assert (first["text"], second["text"]) == ("alpha beta", "delta")
    assert times(first) == (20, 22, 20, 22)
    assert times(second) == (23, 24, 22, 23)
    assert [second["text"][w["from"]:w["to"]] for w in second["words"]] == ["delta"]
    after = client.get(url).json()
    assert after["cues"][0]["text"] == TEXT and after["cues"][0]["translationStale"] is True

    restored = undo(client, url, after["revisionId"])
    assert restored["cues"] == before["cues"]
    assert synced(client, url)[cue_id]["status"] == "kept"


def test_exact_joins_and_repeated_cuts(client, gateway, tmp_path):
    url, cue_id = aligned_project(client, gateway, tmp_path)
    apply(client, url, "remove", [micros(21, 22)], timeBase="source")
    once = synced(client, url)[cue_id]
    assert [p["text"] for p in once["parts"]] == ["alpha", "gamma delta"]
    assert times(once["parts"][1]) == (22, 24, 21, 23)
    revision = client.get(url).json()["revisionId"]

    # The second cut is given in Preview Time, right at the first one's join: it is "gamma".
    apply(client, url, "remove", [micros(21, 22)])
    twice = synced(client, url)[cue_id]
    assert twice["text"] == "alpha delta"
    assert [p["text"] for p in twice["parts"]] == ["alpha", "delta"]
    assert times(twice["parts"][1]) == (23, 24, 21, 22)

    undo(client, url, client.get(url).json()["revisionId"])
    assert synced(client, url)[cue_id] == once
    assert revision != client.get(url).json()["revisionId"]


def test_punctuation_stays_with_its_word(client, gateway, tmp_path):
    text = "Hello, (brave) new world!"
    url, cue_id = aligned_project(client, gateway, tmp_path, text=text, words=[
        spoken("Hello", 0, 1), spoken("brave", 1, 2), spoken("new", 2, 3), spoken("world", 3, 4),
    ])
    apply(client, url, "remove", [micros(19, 20)], timeBase="source")
    assert synced(client, url)[cue_id]["text"] == text

    apply(client, url, "remove", [micros(22, 23)], timeBase="source")
    entry = synced(client, url)[cue_id]
    assert [p["text"] for p in entry["parts"]] == ["Hello, (brave)", "world!"]


def test_cjk_words_split_without_added_spaces(client, gateway, tmp_path):
    url, cue_id = aligned_project(client, gateway, tmp_path, text="我們今天開會", words=[
        spoken("我們", 0, 1), spoken("今天", 1, 2), spoken("開會", 2, 4),
    ])
    apply(client, url, "remove", [micros(21, 22)], timeBase="source")
    entry = synced(client, url)[cue_id]
    assert entry["text"] == "我們開會"
    assert [p["text"] for p in entry["parts"]] == ["我們", "開會"]


def test_a_partial_word_or_a_stale_alignment_needs_review(client, gateway, tmp_path):
    url, cue_id = aligned_project(client, gateway, tmp_path)
    apply(client, url, "remove", [micros(21.5, 22)], timeBase="source")
    partial = synced(client, url)[cue_id]
    assert partial["review"] and partial["reasons"] == ["PARTIAL_WORD"]
    assert partial["text"] == TEXT and partial["parts"] == []

    cue = client.get(url).json()["cues"][0]
    update_project(client, url, json={"cues": [{**cue, "text": "alpha beta gamma DELTA"}]})
    stale = synced(client, url)[cue_id]
    assert stale["review"] and stale["reasons"] == ["AMBIGUOUS_TEXT"] and stale["parts"] == []


def test_no_retained_speech_is_lost_or_duplicated():
    names = [f"w{i}" for i in range(8)]
    text = " ".join(names)
    cue = {"id": "c", "start": 10, "end": 18, "text": text, "translation": None,
           "words": [{"text": n, "start": 10 + i, "end": 11 + i} for i, n in enumerate(names)]}
    random = Random(16)
    for _ in range(300):
        # Cuts fall on half seconds, so each one-second word is two slots.
        spans = [(start, start + random.randint(1, 4)) for start in random.sample(range(18, 36), random.randint(1, 4))]
        removed = {slot for start, end in spans for slot in range(start, end)}
        cuts = [{"start": start / 2, "end": end / 2} for start, end in spans]
        entry = cuesync.sync_cue(cue, timeline.Timeline(60, cuts))
        lost = [len(removed & {20 + 2 * i, 21 + 2 * i}) for i in range(len(names))]
        intact = [name for name, slots in zip(names, lost) if slots == 0]
        if 1 in lost:
            assert entry["status"] == "review", cuts
            continue
        projected = [w["text"] for part in entry["parts"] for w in part["words"]]
        assert projected == intact, cuts
        assert " ".join(part["text"] for part in entry["parts"]).split() == intact, cuts
        assert all(
            left["preview"]["endUs"] <= right["preview"]["startUs"] for left, right in pairwise(entry["parts"])
        ), cuts


def test_protected_text_reaching_into_removed_space_needs_review(client, settings, tmp_path):
    protected = {"id": "p1", "cueId": "b", "row": 0, "start": 6, "end": 11, "text": "beta ", "hash": "x",
                 "flagged": False}
    url, _ = project_with(client, settings, tmp_path, [
        stored_cue("b", 20, 24, STORED_TEXT, words=WORDS, protectedRanges=[protected]),
    ])
    apply(client, url, "remove", [micros(22, 24)], timeBase="source")
    entry = synced(client, url)["b"]
    assert entry["review"] and entry["reasons"] == ["PROTECTED_TEXT_CUT"]


def test_an_unrelated_cut_leaves_a_fixed_translation_fresh(client, gateway, tmp_path):
    url, _ = aligned_project(client, gateway, tmp_path, translation="甲乙丙丁")
    apply(client, url, "remove", [micros(22, 23)], timeBase="source")
    cue = client.get(url).json()["cues"][0]
    assert cue["translationStale"]
    update_project(client, url, json={"cues": [{**cue, "translation": "甲乙丁", "translationStale": False}]})
    assert client.get(url).json()["cues"][0]["translationStale"] is False

    apply(client, url, "remove", [micros(0, 5)], timeBase="source")

    assert client.get(url).json()["cues"][0]["translationStale"] is False
    assert synced(client, url)[cue["id"]]["translationStale"] is False


def test_a_translation_committed_with_the_cut_that_trims_its_cue_is_stale(client, gateway, tmp_path):
    url, cue_id = aligned_project(client, gateway, tmp_path)
    plan, draft = stage(client, url, "remove", [micros(23, 24)], timeBase="source")
    job = client.post(f"{url}/jobs", json={"type": "translate", "params": {"target": "ja"}, "draftId": draft["id"]})
    wait_for_job(client, f"/api/jobs/{job.json()['jobId']}", "done")
    draft = client.get(f"{url}/drafts").json()["drafts"][-1]
    reviewed = preview(client, plan, draft, ["timeline", "translations"])
    assert commit(client, plan, reviewed["identity"]).status_code == 200

    assert client.get(url).json()["cues"][0]["translationStale"] is True
    assert synced(client, url)[cue_id]["translationStale"] is True
