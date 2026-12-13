from app import analysis
from app.config import get_settings
from app.main import app, get_store
from tests.test_translate import save, translate, with_cues


def report(client, project) -> dict:
    response = client.get(f"/api/projects/{project['id']}/analysis")
    assert response.status_code == 200, response.text
    return response.json()


def translated(client, tmp_path, count=12):
    _, project = translate(client, with_cues(client, tmp_path, count=count))
    return project


def test_a_fresh_translation_is_valid_and_reusable_without_any_call(client, gateway, tmp_path):
    project = translated(client, tmp_path)
    assert report(client, project)["staleIds"] == {}
    calls = len(gateway.llm_requests)

    job, again = translate(client, project, staleOnly=True)

    assert job["status"] == "done"
    assert len(gateway.llm_requests) == calls
    assert [c["translation"] for c in again["cues"]] == [c["translation"] for c in project["cues"]]


def test_a_text_edit_stales_that_cue_and_its_context_only(client, gateway, tmp_path):
    project = translated(client, tmp_path, count=20)
    cues = project["cues"]
    edited = save(client, project, cues=[{**cues[10], "text": "changed"}, *cues[:10], *cues[11:]])

    verdict = report(client, edited)

    ids = [c["id"] for c in cues]
    assert verdict["scope"] == "local"
    assert verdict["staleIds"]["translation"] == sorted(ids[5:16])
    assert verdict["cues"][ids[10]]["translation"]["reasons"] == ["text", "flagged"]
    assert verdict["cues"][ids[7]]["translation"]["reasons"] == ["context"]
    assert verdict["cues"][ids[4]]["translation"]["status"] == "valid"
    assert verdict["cues"][ids[16]]["translation"]["status"] == "valid"


def test_recompute_calls_the_provider_only_for_invalid_results(client, gateway, tmp_path):
    project = translated(client, tmp_path, count=20)
    cues = project["cues"]
    edited = save(client, project, cues=[{**cues[10], "text": "changed"}, *cues[:10], *cues[11:]])
    calls = len(gateway.llm_requests)

    job, fixed = translate(client, edited, staleOnly=True)

    sent = [i["id"] for r in gateway.llm_requests[calls:] for i in r["items"]]
    ids = [c["id"] for c in cues]
    assert job["status"] == "done"
    assert sent == ids[5:16]
    assert report(client, fixed)["staleIds"] == {}
    assert fixed["cues"][10]["translation"] == "en:changed"


def test_manual_translation_survives_the_recompute(client, gateway, tmp_path):
    project = translated(client, tmp_path, count=4)
    cues = project["cues"]
    edited = save(client, project, cues=[{**cues[0], "text": "changed", "translation": "Mine"}, *cues[1:]])

    _, fixed = translate(client, edited, staleOnly=True)

    assert fixed["cues"][0]["translation"] == "Mine"
    assert fixed["cues"][0]["translationEdited"] is True
    assert [c["translation"] for c in fixed["cues"][1:]] == ["en:line 1", "en:line 2", "en:line 3"]


def test_changing_only_the_style_color_makes_no_provider_call(client, gateway, tmp_path):
    project = translated(client, tmp_path)
    calls = len(gateway.llm_requests)
    restyled = save(client, project, style={**project["style"], "preset": "custom", "original": {**project["style"]["original"], "color": "#FF0000"}}, displayMode="bilingual")
    job, _ = translate(client, restyled, staleOnly=True)

    assert report(client, restyled)["staleIds"] == {}
    assert job["status"] == "done"
    assert len(gateway.llm_requests) == calls
    assert gateway.requests == []


def test_a_different_model_or_target_invalidates_every_translation(client, gateway, tmp_path):
    project = translated(client, tmp_path, count=3)

    _, retargeted = translate(client, project, "ja", staleOnly=True)

    assert {c["translation"] for c in retargeted["cues"]} == {"ja:line 0", "ja:line 1", "ja:line 2"}


def test_an_unreadable_record_rebuilds_the_full_plan(client, gateway, tmp_path):
    project = translated(client, tmp_path, count=3)
    broken = [{**c, "analysis": {"translation": {"version": 1, "deps": {"text": "x", "mystery": "y"}}}} if i == 1 else c
              for i, c in enumerate(project["cues"])]
    # Records ride with the Cue in storage; write one the checker cannot read.
    store = get_store(app.dependency_overrides[get_settings]())
    store.update(project["id"], expected=project["revisionId"], actor="user", cues=broken)

    verdict = report(client, project)
    assert verdict["scope"] == "full"
    calls = len(gateway.llm_requests)

    translate(client, project, staleOnly=True)

    assert sorted(i["id"] for r in gateway.llm_requests[calls:] for i in r["items"]) == sorted(c["id"] for c in project["cues"])


def test_moving_a_cue_stales_range_dependent_results_but_not_translation():
    cues = [{"id": "a", "start": 0.0, "end": 1.0, "text": "x"}, {"id": "b", "start": 2.0, "end": 3.0, "text": "y"}]
    deps = {kind: analysis.fingerprint(cues, "a", kind) for kind in ("translation", "alignment", "source")}
    moved = [{**cues[0], "start": 0.5}, cues[1]]
    first = moved[0]
    for kind, found in deps.items():
        first = analysis.record(first, kind, found)
    marked = [first, moved[1]]

    verdict = analysis.assess(marked)

    assert verdict["cues"]["a"]["translation"]["status"] == "valid"
    assert verdict["cues"]["a"]["alignment"]["reasons"] == ["range"]
    assert verdict["cues"]["a"]["source"]["reasons"] == ["range"]
