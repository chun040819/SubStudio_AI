from app.gateway import GatewayError, ProbeOutcome


def _entry(client, task: str) -> dict:
    return next(item for item in client.get("/api/providers").json()["tasks"] if item["task"] == task)


def _statuses(entry: dict) -> dict:
    return {name: cap["status"] for name, cap in entry["capabilities"].items()}


def test_tasks_default_to_asr_furen_and_nkust(client):
    models = {item["task"]: item["model"] for item in client.get("/api/providers").json()["tasks"]}

    assert models == {
        "asr": "Asr",
        "translation": "Furen-std",
        "vision": "Nkust",
        "semantics": "Nkust",
        "planning": "Nkust",
        "alignment": "Aligner",
    }


def test_capabilities_start_unknown_and_nothing_is_probed_by_listing(client, gateway):
    assert _statuses(_entry(client, "vision")) == {"images": "unknown", "json": "unknown", "tools": "unknown"}
    assert gateway.probes == []


def test_the_api_key_never_reaches_the_browser(client):
    assert "test-key" not in client.get("/api/providers").text


def test_probe_records_each_capability_independently(client, gateway):
    gateway.probe_results = {
        ("Nkust", "images"): ProbeOutcome("verified", "Recognised a synthetic image"),
        ("Nkust", "json"): ProbeOutcome("verified", "Returned a JSON object"),
        ("Nkust", "tools"): ProbeOutcome("unsupported", "The gateway rejected tools"),
    }

    result = client.post("/api/providers/vision/probe").json()

    assert _statuses(result) == {"images": "verified", "json": "verified", "tools": "unsupported"}
    assert result["capabilities"]["tools"]["reason"] == "The gateway rejected tools"
    # Same model serves planning, so the stored result is shared.
    assert _statuses(_entry(client, "planning"))["tools"] == "unsupported"


def test_an_outage_leaves_capabilities_unknown_and_never_fails_over(client, gateway):
    gateway.probe_errors = {("Nkust", "images"): GatewayError("Cannot reach the iAI gateway", retryable=True)}

    result = client.post("/api/providers/vision/probe").json()

    assert result["capabilities"]["images"] == {"status": "unknown", "reason": "Cannot reach the iAI gateway"}
    assert result["capabilities"]["json"]["status"] == "verified"
    assert {model for model, _ in gateway.probes} == {"Nkust"}


def test_changing_a_provider_changes_only_that_task_and_probes_only_it(client, gateway):
    assert client.put("/api/providers/translation", json={"model": "Other"}).status_code == 200

    assert _entry(client, "translation")["model"] == "Other"
    assert _entry(client, "vision")["model"] == "Nkust"
    client.post("/api/providers/translation/probe")
    assert {model for model, _ in gateway.probes} == {"Other"}


def test_invalid_requests_are_rejected_before_any_call(client, gateway):
    assert client.post("/api/providers/asr/probe").status_code == 422
    assert client.post("/api/providers/nope/probe").status_code == 404
    assert client.put("/api/providers/vision", json={"model": " "}).status_code == 422
    assert gateway.probes == []


def test_an_outage_keeps_an_earlier_verified_result(client, gateway):
    client.post("/api/providers/vision/probe")
    gateway.probe_errors = {("Nkust", "images"): GatewayError("Cannot reach the iAI gateway", retryable=True)}

    result = client.post("/api/providers/vision/probe").json()

    assert result["capabilities"]["images"]["status"] == "verified"


def test_real_calls_use_the_chosen_model(settings):
    from app.gateway import IAIGateway
    from app.providers import ProviderRegistry

    registry = ProviderRegistry(settings)
    registry.assign("translation", "Other")
    gateway = IAIGateway(settings)

    registry.assign("translation", "New model")

    assert gateway.translation_model == "Other"
    assert gateway.asr_model == "Asr"
    assert IAIGateway(settings).translation_model == "New model"
