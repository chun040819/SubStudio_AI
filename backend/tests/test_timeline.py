from tests.media_fixtures import long_video
from tests.project_api import update_project
from tests.test_draft_commit import commit, preview
from tests.test_projects import upload


def span(start, end):
    return {"start": start, "end": end}


def test_source_edl_mapping_and_undo(client, tmp_path):
    project = upload(client, long_video(tmp_path / "minute.mp4", 1)).json()
    url = f"/api/projects/{project['id']}"
    project = update_project(client, url, json={
        "cues": [{"start": 20, "end": 21, "text": "Original", "translation": "原文"}],
    }).json()
    headers = {"If-Match": f'"{project["revisionId"]}"'}
    command = {"action": "remove", "timeBase": "source", "ranges": [span(10, 15)]}
    reviewed = client.post(f"{url}/timeline/preview", headers=headers, json=command)
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["previewDurationSec"] == 55
    assert client.get(url).json()["revisionId"] == project["revisionId"]

    edit = client.post(f"{url}/timeline", headers=headers, json=command)
    assert edit.status_code == 200, edit.text
    assert edit.json()["cutIntervals"] == [span(10, 15)]
    assert client.get(url).json()["cues"] == project["cues"]

    def mapping(start, end, **options):
        response = client.post(f"{url}/timeline/map", json={"ranges": [span(start, end)], **options})
        assert response.status_code == 200, response.text
        return response.json()["segments"]

    assert mapping(20, 21, timeBase="source") == [{"source": span(20, 21), "preview": span(15, 16)}]
    assert mapping(30, 40) == [{"source": span(35, 45), "preview": span(30, 40)}]
    assert mapping(30, 40, timeBase="source") == [{"source": span(30, 40), "preview": span(25, 35)}]
    assert mapping(8, 12) == [
        {"source": span(8, 10), "preview": span(8, 10)},
        {"source": span(15, 17), "preview": span(10, 12)},
    ]
    assert client.post(f"{url}/timeline", headers=headers, json=command).status_code == 412
    undone = client.post(f"{url}/history/undo", headers={"If-Match": edit.headers["ETag"]})
    assert undone.status_code == 200, undone.text
    assert client.get(f"{url}/timeline").json()["previewDurationSec"] == 60
    assert mapping(20, 21, timeBase="source") == [{"source": span(20, 21), "preview": span(20, 21)}]
    assert undone.json()["cues"] == project["cues"]


def test_timeline_edits_merge_and_preserve_gaps(client, tmp_path):
    project = upload(client, long_video(tmp_path / "minute.mp4", 1)).json()
    url = f"/api/projects/{project['id']}/timeline"
    headers = {"If-Match": f'"{project["revisionId"]}"'}

    def edit(action, ranges, *, status=200, **options):
        response = client.post(url, headers=headers, json={"action": action, "ranges": ranges, **options})
        assert response.status_code == status, response.text
        if status == 200:
            headers["If-Match"] = response.headers["ETag"]
        return response.json()

    for invalid in ([span(0, 60)], [span(40, 61)], [span(10, 10)], [span(20, 10)], [span(-1, 10)]):
        edit("remove", invalid, status=422)
    assert client.get(url).headers["ETag"] == headers["If-Match"]

    merged = edit("remove", [span(10, 15), span(12, 18), span(18, 20), span(10, 15)])
    assert merged["cutIntervals"] == [span(10, 20)]
    assert merged["previewDurationSec"] == 50

    kept = edit("keep", [span(8, 12)])
    assert kept["cutIntervals"] == [span(0, 8), span(10, 20), span(22, 60)]
    assert kept["previewDurationSec"] == 4

    restored = edit("restore", [span(12, 18)], timeBase="source")
    assert restored["cutIntervals"] == [span(0, 8), span(10, 12), span(18, 20), span(22, 60)]
    assert restored["previewDurationSec"] == 10

    trimmed = edit("trim", [span(1, 9)])
    assert trimmed["cutIntervals"] == [span(0, 9), span(10, 12), span(18, 20), span(21, 60)]
    assert trimmed["previewDurationSec"] == 8

    restored_join = edit("restore", [span(0.5, 1.5)])
    assert restored_join["cutIntervals"] == [span(0, 9), span(18, 20), span(21, 60)]
    assert restored_join["previewDurationSec"] == 10


def test_manual_and_draft_previews_share_cut_boundaries(client, tmp_path):
    uploaded = upload(client, long_video(tmp_path / "minute.mp4", 1)).json()
    url = f"/api/projects/{uploaded['id']}"
    project = update_project(client, url, json={
        "cues": [{"start": 9, "end": 11, "text": "Original", "translation": "原文"}],
    }).json()
    headers = {"If-Match": f'"{project["revisionId"]}"'}
    source = client.get(f"{url}/video").content
    cuts = [span(10, 15)]
    command = {"action": "remove", "timeBase": "source", "ranges": cuts}
    manual = client.post(f"{url}/timeline/preview", headers=headers, json=command).json()

    draft = client.post(f"{url}/drafts", json={"name": "Alternative"}).json()["drafts"][0]
    plan = f"{url}/drafts/{draft['id']}"
    draft = client.patch(plan, json={"version": draft["version"], "cutIntervals": cuts}).json()["drafts"][0]
    reviewed = preview(client, plan, draft, ["cut-0"])
    assert manual["cutIntervals"] == reviewed["cutIntervals"] == cuts
    assert manual["previewDurationSec"] == reviewed["duration"]["afterUs"] / 1_000_000
    assert manual["warnings"] == ["CUE_BOUNDARY", "TRANSLATION_BOUNDARY"]
    assert set(manual["warnings"]).issubset(reviewed["warnings"])

    applied = commit(client, plan, reviewed["identity"])
    assert applied.status_code == 200, applied.text
    after_draft = client.get(f"{url}/timeline").json()
    undone = client.post(f"{url}/history/undo", headers={"If-Match": f'"{applied.json()["revisionId"]}"'})
    assert undone.status_code == 200, undone.text
    edited = client.post(f"{url}/timeline", headers={"If-Match": undone.headers["ETag"]}, json=command)
    assert edited.status_code == 200, edited.text
    assert edited.json()["segments"] == after_draft["segments"]
    undone = client.post(f"{url}/history/undo", headers={"If-Match": edited.headers["ETag"]})
    assert undone.status_code == 200, undone.text
    assert client.get(f"{url}/timeline").json()["previewDurationSec"] == 60
    assert undone.json()["cues"] == project["cues"]
    assert client.get(f"{url}/video").content == source
