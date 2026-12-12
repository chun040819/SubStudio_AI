import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from app import migration
from tests.project_api import update_project
from tests import media_fixtures as media
from tests.legacy import legacy_project
from tests.test_projects import upload


def folder(settings, project_id: str) -> Path:
    return settings.data_dir / "projects" / project_id


def revisions(settings, project_id: str) -> int:
    with sqlite3.connect(folder(settings, project_id) / "project.db") as db:
        return db.execute("select count(*) from revision").fetchone()[0]


def test_each_new_project_has_its_own_database_and_none_is_global(client, settings, tmp_path):
    first = upload(client, media.silent(tmp_path / "a.mp4")).json()
    second = upload(client, media.silent(tmp_path / "b.mp4")).json()

    for project in (first, second):
        assert (folder(settings, project["id"]) / "project.db").is_file()
        assert not (folder(settings, project["id"]) / "project.json").exists()
        assert client.get(f"/api/projects/{project['id']}").json() == project
    assert {p["id"] for p in client.get("/api/projects").json()} == {first["id"], second["id"]}
    assert list(settings.data_dir.glob("*.db")) == []


def test_a_copied_project_folder_reopens_in_a_clean_data_root(client, settings, tmp_path):
    project = upload(client, media.silent(tmp_path / "a.mp4")).json()
    update_project(client, f"/api/projects/{project['id']}", json={"name": "Renamed"})
    # Stopped app: move the whole folder out and into a clean data root.
    backup = tmp_path / "moved" / project["id"]
    shutil.copytree(folder(settings, project["id"]), backup)
    shutil.rmtree(settings.data_dir / "projects")
    shutil.copytree(backup, folder(settings, project["id"]))

    assert client.get(f"/api/projects/{project['id']}").json()["name"] == "Renamed"
    assert client.get(f"/api/projects/{project['id']}/video").status_code == 200


def test_legacy_projects_are_listed_without_being_migrated(client, settings, tmp_path):
    one = legacy_project(settings, tmp_path, 1)
    two = legacy_project(settings, tmp_path, 2)

    listed = client.get("/api/projects").json()

    assert [p["id"] for p in listed] == [two["id"], one["id"]]
    for project in (one, two):
        assert sorted(p.name for p in folder(settings, project["id"]).iterdir()) == ["project.json", "source.mp4"]


def test_opening_a_legacy_project_imports_it_as_one_revision(client, settings, tmp_path):
    one = legacy_project(settings, tmp_path, 1)
    two = legacy_project(settings, tmp_path, 2)
    original = (folder(settings, one["id"]) / "project.json").read_bytes()

    opened = client.post(f"/api/projects/{one['id']}/open")

    assert opened.status_code == 200, opened.text
    body = opened.json()
    for key in ("id", "name", "video", "style", "cues", "sourceLang", "targetLang", "displayMode",
                "nextCueNumber", "polishSuggestions", "createdAt", "updatedAt"):
        assert body[key] == one[key], key
    assert body["schemaVersion"] == 2
    assert revisions(settings, one["id"]) == 1
    mine = folder(settings, one["id"])
    assert (mine / "project.json").read_bytes() == original
    assert (mine / "backup" / "project.json").read_bytes() == original
    assert sorted(p.name for p in folder(settings, two["id"]).iterdir()) == ["project.json", "source.mp4"]


def test_the_imported_revision_invents_no_history_and_marks_original_asr_unavailable(client, settings, tmp_path):
    one = legacy_project(settings, tmp_path, 1)
    client.post(f"/api/projects/{one['id']}/open")

    with sqlite3.connect(folder(settings, one["id"]) / "project.db") as db:
        operations = db.execute("select kind, actor, beforeRevision from operation").fetchall()
        undo, redo = db.execute("select undoIds, redoIds from history_cursor").fetchone()
        originals = db.execute("select originalText from cue").fetchall()
        snapshot = json.loads(db.execute("select snapshot from revision").fetchone()[0])
    assert operations == [("import", "system", None)]
    assert (json.loads(undo), json.loads(redo)) == ([], [])
    assert originals == [(None,), (None,)]
    assert snapshot["originalAsr"] == "unavailable"


def test_an_interrupted_migration_leaves_the_source_and_retries_cleanly_twice(client, settings, tmp_path, monkeypatch):
    one = legacy_project(settings, tmp_path, 1)
    mine = folder(settings, one["id"])
    original = (mine / "project.json").read_bytes()
    publish = migration._publish

    def interrupted(*args, **kwargs):
        raise OSError("power cut")

    monkeypatch.setattr(migration, "_publish", interrupted)
    failed = client.post(f"/api/projects/{one['id']}/open")
    assert failed.status_code == 500
    assert "untouched" in failed.json()["detail"]
    assert not (mine / "project.db").exists()
    assert (mine / "project.json").read_bytes() == original
    assert client.get(f"/api/projects/{one['id']}").json()["cues"] == one["cues"]

    monkeypatch.setattr(migration, "_publish", publish)
    first = client.post(f"/api/projects/{one['id']}/open")
    second = client.post(f"/api/projects/{one['id']}/open")

    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert revisions(settings, one["id"]) == 1
    assert [p["id"] for p in client.get("/api/projects").json()] == [one["id"]]
    assert sorted(p.name for p in mine.iterdir()) == ["backup", "project.db", "project.json", "source.mp4"]


def test_a_project_without_its_video_fails_to_open_and_stays_legacy(client, settings, tmp_path):
    one = legacy_project(settings, tmp_path, 1)
    (folder(settings, one["id"]) / "source.mp4").unlink()

    response = client.post(f"/api/projects/{one['id']}/open")

    assert response.status_code == 422
    assert "video" in response.json()["detail"]
    assert not (folder(settings, one["id"]) / "project.db").exists()


def test_a_damaged_database_does_not_hide_other_projects(client, settings, tmp_path):
    good = upload(client, media.silent(tmp_path / "good.mp4")).json()
    bad = upload(client, media.silent(tmp_path / "bad.mp4")).json()
    (folder(settings, bad["id"]) / "project.db").write_bytes(b"not a database" * 100)

    listed = {p["id"]: p for p in client.get("/api/projects").json()}

    assert set(listed) == {good["id"], bad["id"]}
    assert listed[good["id"]]["name"] == "good"
    assert "unreadable" in listed[bad["id"]]
    assert client.get(f"/api/projects/{good['id']}").status_code == 200
    assert client.get(f"/api/projects/{bad['id']}").status_code == 422


def test_migration_makes_no_external_calls(client, settings, tmp_path, gateway):
    one = legacy_project(settings, tmp_path, 1)
    client.post(f"/api/projects/{one['id']}/open")

    assert gateway.requests == [] and gateway.llm_requests == []


def test_saving_a_migrated_project_writes_only_the_database(client, settings, tmp_path):
    one = legacy_project(settings, tmp_path, 1)
    client.post(f"/api/projects/{one['id']}/open")
    original = (folder(settings, one["id"]) / "project.json").read_bytes()

    saved = update_project(client, f"/api/projects/{one['id']}", json={"name": "Edited"})

    assert saved.json()["name"] == "Edited"
    assert (folder(settings, one["id"]) / "project.json").read_bytes() == original
    assert client.get(f"/api/projects/{one['id']}").json()["name"] == "Edited"
    assert client.post(f"/api/projects/{one['id']}/open").json()["name"] == "Edited"

def test_sqlite_v1_upgrade_preserves_the_revision_and_starts_without_grants(client, settings, tmp_path):
    video = upload(client, media.silent(tmp_path / "old.mp4")).json()
    project_id = video["id"]
    path = f"/api/projects/{project_id}"
    with sqlite3.connect(folder(settings, project_id) / "project.db") as db:
        db.executescript("drop table ai_usage; drop table ai_grant; pragma user_version = 1;")

    response = client.get(f"{path}/ai")
    assert response.status_code == 200, response.text
    assert all(item["grants"] == [] for item in response.json()["destinations"])
    assert response.json()["usage"] == []
    assert client.get(path).json() == video
    assert revisions(settings, project_id) == 1
