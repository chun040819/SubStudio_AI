import json
from dataclasses import replace

import httpx2
from openai import OpenAI

from app.config import get_settings
from app.gateway import IAIGateway, get_gateway
from app.main import app
from tests.project_api import set_ai_grant, update_project
from tests.test_generate import finish, generate, new_project, retry
from tests.test_chunking import THREE_CHUNKS, project_with


def test_project_audio_is_denied_until_its_destination_is_granted(client, settings, tmp_path, monkeypatch):
    def unexpected_request(request):
        raise AssertionError("Unauthorized audio reached the provider")

    _mock_provider(settings, monkeypatch, unexpected_request)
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


def _mock_provider(settings, monkeypatch, respond):
    monkeypatch.setattr(IAIGateway, "_client", lambda *_args, **_kwargs: OpenAI(
        api_key=settings.api_key, base_url=settings.api_base_url, max_retries=0,
        http_client=httpx2.Client(transport=httpx2.MockTransport(respond)),
    ))
    app.dependency_overrides[get_gateway] = lambda: IAIGateway(settings)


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

    _mock_provider(settings, monkeypatch, reply)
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

    _mock_provider(settings, monkeypatch, failing_request)
    job, _ = generate(client, project)
    assert job["status"] == "failed"
    assert "Allow audio" in job["error"]
    assert calls == ["http://gateway.invalid/v1/audio/transcriptions"]
    usage, = client.get(path).json()["usage"]
    assert usage["calls"] == 1
    assert 6 <= usage["audioSeconds"] < 6.3
    assert usage["inputTokens"] is None


def test_a_project_grant_cannot_follow_a_new_model_endpoint_or_project(client, settings, tmp_path, monkeypatch):
    sent = []

    def reply(request):
        sent.append(str(request.url))
        return httpx2.Response(200, json={"duration": 6, "language": "en", "segments": []})

    _mock_provider(settings, monkeypatch, reply)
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
    _mock_provider(changed, monkeypatch, reply)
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

    _mock_provider(settings, monkeypatch, reply)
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
