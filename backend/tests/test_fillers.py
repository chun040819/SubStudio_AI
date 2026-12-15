"""Review filler Cut Candidates without changing the Project (p1-expansion #32)."""

from tests.project_api import update_project
from tests.test_cue_sync import cue, project_with
from tests.test_timeline import apply, micros
from tests.test_word_cuts import aligned_project, spoken


def detect(client, url, **options):
    response = client.post(f"{url}/fillers", json=options)
    assert response.status_code == 200, response.text
    return response.json()


def test_repeated_aligned_fillers_can_be_previewed_as_one_cut(client, gateway, tmp_path):
    url, cue_id = aligned_project(client, gateway, tmp_path, text="um, um, let's start", words=[
        spoken("um", 0, 0.5), spoken("um", 0.5, 1),
        spoken("let's", 1, 2), spoken("start", 2, 4),
    ], translation="開始吧")
    before = client.get(url).json()

    found = detect(client, url)
    assert [(item["term"], item["repeated"], item["reason"]) for item in found["candidates"]] == [
        ("um", True, None), ("um", True, None),
    ]
    assert client.get(url).json() == before

    reviewed = detect(client, url, selectedIds=[item["id"] for item in found["candidates"]],
                      revisionId=found["revisionId"])
    assert reviewed["impact"]["sourceRangesUs"] == [[20_000_000, 21_000_000]]
    assert reviewed["impact"]["afterDurationUs"] == 59_000_000
    [entry] = reviewed["impact"]["cues"]
    assert (entry["cueId"], entry["text"], entry["translationStale"]) == (cue_id, "let's start", True)
    assert client.get(url).json() == before


def test_context_and_missing_alignment_keep_automatic_cuts_blocked(client, settings, tmp_path):
    url, _ = project_with(client, settings, tmp_path, [
        cue("a", 1, 3, "我想買那個產品"),
        cue("b", 3, 5, "這就是我們的結論"),
        cue("c", 5, 7, "嗯，呃，自訂詞，今天開會"),
    ])
    report = detect(client, url, terms=["自訂詞", "那個產品", "就是我們的"])
    assert [(item["term"], item["reason"], item["range"]) for item in report["candidates"]] == [
        (term, "ALIGNMENT_REQUIRED", None) for term in ("嗯", "呃", "自訂詞")
    ]
    response = client.post(f"{url}/fillers/draft", headers={"Idempotency-Key": "blocked"}, json={
        "revisionId": report["revisionId"], "selectedIds": [report["candidates"][0]["id"]], "name": "Fillers",
    })
    assert response.status_code == 422
    assert client.get(f"{url}/drafts").json()["drafts"] == []


def test_partial_word_and_partial_existing_cut_are_blocked(client, gateway, tmp_path):
    url, _ = aligned_project(client, gateway, tmp_path, text="嗯好 呃 可以", words=[
        spoken("嗯好", 0, 1), spoken("呃", 1, 2), spoken("可以", 2, 4),
    ])
    apply(client, url, "remove", [micros(21, 21.5)], timeBase="source")
    assert [(item["term"], item["reason"], item["range"]) for item in detect(client, url)["candidates"]] == [
        ("嗯", "PARTIAL_WORD", None), ("呃", "PARTIAL_WORD", None),
    ]


def test_stage_creates_a_separate_draft_against_the_reviewed_revision(client, gateway, tmp_path):
    url, _ = aligned_project(client, gateway, tmp_path, text="呃 可以", words=[
        spoken("呃", 0, 1), spoken("可以", 1, 4),
    ])
    existing = client.post(f"{url}/drafts", json={"name": "Other edits"}).json()["drafts"][0]
    report = detect(client, url)
    request = {"revisionId": report["revisionId"], "selectedIds": [report["candidates"][0]["id"]], "name": "Fillers"}
    headers = {"Idempotency-Key": "stage-fillers"}
    response = client.post(f"{url}/fillers/draft", headers=headers, json=request)
    assert response.status_code == 201, response.text
    state = response.json()
    assert existing in state["drafts"]
    staged = next(draft for draft in state["drafts"] if draft["id"] == state["activeDraftId"])
    assert staged["timelineStep"]["action"] == "remove"
    assert staged["timelineStep"]["sourceRangesUs"] == [[20_000_000, 21_000_000]]
    assert client.get(f"{url}/timeline").json()["cutIntervals"] == []
    update_project(client, url, json={"name": "New revision"})
    assert client.post(f"{url}/fillers/draft", headers=headers, json=request).json() == state
    assert client.post(f"{url}/fillers/draft", headers=headers, json=request | {"name": "Changed"}).status_code == 409
    assert client.post(f"{url}/fillers/draft", headers={"Idempotency-Key": "stale"}, json=request).status_code == 409
    assert client.get(f"{url}/drafts").json() == state

    current = client.get(url).json()
    revalidate = f"{url}/drafts/{staged['id']}/revalidate"
    response = client.post(revalidate, headers={"Idempotency-Key": "unchanged-speech"}, json={
        "expectedDraftVersion": staged["version"], "currentRevision": current["revisionId"],
    })
    assert response.status_code == 200, response.text
    staged = next(draft for draft in response.json()["drafts"] if draft["id"] == staged["id"])

    [old_cue] = current["cues"]
    update_project(client, url, json={"cues": [{**old_cue, "text": "對 可以"}]})
    response = client.post(revalidate, headers={"Idempotency-Key": "changed-speech"}, json={
        "expectedDraftVersion": staged["version"], "currentRevision": client.get(url).json()["revisionId"],
    })
    assert response.status_code == 409, response.text
    assert client.get(f"{url}/timeline").json()["cutIntervals"] == []


def test_contextual_repetitions_and_graphemes_do_not_offer_unsafe_ranges(client, gateway, tmp_path):
    url, _ = aligned_project(client, gateway, tmp_path, text="那個那個我們繼續", words=[
        spoken("那個", 0, 0.5), spoken("那個", 0.5, 1), spoken("我們繼續", 1, 4),
    ])
    assert [(item["term"], item["repeated"], item["reason"], item["range"])
            for item in detect(client, url)["candidates"]] == [
        ("那個", True, "CONTEXT_REQUIRED", None), ("那個", True, "CONTEXT_REQUIRED", None),
    ]

    url, _ = aligned_project(client, gateway, tmp_path, text="嗯\u200d可以", words=[
        spoken("嗯", 0, 1), spoken("可以", 1, 4),
    ])
    assert detect(client, url)["candidates"] == []
