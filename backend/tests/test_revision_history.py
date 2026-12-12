import json
import sqlite3

from fastapi.testclient import TestClient

from app.config import get_settings
from app.jobs import JobRunner, get_runner
from app.main import app
from tests.legacy import legacy_project
from tests.test_generate import generate, new_project, segments
from tests.test_sqlite_projects import folder


def move(client, url, direction, project):
    response = client.post(f"{url}/history/{direction}", json={"baseRevision": project["revisionId"]})
    assert response.status_code == 200, response.text
    return response.json()


def restart(settings):
    app.dependency_overrides[get_settings] = lambda: settings
    runner = JobRunner()
    app.dependency_overrides[get_runner] = lambda: runner
    return TestClient(app)


def test_compound_edit_is_undone_and_redone_after_two_restarts(client, settings, tmp_path):
    legacy = legacy_project(settings, tmp_path)
    url = f"/api/projects/{legacy['id']}"
    initial = client.post(f"{url}/open").json()
    cues = [{**cue, "text": "Changed"} for cue in initial["cues"]]
    style = {**initial["style"], "bold": not initial["style"]["bold"]}
    response = client.put(url, json={"baseRevision": initial["revisionId"], "cues": cues, "style": style})
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["revisionId"] != initial["revisionId"]
    assert saved["canUndo"] and not saved["canRedo"]

    with restart(settings) as restarted:
        opened = restarted.post(f"{url}/open").json()
        undone = move(restarted, url, "undo", opened)
        assert undone["cues"] == initial["cues"]
        assert undone["style"] == initial["style"]
        assert undone["canRedo"] and not undone["canUndo"]

    with restart(settings) as restarted:
        opened = restarted.post(f"{url}/open").json()
        redone = move(restarted, url, "redo", opened)
        assert redone["cues"] == saved["cues"]
        assert redone["style"] == saved["style"]
        assert redone["video"] == initial["video"]
        assert len({p["revisionId"] for p in (initial, saved, undone, redone)}) == 4


def test_history_preserves_source_and_first_asr_across_regeneration(client, settings, gateway, tmp_path):
    project = new_project(client, tmp_path)
    url = f"/api/projects/{project['id']}"
    root = folder(settings, project["id"])
    source = root / project["video"]["file"]
    video = source.read_bytes()
    gateway.transcript = segments((0, 2, "Original ASR"))
    _, first = generate(client, project)
    archive = root / "original-asr.json"
    raw = archive.read_bytes()
    assert json.loads(raw)["segments"][0]["text"] == "Original ASR"

    gateway.transcript = segments((0, 2, "Second ASR"))
    _, second = generate(client, project)
    restored = move(client, url, "undo", second)
    assert restored["cues"] == first["cues"]
    assert move(client, url, "redo", restored)["cues"] == second["cues"]
    assert source.read_bytes() == video
    assert archive.read_bytes() == raw


def test_stale_save_and_undo_are_rejected_and_new_edit_clears_redo(client, settings, tmp_path):
    legacy = legacy_project(settings, tmp_path)
    url = f"/api/projects/{legacy['id']}"
    initial = client.post(f"{url}/open").json()
    saved = client.put(url, json={"baseRevision": initial["revisionId"], "name": "First"}).json()
    assert client.put(url, json={"baseRevision": initial["revisionId"], "name": "Stale"}).status_code == 409
    assert client.post(f"{url}/history/undo", json={"baseRevision": initial["revisionId"]}).status_code == 409

    undone = move(client, url, "undo", saved)
    branched = client.put(url, json={"baseRevision": undone["revisionId"], "name": "New"}).json()
    assert branched["name"] == "New"
    assert branched["canUndo"] and not branched["canRedo"]
    assert client.post(f"{url}/history/redo", json={"baseRevision": branched["revisionId"]}).status_code == 409


def test_history_failure_rolls_back_edit_and_allows_retry(client, settings, tmp_path):
    legacy = legacy_project(settings, tmp_path)
    url = f"/api/projects/{legacy['id']}"
    initial = client.post(f"{url}/open").json()
    database = folder(settings, legacy["id"]) / "project.db"
    with sqlite3.connect(database) as db:
        db.execute("create trigger fail_history before update on history_cursor "
                   "begin select raise(abort, 'simulated write failure'); end")

    edit = {"baseRevision": initial["revisionId"], "name": "Edited"}
    assert client.put(url, json=edit).status_code >= 400
    assert client.get(url).json() == initial

    with sqlite3.connect(database) as db:
        db.execute("drop trigger fail_history")
        assert db.execute("select count(*) from revision").fetchone() == (1,)
        assert db.execute("select count(*) from operation").fetchone() == (1,)

    saved = client.put(url, json=edit)
    assert saved.status_code == 200
    assert saved.json()["canUndo"]
