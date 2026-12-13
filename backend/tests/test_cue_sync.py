from app import projectdb
from tests.media_fixtures import long_video
from tests.test_draft_commit import commit, preview
from tests.test_projects import upload
from tests.test_timeline import apply, micros, stage, undo

TEXT = "alpha beta gamma delta"


def words(*pairs):
    return [{"text": text, "start": start, "end": end} for text, start, end in pairs]


WORDS = words(("alpha", 20, 21), ("beta", 21, 22), ("gamma", 22, 23), ("delta", 23, 24))


def project_with(client, settings, tmp_path, cues):
    """A one-minute Project holding `cues`, including word times the public API does not accept."""
    project = upload(client, long_video(tmp_path / "minute.mp4", 1)).json()
    projectdb.write_fields(settings.data_dir / "projects" / project["id"] / "project.db", {"cues": cues})
    url = f"/api/projects/{project['id']}"
    return url, client.get(url).json()


def cue(id_, start, end, text, translation=None, **extra):
    return {"id": id_, "start": start, "end": end, "text": text, "translation": translation, **extra}


def synced(client, url):
    return {entry["cueId"]: entry for entry in client.get(f"{url}/timeline/cues").json()["cues"]}


def test_cuts_before_inside_and_across_cues(client, settings, tmp_path):
    url, project = project_with(client, settings, tmp_path, [
        cue("a", 2, 4, "inside the cut", "切除"),
        cue("b", 20, 24, TEXT, "甲乙丙丁", words=WORDS),
        cue("c", 30, 32, "after the cut", "之後"),
        cue("d", 8, 12, "straddles an edge", "跨越"),
    ])
    assert all(entry["status"] == "kept" for entry in synced(client, url).values())

    # Cut inside a, across the edge of d, and one word of b.
    apply(client, url, "remove", [micros(1, 5), micros(10, 12), micros(22, 23)], timeBase="source")
    result = synced(client, url)

    assert result["a"]["hidden"] and result["a"]["status"] == "removed" and result["a"]["preview"] is None
    # A Cue after a cut keeps its text and Translation; only its time moves.
    assert result["c"]["status"] == "kept" and result["c"]["translation"] == "之後"
    assert result["c"]["preview"] == {"startUs": 30_000_000 - 7_000_000, "endUs": 32_000_000 - 7_000_000}
    # Text with no word times is ambiguous: review it and leave it untouched.
    assert result["d"]["review"] and result["d"]["reasons"] == ["AMBIGUOUS_TEXT"]
    assert result["d"]["text"] == "straddles an edge"
    # Removing a middle word splits the Cue around it.
    assert result["b"]["status"] == "split" and result["b"]["text"] == "alpha beta delta"
    # Only the split Cue's Translation is flagged; no text or time is rewritten.
    stale = [{**c, "translationStale": True} if c["id"] == "b" else c for c in project["cues"]]
    assert client.get(url).json()["cues"] == stale


def test_trimmed_edge_keeps_surviving_speech_and_marks_translation_stale(client, settings, tmp_path):
    url, project = project_with(client, settings, tmp_path, [cue("b", 20, 24, TEXT, "甲乙丙丁", words=WORDS)])
    plan, draft = stage(client, url, "remove", [micros(23, 24)], timeBase="source")
    reviewed = preview(client, plan, draft, ["timeline"])
    [entry] = reviewed["cueSync"]
    assert entry["status"] == "trimmed" and entry["text"] == "alpha beta gamma"
    assert entry["segmentationChanged"] and entry["translation"] == "甲乙丙丁" and entry["translationStale"]
    assert entry["preview"] == {"startUs": 20_000_000, "endUs": 23_000_000}
    assert "CUE_REVIEW_REQUIRED" not in reviewed["warnings"]
    # Previewing changes nothing.
    assert client.get(url).json()["revisionId"] == project["revisionId"]

    done = commit(client, plan, reviewed["identity"])
    assert done.status_code == 200, done.text
    after = client.get(url).json()["cues"][0]
    assert after["text"] == TEXT and after["start"] == 20 and after["end"] == 24
    assert after["translation"] == "甲乙丙丁" and after["translationStale"] is True

    undone = undo(client, url, done.json()["revisionId"])
    assert undone["cues"] == project["cues"]
    assert synced(client, url)["b"]["status"] == "kept"


def test_silence_only_cut_keeps_text_and_translation_fresh(client, settings, tmp_path):
    url, _ = project_with(client, settings, tmp_path, [cue("b", 19, 25, TEXT, "甲乙丙丁", words=WORDS)])
    apply(client, url, "remove", [micros(24.5, 25)], timeBase="source")
    entry = synced(client, url)["b"]
    assert entry["status"] == "trimmed" and entry["text"] == TEXT
    assert not entry["segmentationChanged"] and not entry["translationStale"]
    assert client.get(url).json()["cues"][0]["translationStale"] is False


def test_partial_word_and_unreliable_words_need_review(client, settings, tmp_path):
    url, _ = project_with(client, settings, tmp_path, [
        cue("p", 20, 24, TEXT, words=WORDS),
        cue("u", 30, 34, TEXT, words=words(("alpha", 30, 31), ("wrong", 31, 32))),
    ])
    apply(client, url, "remove", [micros(21.5, 22.5), micros(31.5, 33)], timeBase="source")
    result = synced(client, url)
    assert result["p"]["review"] and result["p"]["reasons"] == ["PARTIAL_WORD", "PARTIAL_WORD"]
    assert result["u"]["review"] and result["u"]["reasons"] == ["AMBIGUOUS_TEXT"]


def test_protected_text_follows_trim_or_blocks_it(client, settings, tmp_path):
    protected = {"id": "p1", "cueId": "b", "row": 0, "start": 11, "end": 16, "text": "gamma", "hash": "x",
                 "flagged": False}
    url, _ = project_with(client, settings, tmp_path, [
        cue("b", 20, 24, TEXT, words=WORDS, protectedRanges=[protected]),
        cue("e", 30, 34, TEXT, words=[{**w, "start": w["start"] + 10, "end": w["end"] + 10} for w in WORDS],
            protectedRanges=[{**protected, "cueId": "e", "row": 1, "start": 17, "end": 22, "text": "delta"}]),
    ])
    apply(client, url, "remove", [micros(20, 21), micros(33, 34)], timeBase="source")
    result = synced(client, url)
    assert result["b"]["text"] == "beta gamma delta"
    assert [(p["start"], p["end"]) for p in result["b"]["protectedRanges"]] == [(5, 10)]
    assert result["e"]["review"] and result["e"]["reasons"] == ["PROTECTED_TEXT_CUT"]
    assert result["e"]["text"] == TEXT
