import json
from dataclasses import replace

import httpx2
import pytest

from app.config import get_settings
from app.gateway import GatewayError
from app.main import app
from app.project_ai import Destination, ProjectAI
from app.projects import ProjectStore
from tests.project_api import mock_ai_provider, set_ai_grant, update_project
from tests.test_generate import finish, generate, new_project, retry
from tests.test_chunking import THREE_CHUNKS, project_with
from tests.test_translate import translate, with_cues


def test_project_audio_is_denied_until_its_destination_is_granted(client, settings, tmp_path, monkeypatch):
    def unexpected_request(request):
        raise AssertionError("Unauthorized audio reached the provider")

    mock_ai_provider(settings, monkeypatch, unexpected_request)
    project = new_project(client, tmp_path)
    path = f"/api/projects/{project['id']}/ai"
    result = client.get(path)
    assert result.status_code == 200
    audio = next(item for item in result.json()["destinations"] if "asr" in item["tasks"])
    assert audio["grants"] == []
    job, _ = generate(client, project)
    assert job["status"] == "failed"
    assert "audio" in job["error"]
    assert client.get(path).json()["usage"] == []


def test_usage_keeps_high_counters_and_missing_costs_without_blocking(client, settings, tmp_path, monkeypatch):
    responses = iter((
        {"prompt_tokens": 4_000_000_001, "completion_tokens": 10, "total_tokens": 4_000_000_011},
        {"prompt_tokens": 4_000_000_002, "completion_tokens": 12, "total_tokens": 4_000_000_014},
        None,
    ))

    def reply(request):
        assert request.url.path.endswith("/chat/completions")
        usage = next(responses)
        payload = json.loads(json.loads(request.content)["messages"][1]["content"])
        return httpx2.Response(200, json={
            "choices": [{"message": {"content": json.dumps({"items": [
                {"id": item["id"], "text": "翻譯"} for item in payload["items"]
            ]})}}],
            "usage": usage,
        })

    mock_ai_provider(settings, monkeypatch, reply)
    project = new_project(client, tmp_path)
    url = f"/api/projects/{project['id']}"
    path = f"{url}/ai"
    assert update_project(client, url, json={"cues": [{"start": 0, "end": 1, "text": "hello"}]}).status_code == 200
    set_ai_grant(client, path, "translation", "subtitleText")

    for target in ("zh-TW", "ja", "ko"):
        response = client.post(f"{url}/jobs", json={"type": "translate", "params": {"target": target}})
        assert response.status_code == 202, response.text
        job = finish(client, response.json()["jobId"])
        assert job["status"] == "done", job

    usage, = client.get(path).json()["usage"]
    assert (usage["model"], usage["calls"], usage["points"]) == ("Furen-std", 3, None)
    assert (usage["inputTokens"], usage["outputTokens"], usage["totalTokens"]) == (8_000_000_003, 22, 8_000_000_025)
    assert usage["inferenceSeconds"] > 0


def test_revocation_blocks_a_transient_retry_and_does_not_revoke_other_types(client, settings, tmp_path, monkeypatch):
    calls = []
    project = new_project(client, tmp_path)
    path = f"/api/projects/{project['id']}/ai"
    set_ai_grant(client, path, "asr", "audio")
    set_ai_grant(client, path, "asr", "ocrText")

    def failing_request(request):
        calls.append(str(request.url))
        result = set_ai_grant(client, path, "asr", "audio", False).json()
        assert next(item for item in result["destinations"] if "asr" in item["tasks"])["grants"] == ["ocrText"]
        return httpx2.Response(503, json={"error": {"message": "busy"}})

    mock_ai_provider(settings, monkeypatch, failing_request)
    job, _ = generate(client, project)
    assert job["status"] == "failed"
    assert "Allow audio" in job["error"]
    assert calls == ["http://gateway.invalid/v1/audio/transcriptions"]
    usage, = client.get(path).json()["usage"]
    assert usage["calls"] == 1
    assert usage["audioSeconds"] == 0
    assert usage["inputTokens"] is None


def test_a_project_grant_cannot_follow_a_new_model_endpoint_or_project(client, settings, tmp_path, monkeypatch):
    sent = []

    def reply(request):
        sent.append(str(request.url))
        return httpx2.Response(200, json={"duration": 6, "language": "en", "segments": []})

    mock_ai_provider(settings, monkeypatch, reply)
    project = new_project(client, tmp_path)
    path = f"/api/projects/{project['id']}/ai"
    set_ai_grant(client, path, "asr", "images")
    assert generate(client, project)[0]["status"] == "failed"
    set_ai_grant(client, path, "asr", "audio")

    assert generate(client, project)[0]["status"] == "done"
    assert generate(client, new_project(client, tmp_path))[0]["status"] == "failed"
    assert client.put("/api/providers/asr", json={"model": "Other"}).status_code == 200
    assert generate(client, project)[0]["status"] == "failed"
    assert client.put("/api/providers/asr", json={"model": "Asr"}).status_code == 200

    changed = replace(settings, api_base_url="http://other.invalid/v1")
    app.dependency_overrides[get_settings] = lambda: changed
    mock_ai_provider(changed, monkeypatch, reply)
    assert generate(client, project)[0]["status"] == "failed"
    assert sent == ["http://gateway.invalid/v1/audio/transcriptions"]

def test_provider_rate_limit_can_resume_with_cached_audio(client, settings, tmp_path, monkeypatch):
    calls = 0
    limited = True

    def reply(request):
        nonlocal calls
        calls += 1
        if limited and calls > 1:
            return httpx2.Response(429, json={"error": {"message": "rate limit"}})
        return httpx2.Response(200, json={
            "duration": 20, "language": "en",
            "segments": [{"start": 1, "end": 2, "text": "Caption."}],
        })

    mock_ai_provider(settings, monkeypatch, reply)
    project = project_with(client, tmp_path, THREE_CHUNKS)
    path = f"/api/projects/{project['id']}/ai"
    set_ai_grant(client, path, "asr", "audio")
    failed, _ = generate(client, project)
    assert failed["status"] == "failed"
    assert "HTTP 429" in failed["error"]
    # There are two remaining chunks. Each may try once, depending on when the limit arrives.
    assert 2 <= calls <= 3

    limited = False
    response = retry(client, failed["id"])
    assert response.status_code == 202, response.text
    assert finish(client, failed["id"])["status"] == "done"
    usage, = client.get(path).json()["usage"]
    assert (usage["cacheHits"], usage["calls"]) == (1, calls)
    assert usage["frames"] == 0

@pytest.mark.parametrize("change", ["revoke", "reassign"])
def test_revocation_or_reassignment_before_transport_prevents_disclosure(
    client, settings, tmp_path, monkeypatch, change,
):
    project = new_project(client, tmp_path)
    path = f"/api/projects/{project['id']}/ai"
    set_ai_grant(client, path, "asr", "audio")

    def change_settings(request):
        if change == "revoke":
            set_ai_grant(client, path, "asr", "audio", False)
        else:
            assert client.put("/api/providers/asr", json={"model": "Other"}).status_code == 200

    def unexpected_request(request):
        pytest.fail("Authorization changed before dispatch, but the provider received audio")

    mock_ai_provider(settings, monkeypatch, unexpected_request, before_admission=change_settings)
    job, _ = generate(client, project)
    assert job["status"] == "failed"
    assert ("Allow audio" if change == "revoke" else "destination changed") in job["error"]
    assert client.get(path).json()["usage"] == []


def test_image_consent_blocks_the_shared_dispatch_boundary(client, settings, tmp_path):
    project = new_project(client, tmp_path)
    database = ProjectStore(settings).ai_database(project["id"])
    scope = ProjectAI(database, settings)
    destination = Destination(settings.api_base_url, settings.vision_model)
    path = f"/api/projects/{project['id']}/ai"
    set_ai_grant(client, path, "vision", "ocrText")

    sent = []

    def respond(request):
        sent.append(request.content)
        return httpx2.Response(200)

    def send_frame():
        with scope.request("vision", destination, "images", frames=1) as (admit, _):
            with httpx2.Client(
                transport=httpx2.MockTransport(respond), event_hooks={"request": [lambda request: admit()]},
            ) as provider:
                provider.post(destination.endpoint, content=b"synthetic frame").raise_for_status()

    with pytest.raises(GatewayError, match="Allow images"):
        send_frame()
    assert sent == []
    assert client.get(path).json()["usage"] == []

    set_ai_grant(client, path, "vision", "images")
    send_frame()
    assert sent == [b"synthetic frame"]
    usage, = client.get(path).json()["usage"]
    assert (usage["calls"], usage["frames"]) == (1, 1)

def test_translation_retry_records_a_checkpoint_hit(client, settings, tmp_path, monkeypatch):
    batches = []

    def reply(request):
        payload = json.loads(json.loads(request.content)["messages"][1]["content"])
        items = payload["items"]
        batches.append(len(items))
        if batches == [40, 1]:
            return httpx2.Response(429, json={"error": {"message": "rate limit"}})
        translated = [{"id": item["id"], "text": "translated"} for item in items]
        return httpx2.Response(200, json={"choices": [
            {"message": {"content": json.dumps({"items": translated})}},
        ]})

    mock_ai_provider(settings, monkeypatch, reply)
    project = with_cues(client, tmp_path, count=41)
    path = f"/api/projects/{project['id']}/ai"
    set_ai_grant(client, path, "translation", "subtitleText")
    failed, _ = translate(client, project)
    assert failed["status"] == "failed"
    assert retry(client, failed["id"]).status_code == 202
    assert finish(client, failed["id"])["status"] == "done"
    assert batches == [40, 1, 1]
    usage, = client.get(path).json()["usage"]
    assert (usage["calls"], usage["cacheHits"]) == (3, 1)
