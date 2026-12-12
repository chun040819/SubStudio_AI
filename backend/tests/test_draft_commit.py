import sqlite3
from concurrent.futures import ThreadPoolExecutor

from tests.project_api import update_project
from tests.test_generate import new_project
from tests.test_revision_history import restart
from tests.test_sqlite_projects import folder


def prepare(client, tmp_path):
    project = new_project(client, tmp_path)
    url = f"/api/projects/{project['id']}"
    drafts = f"{url}/drafts"
    draft = client.post(drafts, json={"name": "Cuts"}).json()["drafts"][0]
    plan = f"{drafts}/{draft['id']}"
    saved = client.patch(plan, json={"version": 1, "cutIntervals": [
        {"start": 0.1, "end": 0.2}, {"start": 0.3, "end": 0.4}, {"start": 0.5, "end": 0.6},
    ]})
    assert saved.status_code == 200, saved.text
    return project, url, plan, saved.json()["drafts"][0]


def preview(client, plan, draft, selected):
    headers = {"Idempotency-Key": f"preview-{draft['version']}"}
    response = client.post(f"{plan}/preview", headers=headers, json={
        "expectedDraftVersion": draft["version"], "baseRevision": draft["baseRevisionId"],
        "selectedChangeIds": selected,
    })
    assert response.status_code == 200, response.text
    return response.json()


def commit(client, plan, approval, key="first"):
    return client.post(f"{plan}/commit", json=approval, headers={
        "If-Match": f'"{approval["baseRevision"]}"', "Idempotency-Key": key,
    })


def test_selected_cut_commit_rolls_back_and_replays_after_restart(client, settings, tmp_path):
    project, url, plan, draft = prepare(client, tmp_path)
    before = client.get(url).json()
    reviewed = preview(client, plan, draft, ["cut-0", "cut-2"])
    assert preview(client, plan, draft, ["cut-0", "cut-2"]) == reviewed
    approval = reviewed["identity"]
    assert reviewed["cutIntervals"] == [{"start": 0.1, "end": 0.2}, {"start": 0.5, "end": 0.6}]
    assert client.get(url).json() == before
    with sqlite3.connect(folder(settings, project["id"]) / "project.db") as db:
        db.execute("""
            create trigger fail_history before update on history_cursor
            begin select raise(abort, 'injected history failure'); end
        """)
        assert commit(client, plan, approval).status_code >= 400
        assert client.get(url).json() == before
        assert client.get(f"{url}/drafts").json()["drafts"] == [{**draft, "selectedCutIds": ["cut-0", "cut-2"]}]
        db.execute("drop trigger fail_history")

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(commit, client, plan, approval)
        duplicate = pool.submit(commit, client, plan, approval)
        applied = first.result()
        assert duplicate.result().json() == applied.json()
    assert applied.status_code == 200, applied.text
    after = client.get(url).json()
    assert after["revisionId"] == applied.json()["revisionId"] != before["revisionId"]
    assert after["cutIntervals"] == reviewed["cutIntervals"]
    assert commit(client, plan, approval, "other").status_code == 409

    with restart(settings) as reopened:
        replay = commit(reopened, plan, approval)
        assert replay.json() == applied.json()
        altered = {**approval, "digest": "sha256:altered"}
        assert commit(reopened, plan, altered).status_code == 409
        undone = reopened.post(f"{url}/history/undo", headers={"If-Match": f'"{after["revisionId"]}"'}).json()
        assert not undone.get("cutIntervals")
        assert not undone["canUndo"]
        assert commit(reopened, plan, approval).json() == applied.json()
        assert reopened.get(url).json() == undone
        redone = reopened.post(f"{url}/history/redo", headers={"If-Match": f'"{undone["revisionId"]}"'}).json()
        assert redone["cutIntervals"] == reviewed["cutIntervals"]


def test_stale_preview_requires_revalidation_and_fresh_approval(client, tmp_path):
    _, url, plan, draft = prepare(client, tmp_path)
    first = preview(client, plan, draft, ["cut-0"])["identity"]
    changed = update_project(client, url, json={
        "name": "Manual edit", "cues": [
            {"start": 0.1, "end": 0.2, "text": "First subtitle"},
            {"start": 0.3, "end": 0.4, "text": "Second subtitle"},
        ],
    }).json()
    assert commit(client, plan, first).status_code == 412
    revalidation = {
        "expectedDraftVersion": draft["version"], "currentRevision": changed["revisionId"],
    }
    headers = {"Idempotency-Key": "revalidate"}
    revalidated = client.post(f"{plan}/revalidate", headers=headers, json=revalidation)
    assert revalidated.status_code == 200, revalidated.text
    assert client.post(f"{plan}/revalidate", headers=headers, json=revalidation).json() == revalidated.json()
    assert client.post(f"{plan}/revalidate", headers=headers, json={
        **revalidation, "currentRevision": draft["baseRevisionId"],
    }).status_code == 409
    fresh = revalidated.json()["drafts"][0]
    assert fresh["cutIntervals"] == draft["cutIntervals"]
    refreshed = preview(client, plan, fresh, ["cut-0"])
    assert refreshed["affectedIds"] == [changed["cues"][0]["id"]]
    second = refreshed["identity"]
    assert commit(client, plan, {**second, "digest": first["digest"]}).status_code == 409

    saved = client.patch(plan, json={"version": fresh["version"], "name": "Renamed draft"}).json()
    assert commit(client, plan, second).status_code == 409
    third = preview(client, plan, saved["drafts"][0], ["cut-0"])["identity"]
    assert commit(client, plan, third).status_code == 200
    committed = client.get(url).json()
    assert committed["name"] == "Manual edit"
    assert committed["cues"] == changed["cues"]

    rebased = client.post(f"{plan}/revalidate", headers={"Idempotency-Key": "next"}, json={
        "expectedDraftVersion": saved["drafts"][0]["version"], "currentRevision": committed["revisionId"],
    }).json()["drafts"][0]
    next_preview = preview(client, plan, rebased, ["cut-0", "cut-1"])
    assert next_preview["affectedIds"] == [changed["cues"][1]["id"]]
    assert next_preview["changes"][1]["after"] == {"startUs": 300000, "endUs": 400000, "timeBase": "source"}
