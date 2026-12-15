"""Confirmed Agent exports (p1-expansion #38)."""

import pytest

from tests.project_api import update_project
from tests.test_agent_plan import PLAN, act, english, planned, setup, stage  # noqa: F401
from tests.test_assistant import project
from tests.test_render import finish, needs_libass


def propose(client, url, conversation, **fields):
    body = {"revisionId": project(client, url)["revisionId"], "format": "srt", **fields}
    return client.post(f"{conversation}/exports", json=body)


def approve(client, conversation, message, **fields):
    return client.post(f"{conversation}/exports/approve", json={"messageId": message["id"], "digest": message["data"]["digest"], **fields})


def test_a_text_export_shows_its_card_then_downloads_exactly_what_was_confirmed(client, tmp_path):
    url, conversation = setup(client, tmp_path)
    before = project(client, url)

    message = propose(client, url, conversation, format="vtt", displayMode="original").json()
    shown = message["data"]["view"]

    assert (shown["format"], shown["displayMode"], shown["filename"]) == ("vtt", "original", f"{before['name']}.{before.get('sourceLang')}.vtt".replace(".None", ""))
    assert shown["resolution"] is None and shown["durationSec"] == 7.0
    assert shown["styleLimits"] and shown["overwrite"]["output"] == "new" and shown["overwrite"]["sourceProtected"]
    assert project(client, url) == before
    pending = client.get(f"{conversation}/exports/{message['id']}").json()
    assert not pending["approved"] and not pending["ready"]
    assert client.get(f"{conversation}/exports/{message['id']}/download").status_code == 409  # not before approval

    done = approve(client, conversation, message)
    assert done.status_code == 200, done.text
    edited = [{k: c[k] for k in ("id", "start", "end", "text")} | ({"text": "改過"} if i == 0 else {}) for i, c in enumerate(project(client, url)["cues"])]
    assert update_project(client, url, json={"cues": edited}).status_code == 200

    file = client.get(f"{conversation}/exports/{message['id']}/download")
    assert file.status_code == 200 and "先介紹 LoRA 微調" in file.text and "改過" not in file.text  # the approved text, not today's
    assert shown["filename"] in file.headers["content-disposition"]
    assert approve(client, conversation, message).json()["id"] == done.json()["id"]  # a replay is the same receipt


def test_a_stale_card_is_rejected_and_a_wrong_digest_never_exports(client, tmp_path):
    url, conversation = setup(client, tmp_path)
    message = propose(client, url, conversation).json()
    assert client.post(f"{conversation}/exports/approve", json={"messageId": message["id"], "digest": "sha256:x"}).status_code == 409

    edited = [{k: c[k] for k in ("id", "start", "end", "text")} | ({"text": "改過"} if i == 0 else {}) for i, c in enumerate(project(client, url)["cues"])]
    assert update_project(client, url, json={"cues": edited}).status_code == 200

    assert approve(client, conversation, message).status_code == 412
    assert propose(client, url, conversation, revisionId="rev_old").status_code == 412
    assert client.get(f"{conversation}/exports/{message['id']}").json()["approved"] is False


@pytest.mark.parametrize("name", ["../escape", "/etc/passwd", "a/b", "..", ".hidden", "bad\\name", "x" * 200, "  "])
def test_a_filename_must_be_a_plain_name(client, tmp_path, name):
    url, conversation = setup(client, tmp_path)
    assert propose(client, url, conversation, filename=name).status_code == 422


def test_the_source_video_is_never_a_target(client, tmp_path):
    url, conversation = setup(client, tmp_path)
    source = project(client, url)["video"]["file"].rsplit("/", 1)[-1]
    stem = source.rsplit(".", 1)[0]
    # An .mp4 export may not take the source's own name.
    reply = propose(client, url, conversation, format="mp4", filename=stem)
    assert reply.status_code == 422 and "source video" in reply.json()["detail"]
    assert propose(client, url, conversation, format="mp4", filename="clip-edit").status_code == 201


def test_a_translated_export_needs_a_translation_and_bilingual_names_the_language(client, tmp_path):
    url, conversation = setup(client, tmp_path)
    blocked = propose(client, url, conversation, displayMode="bilingual").json()
    assert blocked["data"]["view"]["blockers"] == ["NO_TRANSLATION"]
    assert approve(client, conversation, blocked).status_code == 422

    plan = planned(stage(client, url, conversation, [{**PLAN[1], "dependsOn": []}]))
    assert act(client, conversation, plan, "commit", digest=plan["digest"]).status_code == 200
    ok = propose(client, url, conversation, format="srt", displayMode="bilingual").json()
    assert ok["data"]["view"]["language"] == "bi" and ok["data"]["view"]["blockers"] == []
    done = approve(client, conversation, ok)
    assert done.status_code == 200
    assert "en:" in client.get(f"{conversation}/exports/{ok['id']}/download").text


@needs_libass
def test_an_mp4_export_confirms_the_replacement_and_downloads_only_when_the_job_is_done(client, tmp_path):
    url, conversation = setup(client, tmp_path)
    message = propose(client, url, conversation, format="mp4", filename="lesson").json()
    shown = message["data"]["view"]
    assert shown["filename"] == "lesson.mp4" and shown["resolution"]["width"] and shown["durationSec"] > 0
    assert shown["overwrite"]["replacesPreviousRender"] is False

    started = approve(client, conversation, message)
    assert started.status_code == 200, started.text
    job = finish(client, started.json()["data"]["jobId"])
    assert job["status"] == "done"
    state = client.get(f"{conversation}/exports/{message['id']}").json()
    assert state["ready"] and state["job"]["status"] == "done"
    video = client.get(f"{conversation}/exports/{message['id']}/download")
    assert video.status_code == 200 and video.headers["content-type"] == "video/mp4"
    assert "lesson.mp4" in video.headers["content-disposition"]

    again = propose(client, url, conversation, format="mp4").json()
    assert again["data"]["view"]["overwrite"]["replacesPreviousRender"] is True
    assert approve(client, conversation, again).status_code == 409  # replacing the earlier video must be confirmed
    assert approve(client, conversation, again, replacePrevious=True).status_code == 200


@needs_libass
def test_a_failed_render_keeps_the_previous_video_downloadable(client, tmp_path, monkeypatch):
    from app import media

    url, conversation = setup(client, tmp_path)
    first = propose(client, url, conversation, format="mp4").json()
    assert finish(client, approve(client, conversation, first).json()["data"]["jobId"])["status"] == "done"
    kept = client.get(f"{url}/render").content

    def fail(*args, **kwargs):
        raise media.MediaError("boom")

    monkeypatch.setattr(media, "burn_in", fail)
    second = propose(client, url, conversation, format="mp4").json()
    started = approve(client, conversation, second, replacePrevious=True)
    assert finish(client, started.json()["data"]["jobId"])["status"] == "failed"

    assert client.get(f"{conversation}/exports/{second['id']}").json()["ready"] is False
    assert client.get(f"{conversation}/exports/{second['id']}/download").status_code == 409
    assert client.get(f"{url}/render").content == kept
