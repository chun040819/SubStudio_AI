import httpx2
import pytest

from app import alignment
from app.gateway import GatewayError
from tests.project_api import mock_ai_provider, set_ai_grant, update_project
from tests.test_generate import new_project


def cue_project(client, tmp_path, text="hello 世界 world"):
    project = new_project(client, tmp_path)
    path = f"/api/projects/{project['id']}"
    assert update_project(client, path, json={"cues": [{"start": 1, "end": 3, "text": text}]}).status_code == 200
    return path, client.get(path)


def align(client, path, project, **body):
    cue = project.json()["cues"][0]
    return client.post(
        f"{path}/cues/{cue['id']}/alignment", headers={"If-Match": project.headers["ETag"]}, json=body
    )


def states(client, path):
    return client.get(f"{path}/alignment").json()["cues"]


def test_valid_alignment_binds_word_times_to_the_exact_text(client, gateway, tmp_path):
    path, project = cue_project(client, tmp_path)
    gateway.align_reply = {"words": [
        {"word": "hello", "start": 0, "end": 0.5, "confidence": 0.9},
        {"word": "世界", "start": 0.5, "end": 1.2, "confidence": 0.8},
        {"word": "world", "start": 1.2, "end": 2.0},
    ]}

    result = align(client, path, project, language="en")

    assert result.status_code == 200, result.text
    assert result.json()["status"] == "aligned"
    assert gateway.align_requests == [("hello 世界 world", "en", pytest.approx(2.0))]
    cue_id = project.json()["cues"][0]["id"]
    state = states(client, path)[cue_id]
    assert (state["status"], state["fineCuts"]) == ("aligned", True)
    assert [(w["text"], w["start"], w["end"], w["from"], w["to"]) for w in state["words"]] == [
        ("hello", 1.0, 1.5, 0, 5), ("世界", 1.5, 2.2, 6, 8), ("world", 2.2, 3.0, 9, 14),
    ]


@pytest.mark.parametrize("words,reason", [
    ([{"word": "hello", "start": 0, "end": 1}, {"word": "there", "start": 1, "end": 2}], "differ"),
    ([{"word": "hello", "start": 0, "end": 1}], "do not cover"),
    ([{"word": "hello", "start": 1, "end": 1}], "interval"),
    ([{"word": "hello", "start": 0, "end": 9}], "interval"),
    ([{"word": "hello", "start": float("nan"), "end": 1}], "invalid time"),
    ([{"word": "hello", "start": 0, "end": 1}, {"word": "world", "start": 0.2, "end": 1.5}], "overlapping"),
    ([{"word": "hello", "start": 0, "end": 1, "confidence": 0.1}, {"word": "world", "start": 1, "end": 2}], "not reliable"),
    ([], "no usable words"),
])
def test_bad_alignments_fall_back_to_static_and_block_fine_cuts(client, gateway, tmp_path, words, reason):
    path, project = cue_project(client, tmp_path, text="hello world")
    gateway.align_reply = {"words": words}

    result = align(client, path, project).json()

    assert (result["status"], result["fineCuts"]) == ("fallback", False)
    assert reason in result["reason"]
    state = next(iter(states(client, path).values()))
    assert (state["status"], state["fineCuts"], state["words"]) == ("fallback", False, [])


def test_provider_failure_reports_the_fallback_and_stores_nothing(client, gateway, tmp_path):
    path, project = cue_project(client, tmp_path)
    gateway.align_error = GatewayError("Cannot reach the iAI gateway")

    result = align(client, path, project).json()

    assert result == {"status": "fallback", "reason": "Cannot reach the iAI gateway", "fineCuts": False}
    state = next(iter(states(client, path).values()))
    assert (state["status"], state["fineCuts"]) == ("fallback", False)


def test_editing_the_text_makes_the_alignment_stale_and_blocks_fine_cuts(client, gateway, tmp_path):
    path, project = cue_project(client, tmp_path, text="hello world")
    assert align(client, path, project).json()["status"] == "aligned"
    cue = client.get(path).json()["cues"][0]
    assert update_project(client, path, json={"cues": [{**cue, "text": "hello there"}]}).status_code == 200

    state = next(iter(states(client, path).values()))

    assert (state["status"], state["fineCuts"]) == ("stale", False)
    assert "text" in state["reason"]
    report = client.get(f"{path}/analysis").json()
    assert report["staleIds"]["alignment"] == [cue["id"]]


def test_moving_a_cue_makes_the_alignment_stale(client, gateway, tmp_path):
    path, project = cue_project(client, tmp_path, text="hello world")
    align(client, path, project)
    cue = client.get(path).json()["cues"][0]
    update_project(client, path, json={"cues": [{**cue, "start": 1.5}]})

    state = next(iter(states(client, path).values()))

    assert (state["status"], state["fineCuts"]) == ("stale", False)


def test_alignment_needs_a_current_revision_and_an_existing_cue(client, gateway, tmp_path):
    path, project = cue_project(client, tmp_path)
    cue_id = project.json()["cues"][0]["id"]

    assert client.post(f"{path}/cues/{cue_id}/alignment", json={}).status_code == 428
    assert client.post(f"{path}/cues/missing/alignment", headers={"If-Match": project.headers["ETag"]}, json={}).status_code == 404
    assert client.post(f"{path}/cues/{cue_id}/alignment", headers={"If-Match": '"old"'}, json={}).status_code == 412


def test_alignment_is_configured_independently_and_is_not_probeable(client):
    tasks = {item["task"]: item for item in client.get("/api/providers").json()["tasks"]}
    assert tasks["alignment"]["model"] == "Aligner"
    assert tasks["alignment"]["capabilities"] == {}
    assert client.put("/api/providers/alignment", json={"model": "Other"}).json()["model"] == "Other"
    assert client.post("/api/providers/alignment/probe").status_code == 422


def test_external_audio_and_text_need_grants_before_anything_is_sent(client, settings, tmp_path, monkeypatch):
    sent = []

    def respond(request):
        sent.append(request.url.path)
        return httpx2.Response(200, json={"words": [{"word": "hi", "start": 0, "end": 1, "confidence": 0.9}]})

    mock_ai_provider(settings, monkeypatch, respond)
    path, project = cue_project(client, tmp_path, text="hi")

    denied = align(client, path, project).json()
    assert denied["status"] == "fallback" and "Allow" in denied["reason"]
    assert sent == []

    set_ai_grant(client, f"{path}/ai", "alignment", "audio")
    assert sent == []
    still_denied = align(client, path, project).json()
    assert "subtitleText" in still_denied["reason"] and sent == []

    set_ai_grant(client, f"{path}/ai", "alignment", "subtitleText")
    granted = align(client, path, project).json()
    assert granted["status"] == "aligned"
    assert sent == ["/v1/audio/alignments"]


def test_validate_keeps_whitespace_flexible_but_text_exact():
    words = [{"word": "a", "start": 0, "end": 1}, {"word": "b", "start": 1, "end": 2}]
    assert [w["from"] for w in alignment.validate("a   b", words, 2, 0)] == [0, 4]
    with pytest.raises(alignment.Rejected):
        alignment.validate("a B", words, 2, 0)


def test_punctuation_the_aligner_dropped_does_not_reject_exact_words():
    words = [{"word": "Hello", "start": 0, "end": 1}, {"word": "world", "start": 1, "end": 2}]
    assert [w["from"] for w in alignment.validate("Hello, world!", words, 2, 0)] == [0, 7]
    with pytest.raises(alignment.Rejected):
        alignment.validate("Hello, worlds!", words, 2, 0)


def test_a_cue_never_aligned_reports_static_only(client, tmp_path):
    path, _ = cue_project(client, tmp_path)
    state = next(iter(states(client, path).values()))
    assert (state["status"], state["fineCuts"]) == ("fallback", False)
