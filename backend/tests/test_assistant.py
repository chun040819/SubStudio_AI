"""Project-scoped Assistant conversations (p1-expansion #34)."""

from tests import media_fixtures as media
from tests.project_api import update_project
from tests.test_projects import upload

CUES = [
    (0, 4, "先介紹 LoRA 微調"),
    (4, 8, "接下來是另一種模型"),
    (8, 12, "LoRA 讓成本降低三倍"),
]


def make_project(client, tmp_path, name, cues=CUES):
    project = upload(client, media.speech(tmp_path / f"{name}.mp4")).json()
    url = f"/api/projects/{project['id']}"
    update_project(client, url, json={"cues": [{"start": a, "end": b, "text": t} for a, b, t in cues]})
    return url


def project(client, url):
    return client.get(url).json()


def chat(client, url, title=""):
    reply = client.post(f"{url}/conversations", json={"title": title})
    assert reply.status_code == 201, reply.text
    return f"{url}/conversations/{reply.json()['id']}"


def say(client, url, conversation, text, **fields):
    current = project(client, url)
    body = {"text": text, "revisionId": current["revisionId"], **fields}
    return client.post(f"{conversation}/messages", json=body)


def ids(client, url):
    return [cue["id"] for cue in project(client, url)["cues"]]


def test_search_shows_excerpts_and_a_source_time_to_seek_to(client, tmp_path):
    url = make_project(client, tmp_path, "a")
    conversation = chat(client, url)

    reply = say(client, url, conversation, "找 lora", search={"query": "lora"})

    assert reply.status_code == 201, reply.text
    answer = reply.json()["assistant"]
    assert answer["kind"] == "search" and answer["data"]["total"] == 2
    first, second = answer["targetRefs"]
    assert first["startUs"] == 0 and first["timeBase"] == "source"
    assert first["excerpt"]["text"][first["excerpt"]["from"]:first["excerpt"]["to"]] == "LoRA"
    assert second["startUs"] == 8_000_000
    assert [ref["cueId"] for ref in answer["targetRefs"]] == [ids(client, url)[0], ids(client, url)[2]]


def test_term_search_finds_glossary_variants(client, tmp_path):
    url = make_project(client, tmp_path, "a", [(0, 4, "接下來介紹羅拉微調"), (4, 8, "另一段")])
    client.put(f"{url}/glossary", json={"entries": [{"canonical": "LoRA", "variants": ["羅拉"]}]})
    conversation = chat(client, url)

    literal = say(client, url, conversation, "LoRA", search={"query": "LoRA"}).json()["assistant"]
    term = say(client, url, conversation, "LoRA", search={"query": "LoRA", "mode": "term"}).json()["assistant"]

    assert literal["data"]["total"] == 0
    assert term["data"]["total"] == 1 and term["targetRefs"][0]["matched"] == "羅拉"


def test_conversation_survives_reopening_and_clearing_keeps_edit_history(client, tmp_path):
    url = make_project(client, tmp_path, "a")
    conversation = chat(client, url)
    say(client, url, conversation, "找 LoRA", search={"query": "LoRA"})
    before = project(client, url)

    listed = client.get(f"{url}/conversations").json()["items"]
    assert [(c["title"], c["messageCount"]) for c in listed] == [("找 LoRA", 2)]
    assert "找 LoRA" in listed[0]["summary"]
    messages = client.get(f"{conversation}/messages").json()["items"]
    assert [m["role"] for m in messages] == ["user", "assistant"]
    assert messages[1]["targetRefs"] and messages[0]["revisionId"] == before["revisionId"]

    assert client.delete(conversation).status_code == 204
    after = project(client, url)
    assert client.get(f"{url}/conversations").json()["items"] == []
    assert client.get(f"{conversation}/messages").status_code == 404
    assert after["revisionId"] == before["revisionId"]
    assert after["cues"] == before["cues"] and after.get("history") == before.get("history")


def test_two_projects_never_share_a_conversation(client, tmp_path):
    first = make_project(client, tmp_path, "a")
    second = make_project(client, tmp_path, "b", [(0, 4, "完全不同的內容 LoRA")])
    mine = chat(client, first)
    say(client, first, mine, "找", search={"query": "LoRA"})

    assert client.get(f"{second}/conversations").json()["items"] == []
    assert client.get(mine.replace(first, second) + "/messages").status_code == 404
    other = chat(client, second)
    found = say(client, second, other, "找", search={"query": "LoRA"}).json()["assistant"]
    assert [ref["excerpt"]["text"] for ref in found["targetRefs"]] == ["完全不同的內容 LoRA"]
    assert client.get(f"{first}/conversations").json()["items"][0]["messageCount"] == 2


def test_targets_resolve_in_order_and_never_widen(client, tmp_path):
    url = make_project(client, tmp_path, "a")
    a, b, c = ids(client, url)
    conversation = chat(client, url)

    nothing = say(client, url, conversation, "改成紅色").json()["assistant"]
    assert nothing["kind"] == "needsInput" and nothing["data"]["reason"] == "noTarget"

    playhead = say(client, url, conversation, "改成紅色", playheadUs=5_000_000).json()["assistant"]
    assert playhead["data"]["source"] == "playhead" and [r["cueId"] for r in playhead["targetRefs"]] == [b]

    prior = say(client, url, conversation, "再大一點").json()["assistant"]
    assert prior["data"]["source"] == "prior" and [r["cueId"] for r in prior["targetRefs"]] == [b]

    selected = say(client, url, conversation, "x", scope={"cueIds": [a, c]}, playheadUs=5_000_000).json()["assistant"]
    assert selected["data"]["source"] == "selection" and len(selected["targetRefs"]) == 2

    text = project(client, url)["cues"][0]["text"]
    ranged = say(client, url, conversation, "x", scope={"textRange": {"cueId": a, "start": 3, "end": 7, "text": text[3:7]}}).json()["assistant"]
    assert ranged["data"]["source"] == "selectedText"

    explicit = say(client, url, conversation, "x", target={"cueIds": [c]}, scope={"cueIds": [a]}).json()["assistant"]
    assert explicit["data"]["source"] == "explicit" and [r["cueId"] for r in explicit["targetRefs"]] == [c]

    window = say(client, url, conversation, "x", scope={"interval": {"startUs": 3_000_000, "endUs": 5_000_000, "timeBase": "source"}}).json()["assistant"]
    assert [r["cueId"] for r in window["targetRefs"]] == [a, b]


def test_ambiguous_follow_up_asks_instead_of_guessing(client, tmp_path):
    url = make_project(client, tmp_path, "a")
    conversation = chat(client, url)
    say(client, url, conversation, "找 LoRA", search={"query": "LoRA"})

    follow = say(client, url, conversation, "把它改成紅色", playheadUs=5_000_000).json()["assistant"]

    assert follow["kind"] == "needsInput" and follow["data"]["reason"] == "ambiguousPrior"
    assert len(follow["targetRefs"]) == 2
    picked = say(client, url, conversation, "第二句", scope={"cueIds": [ids(client, url)[2]]}).json()["assistant"]
    assert picked["kind"] == "target" and picked["data"]["count"] == 1
    assert say(client, url, conversation, "再來").json()["assistant"]["data"]["source"] == "prior"


def test_prior_target_is_rechecked_against_current_cues(client, tmp_path):
    url = make_project(client, tmp_path, "a")
    a, b, _ = ids(client, url)
    conversation = chat(client, url)
    say(client, url, conversation, "x", scope={"cueIds": [b]})
    cues = project(client, url)["cues"]
    cues[1]["text"] = "已被手動改過"
    update_project(client, url, json={"cues": cues})

    follow = say(client, url, conversation, "改成紅色").json()["assistant"]

    assert follow["data"]["reason"] == "stalePrior" and follow["data"]["affectedIds"] == [b]
    stale = say(client, url, conversation, "x", scope={"textRange": {"cueId": a, "start": 0, "end": 2, "text": "不對"}}).json()["assistant"]
    assert stale["data"]["reason"] == "staleSelection"
    gone = say(client, url, conversation, "x", target={"cueIds": ["c_missing"]}).json()["assistant"]
    assert gone["data"]["reason"] == "staleTarget"


def test_switching_drafts_does_not_carry_the_old_target(client, tmp_path):
    url = make_project(client, tmp_path, "a")
    _, b, _ = ids(client, url)
    first = client.post(f"{url}/drafts", json={"name": "A"}).json()
    conversation = chat(client, url)
    one = say(client, url, conversation, "x", scope={"cueIds": [b]}).json()
    assert one["user"]["draftId"] == first["activeDraftId"]

    second = client.post(f"{url}/drafts", json={"name": "B"}).json()
    assert second["activeDraftId"] != first["activeDraftId"]
    turn = say(client, url, conversation, "改成紅色").json()

    assert turn["context"]["draftChanged"] and turn["context"]["draft"]["name"] == "B"
    assert turn["assistant"]["data"]["reason"] == "draftChanged" and turn["assistant"]["targetRefs"] == []
    assert turn["assistant"]["draftId"] == second["activeDraftId"]
    assert say(client, url, conversation, "改成紅色").json()["assistant"]["data"]["reason"] == "noTarget"
    assert say(client, url, conversation, "x", draftId="draft_other").status_code == 422


def test_stale_revision_is_refused_and_bad_scope_is_422(client, tmp_path):
    url = make_project(client, tmp_path, "a")
    conversation = chat(client, url)
    body = {"text": "hi", "revisionId": "r_old"}

    assert client.post(f"{conversation}/messages", json=body).status_code == 412
    current = project(client, url)["revisionId"]
    both = {"text": "hi", "revisionId": current, "scope": {"all": True, "cueIds": ["x"]}}
    assert client.post(f"{conversation}/messages", json=both).status_code == 422
    assert client.post(f"{conversation}/messages", json={"text": " ", "revisionId": current}).status_code == 422
    assert client.post(f"{conversation}/messages", json={**body, "revisionId": current, "tool": "sql"}).status_code == 422
    assert len(client.get(f"{conversation}/messages").json()["items"]) == 0


def test_empty_search_after_a_draft_switch_drops_the_old_target(client, tmp_path):
    url = make_project(client, tmp_path, "a")
    _, b, _ = ids(client, url)
    client.post(f"{url}/drafts", json={"name": "A"})
    conversation = chat(client, url)
    say(client, url, conversation, "x", scope={"cueIds": [b]})
    client.post(f"{url}/drafts", json={"name": "B"})

    say(client, url, conversation, "找", search={"query": "不存在的詞"})

    assert say(client, url, conversation, "改成紅色").json()["assistant"]["data"]["reason"] == "noTarget"


def test_simultaneous_sends_in_one_conversation_are_serialized(client, tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    url = make_project(client, tmp_path, "a")
    a, b, c = ids(client, url)
    conversation = chat(client, url)
    revision = project(client, url)["revisionId"]

    def send(cue):
        body = {"text": f"選 {cue}", "revisionId": revision, "scope": {"cueIds": [cue]}}
        return client.post(f"{conversation}/messages", json=body)

    with ThreadPoolExecutor(max_workers=3) as pool:
        replies = list(pool.map(send, [a, b, c]))

    assert [reply.status_code for reply in replies] == [201, 201, 201]
    listed = client.get(f"{conversation}/messages").json()["items"]
    assert [m["ordinal"] for m in listed] == [1, 2, 3, 4, 5, 6]
    # The last message to commit leaves its own target, never a mix of several.
    last = listed[-1]["targetRefs"]
    follow = say(client, url, conversation, "再來").json()["assistant"]
    assert follow["data"]["source"] == "prior" and [r["cueId"] for r in follow["targetRefs"]] == [r["cueId"] for r in last]


def many(count=30):
    return [(i, i + 1, f"LoRA 第 {i} 句") for i in range(count)]


def test_a_follow_up_can_pick_from_every_hit_of_a_long_search(client, tmp_path):
    url = make_project(client, tmp_path, "a", many())
    conversation = chat(client, url)
    searched = say(client, url, conversation, "找 LoRA", search={"query": "LoRA"}).json()["assistant"]
    assert searched["data"]["total"] == 30 and searched["data"]["truncated"] and len(searched["targetRefs"]) == 20

    follow = say(client, url, conversation, "把它改成紅色").json()["assistant"]
    assert follow["data"]["reason"] == "ambiguousPrior" and follow["data"]["candidateTotal"] == 30

    page = client.get(f"{conversation}/target", params={"after": 20, "limit": 20}).json()
    assert page["total"] == 30 and page["nextOffset"] is None and len(page["items"]) == 10
    assert page["items"][0]["matched"] == "LoRA" and page["items"][0]["excerpt"]["to"] > page["items"][0]["excerpt"]["from"]
    late = page["items"][-1]["cueId"]
    assert late == ids(client, url)[29]

    picked = say(client, url, conversation, "這句", scope={"cueIds": [late]}).json()["assistant"]
    assert picked["kind"] == "target" and picked["data"]["count"] == 1
    assert client.get(f"{conversation}/target").json()["total"] == 1


def test_the_whole_project_target_survives_a_draft_switch_and_cue_edits(client, tmp_path):
    url = make_project(client, tmp_path, "a")
    client.post(f"{url}/drafts", json={"name": "A"})
    conversation = chat(client, url)
    say(client, url, conversation, "全部", scope={"all": True})
    client.post(f"{url}/drafts", json={"name": "B"})
    cues = project(client, url)["cues"]
    cues[1]["text"] = "已被手動改過"
    cues.append({"start": 12, "end": 14, "text": "新增的一句"})
    update_project(client, url, json={"cues": cues})

    turn = say(client, url, conversation, "改成紅色").json()["assistant"]

    assert turn["kind"] == "target" and turn["data"]["source"] == "prior" and turn["data"]["count"] == 4
    assert say(client, url, conversation, "x", search={"query": "不存在的詞"}).status_code == 201
    assert say(client, url, conversation, "再來").json()["assistant"]["data"]["count"] == 4


def test_the_chat_picker_lists_a_summary_per_conversation(client, tmp_path):
    url = make_project(client, tmp_path, "a")
    conversation = chat(client, url)
    say(client, url, conversation, "找 LoRA", search={"query": "LoRA"})

    items = client.get(f"{url}/conversations").json()["items"]

    assert items[0]["summary"].startswith("找 LoRA") and items[0]["title"] == "找 LoRA"
