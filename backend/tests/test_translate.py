import json

import pytest

from app.gateway import GatewayError
from tests.project_api import update_project
from tests.test_generate import finish, new_project, segments


def translate(client, project, target="en", **params):
    response = client.post(
        f"/api/projects/{project['id']}/jobs",
        json={"type": "translate", "params": {"target": target, **params}},
    )
    assert response.status_code == 202, response.text
    job = finish(client, response.json()["jobId"])
    return job, client.get(f"/api/projects/{project['id']}").json()


def with_cues(client, tmp_path, count=3) -> dict:
    project = new_project(client, tmp_path)
    cues = [{"start": i * 2.0, "end": i * 2.0 + 1.5, "text": f"line {i}"} for i in range(count)]
    response = update_project(client, f"/api/projects/{project['id']}", json={"cues": cues})
    assert response.status_code == 200, response.text
    return response.json()


def timing(project):
    return [(c["id"], c["start"], c["end"], c["text"]) for c in project["cues"]]


def test_translating_fills_translations_without_touching_cues(client, gateway, tmp_path):
    project = with_cues(client, tmp_path)

    job, translated = translate(client, project, "zh-TW")

    assert (job["type"], job["status"], job["error"]) == ("translate", "done", None)
    assert timing(translated) == timing(project)
    assert [c["translation"] for c in translated["cues"]] == ["zh-TW:line 0", "zh-TW:line 1", "zh-TW:line 2"]
    assert translated["targetLang"] == "zh-TW"


def reply(*pairs: tuple[str, str]) -> str:
    return json.dumps({"items": [{"id": i, "text": t} for i, t in pairs]})


def test_cues_go_in_batches_of_40_with_five_read_only_context_cues_each_side(client, gateway, tmp_path):
    project = with_cues(client, tmp_path, count=90)

    job, translated = translate(client, project)

    batches = [([c["id"] for c in r["before"]], [c["id"] for c in r["items"]], [c["id"] for c in r["after"]]) for r in gateway.llm_requests]
    ids = [c["id"] for c in project["cues"]]
    assert batches == [
        ([], ids[0:40], ids[40:45]),
        (ids[35:40], ids[40:80], ids[80:85]),
        (ids[75:80], ids[80:90], []),
    ]
    assert job["status"] == "done"
    assert len(translated["cues"]) == 90
    assert all(c["translation"] == f"en:{c['text']}" for c in translated["cues"])


def test_a_batch_with_missing_or_extra_ids_is_asked_again(client, gateway, tmp_path):
    project = with_cues(client, tmp_path)
    a, b, c = (cue["id"] for cue in project["cues"])
    gateway.llm_script = [reply((a, "A"), (b, "B"), ("c_9999", "stray"))]

    job, translated = translate(client, project)

    assert job["status"] == "done"
    assert [[x["id"] for x in r["items"]] for r in gateway.llm_requests] == [[a, b, c], [a, b, c]]
    assert [x["translation"] for x in translated["cues"]] == ["en:line 0", "en:line 1", "en:line 2"]
    assert all(x["id"] != "c_9999" for x in translated["cues"])


def test_missing_ids_after_the_retry_are_translated_one_cue_at_a_time(client, gateway, tmp_path):
    project = with_cues(client, tmp_path)
    a, b, c = (cue["id"] for cue in project["cues"])
    gateway.llm_script = [reply((a, "A")), reply((a, "A"), (b, "B"))]

    job, translated = translate(client, project)

    assert job["status"] == "done"
    assert [[x["id"] for x in r["items"]] for r in gateway.llm_requests] == [[a, b, c], [a, b, c], [c]]
    assert [x["translation"] for x in translated["cues"]] == ["A", "B", "en:line 2"]


def test_malformed_json_is_retried(client, gateway, tmp_path):
    project = with_cues(client, tmp_path)
    gateway.llm_script = ["Sure! Here is the translation:", '{"items": "nope"}']

    job, translated = translate(client, project)

    assert job["status"] == "done"
    assert len(gateway.llm_requests) == 5  # batch, batch again, then each Cue
    assert [x["translation"] for x in translated["cues"]] == ["en:line 0", "en:line 1", "en:line 2"]


def test_a_cue_the_llm_never_answers_fails_the_job_but_keeps_the_rest(client, gateway, tmp_path):
    project = with_cues(client, tmp_path)
    a, b, c = (cue["id"] for cue in project["cues"])
    gateway.llm_script = [reply((a, "A"), (b, "B")), reply((a, "A"), (b, "B")), "{}"]

    job, stored = translate(client, project)

    assert (job["status"], job["step"]) == ("failed", "translate")
    assert c in job["error"]
    assert [x["translation"] for x in stored["cues"]] == ["A", "B", None]


def save(client, project, **body) -> dict:
    response = update_project(client, f"/api/projects/{project['id']}", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_editing_a_translation_marks_it_manually_edited(client, gateway, tmp_path):
    _, project = translate(client, with_cues(client, tmp_path))
    cues = project["cues"]

    stored = save(client, project, cues=[{**cues[0], "translation": "Mine"}, *cues[1:]])

    assert [c["translationEdited"] for c in stored["cues"]] == [True, False, False]


def test_batch_translate_keeps_manual_edits_unless_told_to_overwrite(client, gateway, tmp_path):
    _, project = translate(client, with_cues(client, tmp_path))
    cues = project["cues"]
    save(client, project, cues=[{**cues[0], "translation": "Mine"}, *cues[1:]])

    _, kept = translate(client, project, "ja")
    _, overwritten = translate(client, project, "ja", overwriteEdited=True)

    assert [c["translation"] for c in kept["cues"]] == ["Mine", "ja:line 1", "ja:line 2"]
    assert overwritten["cues"][0]["translation"] == "ja:line 0"
    assert overwritten["cues"][0]["translationEdited"] is False


def test_retranslating_one_stale_cue_clears_its_flag_and_leaves_the_rest(client, gateway, tmp_path):
    _, project = translate(client, with_cues(client, tmp_path))
    cues = project["cues"]
    stale = save(client, project, cues=[{**cues[0], "text": "changed"}, *cues[1:]])
    assert stale["cues"][0]["translationStale"] is True
    assert stale["cues"][0]["translation"] == "en:line 0"  # kept until re-translated
    requests_before = len(gateway.llm_requests)

    _, fixed = translate(client, project, ids=[cues[0]["id"]])

    assert [[x["id"] for x in r["items"]] for r in gateway.llm_requests[requests_before:]] == [[cues[0]["id"]]]
    assert [c["translation"] for c in fixed["cues"]] == ["en:changed", "en:line 1", "en:line 2"]
    assert fixed["cues"][0]["translationStale"] is False
    assert timing(fixed) == timing(stale)


def test_chinese_translations_come_out_in_taiwan_traditional(client, gateway, tmp_path):
    project = with_cues(client, tmp_path, count=1)
    gateway.llm_script = [reply((project["cues"][0]["id"], "我们的软件"))]

    _, translated = translate(client, project, "zh-TW")

    assert translated["cues"][0]["translation"] == "我們的軟體"


def test_a_gateway_failure_fails_the_job_with_its_reason(client, gateway, tmp_path):
    project = with_cues(client, tmp_path)
    gateway.llm_script = [GatewayError("The iAI gateway returned HTTP 500")]

    job, _ = translate(client, project)

    assert (job["status"], job["error"]) == ("failed", "The iAI gateway returned HTTP 500")


def test_unknown_target_languages_are_rejected(client, tmp_path):
    project = new_project(client, tmp_path)

    response = client.post(f"/api/projects/{project['id']}/jobs", json={"type": "translate", "params": {"target": "fr"}})

    assert response.status_code == 422


def test_generate_with_a_target_language_translates_the_new_cues(client, gateway, tmp_path):
    gateway.transcript = segments((0.0, 1.5, "Hello there."), (2.0, 3.5, "Second line."))
    project = new_project(client, tmp_path)
    response = client.post(
        f"/api/projects/{project['id']}/jobs",
        json={"type": "generate", "params": {"language": "en", "target": "zh-TW"}},
    )

    job = finish(client, response.json()["jobId"])
    stored = client.get(f"/api/projects/{project['id']}").json()

    assert (job["status"], job["step"]) == ("done", "translate")
    assert [(c["text"], c["translation"]) for c in stored["cues"]] == [
        ("Hello there.", "zh-TW:Hello there."),
        ("Second line.", "zh-TW:Second line."),
    ]
    assert stored["targetLang"] == "zh-TW"


def test_changing_the_target_marks_kept_manual_edits_stale(client, gateway, tmp_path):
    _, project = translate(client, with_cues(client, tmp_path))
    cues = project["cues"]
    save(client, project, cues=[{**cues[0], "translation": "Mine"}, *cues[1:]])

    _, same = translate(client, project, "en")
    _, other = translate(client, project, "ja")

    assert same["cues"][0]["translationStale"] is False
    assert (other["cues"][0]["translation"], other["cues"][0]["translationStale"]) == ("Mine", True)

@pytest.mark.parametrize("target", ["en", "ja"])
def test_incomplete_reply_preserves_existing_translations(client, gateway, tmp_path, target):
    project = with_cues(client, tmp_path, count=2)
    _, translated = translate(client, project, "en")
    first = translated["cues"][0]["id"]
    gateway.llm_script = [reply((first, "replace")), reply((first, "replace")), "{}"]

    failed, stored = translate(client, translated, target)

    assert failed["status"] == "failed"
    assert stored["targetLang"] == "en"
    assert stored["cues"] == translated["cues"]
