import json

from tests.test_generate import generate, new_project, segments
from tests.test_revision_history import restart
from tests.test_sqlite_projects import folder


def test_alternatives_keep_independent_previews_and_shared_evidence(
    client, settings, gateway, tmp_path,
):
    project = new_project(client, tmp_path)
    gateway.transcript = segments((0, 1, "Shared transcript"))
    _, committed = generate(client, project)
    project_url = f"/api/projects/{project['id']}"
    url = f"{project_url}/drafts"
    before = client.get(project_url).json()

    created = client.post(url, json={"name": "A"})
    assert created.status_code == 201, created.text
    a = created.json()["drafts"][0]
    assert a["baseRevisionId"] == committed["revisionId"]

    def edit(http, draft, **fields):
        response = http.patch(f"{url}/{draft['id']}", json={"version": draft["version"], **fields})
        assert response.status_code == 200, response.text
        return next(item for item in response.json()["drafts"] if item["id"] == draft["id"])

    a = edit(client, a, name="Natural", retainedPauseSec=0.8, cutIntervals=[{"start": 0.2, "end": 0.8}])
    copied = client.post(f"{url}/{a['id']}/duplicate", json={"name": "Fast"})
    assert copied.status_code == 201, copied.text
    b = copied.json()["drafts"][1]
    assert b["baseRevisionId"] == a["baseRevisionId"]
    assert b["evidence"] == a["evidence"]
    asr = next(asset for asset in a["evidence"] if asset["kind"] == "original-asr")
    archive = folder(settings, project["id"]) / asr["file"]
    raw_asr = archive.read_bytes()
    assert json.loads(raw_asr)["segments"][0]["text"] == "Shared transcript"
    assert b["cutIntervals"] == a["cutIntervals"]
    b = edit(client, b, retainedPauseSec=0.25, cutIntervals=[{"start": 0.15, "end": 0.95}])
    switched = client.put(f"{url}/active", json={"draftId": a["id"]}).json()
    assert switched["activeDraftId"] == a["id"]
    assert switched["drafts"] == [a, b]

    with restart(settings) as reopened:
        assert reopened.post(f"{project_url}/open").status_code == 200
        assert reopened.get(url).json() == switched
        assert reopened.patch(f"{url}/{b['id']}", json={"version": b["version"], "name": "Inactive"}).status_code == 409
        assert reopened.put(f"{url}/active", json={"draftId": b["id"]}).json()["activeDraftId"] == b["id"]
        discarded = reopened.delete(f"{url}/{b['id']}").json()
        assert discarded == {"activeDraftId": None, "drafts": [a]}
        assert reopened.get(project_url).json() == before
        assert reopened.get(f"{project_url}/video").status_code == 200

    with restart(settings) as reopened:
        assert reopened.get(url).json() == discarded
        assert archive.read_bytes() == raw_asr
        assert reopened.put(f"{url}/active", json={"draftId": a["id"]}).json()["drafts"] == [a]


def test_invalid_cuts_and_competing_edits_leave_the_saved_draft_intact(client, tmp_path):
    project = new_project(client, tmp_path)
    url = f"/api/projects/{project['id']}/drafts"
    initial = client.post(url, json={"name": "A"}).json()
    draft = initial["drafts"][0]
    edit_url = f"{url}/{draft['id']}"
    duration = project["video"]["durationSec"]

    for cuts in (
        [{"start": 1, "end": 0}],
        [{"start": 0, "end": duration + 1}],
        [{"start": 0, "end": duration / 2}, {"start": duration / 2, "end": duration}],
    ):
        assert client.patch(edit_url, json={"version": draft["version"], "cutIntervals": cuts}).status_code == 422
        assert client.get(url).json() == initial

    saved = client.patch(edit_url, json={"version": draft["version"], "name": "Renamed"})
    assert saved.status_code == 200
    assert client.patch(edit_url, json={"version": draft["version"], "name": "Stale"}).status_code == 409
    assert client.get(url).json() == saved.json()
