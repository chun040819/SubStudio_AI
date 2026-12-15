import json
from random import Random

from app.timeline import Timeline, cut_warnings

from tests.media_fixtures import long_video
from tests.project_api import update_project
from tests.test_draft_commit import commit, preview
from tests.test_projects import upload


def span(start, end):
    return {"start": start, "end": end}


def micros(start, end):
    return {"startUs": round(start * 1_000_000), "endUs": round(end * 1_000_000)}


def stage(client, url, action, ranges, *, status=200, **options):
    draft = client.post(f"{url}/drafts", json={"name": action}).json()["drafts"][-1]
    plan = f"{url}/drafts/{draft['id']}"
    response = client.patch(plan, json={
        "version": draft["version"], "timelineEdit": {"action": action, "ranges": ranges, **options},
    })
    assert response.status_code == status, response.text
    saved = response.json()["drafts"][-1] if status == 200 else draft
    return plan, saved


def apply(client, url, action, ranges, **options):
    plan, draft = stage(client, url, action, ranges, **options)
    reviewed = preview(client, plan, draft, ["timeline"])
    result = commit(client, plan, reviewed["identity"])
    assert result.status_code == 200, result.text
    return client.get(f"{url}/timeline").json()


def mapping(client, url, ranges, **options):
    response = client.post(f"{url}/timeline/map", json={"ranges": ranges, **options})
    assert response.status_code == 200, response.text
    return response.json()["segments"]


def undo(client, url, revision):
    response = client.post(f"{url}/history/undo", headers={"If-Match": f'"{revision}"'})
    assert response.status_code == 200, response.text
    return response.json()


def test_source_edl_mapping_and_undo(client, tmp_path):
    project = upload(client, long_video(tmp_path / "minute.mp4", 1)).json()
    url = f"/api/projects/{project['id']}"
    project = update_project(client, url, json={
        "cues": [{"start": 20, "end": 21, "text": "Original", "translation": "原文"}],
    }).json()
    plan, draft = stage(client, url, "remove", [micros(10, 15)], timeBase="source")
    reviewed = preview(client, plan, draft, ["timeline"])
    assert reviewed["duration"]["afterUs"] == 55_000_000
    assert client.get(url).json()["revisionId"] == project["revisionId"]
    edit = commit(client, plan, reviewed["identity"])
    assert edit.status_code == 200, edit.text
    assert client.get(url).json()["cutIntervals"] == [span(10, 15)]
    assert client.get(url).json()["cues"] == project["cues"]

    assert mapping(client, url, [micros(20, 21)], timeBase="source") == [
        {"source": micros(20, 21), "preview": micros(15, 16)},
    ]
    assert mapping(client, url, [micros(30, 40)]) == [{"source": micros(35, 45), "preview": micros(30, 40)}]
    assert mapping(client, url, [micros(30, 40)], timeBase="source") == [
        {"source": micros(30, 40), "preview": micros(25, 35)},
    ]
    assert mapping(client, url, [micros(8, 12)]) == [
        {"source": micros(8, 10), "preview": micros(8, 10)},
        {"source": micros(15, 17), "preview": micros(10, 12)},
    ]
    undone = undo(client, url, edit.json()["revisionId"])
    assert client.get(f"{url}/timeline").json()["previewDurationSec"] == 60
    assert mapping(client, url, [micros(20, 21)], timeBase="source") == [
        {"source": micros(20, 21), "preview": micros(20, 21)},
    ]
    assert undone["cues"] == project["cues"]


def test_timeline_edits_merge_and_preserve_gaps(client, tmp_path):
    project = upload(client, long_video(tmp_path / "minute.mp4", 1)).json()
    url = f"/api/projects/{project['id']}"
    for invalid in (micros(0, 60), micros(40, 61), micros(10, 10), micros(20, 10), micros(-1, 10)):
        stage(client, url, "remove", [invalid], status=422)
    assert client.get(url).json()["revisionId"] == project["revisionId"]

    merged = apply(client, url, "remove", [micros(10, 15), micros(12, 18), micros(18, 20), micros(10, 15)])
    assert merged["cutIntervals"] == [span(10, 20)]
    assert merged["previewDurationSec"] == 50

    kept = apply(client, url, "keep", [micros(8, 12)])
    assert kept["cutIntervals"] == [span(0, 8), span(10, 20), span(22, 60)]
    assert kept["previewDurationSec"] == 4

    restored = apply(client, url, "restore", [micros(12, 18)], timeBase="source")
    assert restored["cutIntervals"] == [span(0, 8), span(10, 12), span(18, 20), span(22, 60)]
    assert restored["previewDurationSec"] == 10

    trimmed = apply(client, url, "trim", [micros(1, 9)])
    assert trimmed["cutIntervals"] == [span(0, 9), span(10, 12), span(18, 20), span(21, 60)]
    restored_join = apply(client, url, "restore", [micros(0.5, 1.5)])
    assert restored_join["cutIntervals"] == [span(0, 9), span(18, 20), span(21, 60)]
    assert restored_join["previewDurationSec"] == 10


def test_typed_and_legacy_draft_previews_share_cut_boundaries(client, tmp_path):
    uploaded = upload(client, long_video(tmp_path / "minute.mp4", 1)).json()
    url = f"/api/projects/{uploaded['id']}"
    project = update_project(client, url, json={
        "cues": [{"start": 9, "end": 11, "text": "Original", "translation": "原文"}],
    }).json()
    source = client.get(f"{url}/video").content
    cuts = [span(10, 15)]

    draft = client.post(f"{url}/drafts", json={"name": "Alternative"}).json()["drafts"][-1]
    plan = f"{url}/drafts/{draft['id']}"
    draft = client.patch(plan, json={"version": draft["version"], "cutIntervals": cuts}).json()["drafts"][-1]
    reviewed = preview(client, plan, draft, ["cut-0"])
    typed_plan, typed = stage(client, url, "remove", [micros(10, 15)])
    manual = preview(client, typed_plan, typed, ["timeline"])
    assert manual["cutIntervals"] == reviewed["cutIntervals"] == cuts
    assert manual["duration"] == reviewed["duration"]
    assert manual["warnings"] == reviewed["warnings"] == [
        "SOURCE_TIMED_CUES", "CUE_BOUNDARY", "TRANSLATION_BOUNDARY", "SPEECH_EVIDENCE_UNAVAILABLE", "CUE_REVIEW_REQUIRED",
    ]

    result = commit(client, plan, reviewed["identity"])
    assert result.status_code == 200, result.text
    assert commit(client, typed_plan, manual["identity"]).status_code == 412
    after_legacy = client.get(f"{url}/timeline").json()
    undo(client, url, result.json()["revisionId"])
    after_typed = apply(client, url, "remove", [micros(10, 15)])
    assert after_typed["segments"] == after_legacy["segments"]
    undone = undo(client, url, after_typed["revisionId"])
    assert client.get(f"{url}/timeline").json()["previewDurationSec"] == 60
    assert undone["cues"] == project["cues"]
    assert client.get(f"{url}/video").content == source


def test_generated_cut_intervals_conserve_duration_and_invert(client, tmp_path):
    project = upload(client, long_video(tmp_path / "minute.mp4", 1)).json()
    url = f"/api/projects/{project['id']}"
    rng = Random(11)
    for count in (0, 2, 6, 10):
        edges = sorted(rng.sample(range(1, 60), count))
        cuts = list(zip(edges[::2], edges[1::2]))
        edl = apply(client, url, "remove", [micros(start, end) for start, end in cuts]) if cuts else (
            client.get(f"{url}/timeline").json()
        )
        expected = 60 - sum(end - start for start, end in cuts)
        assert edl["previewDurationSec"] == expected
        forward = mapping(client, url, [micros(0, 60)], timeBase="source")
        assert mapping(client, url, [micros(0, expected)]) == forward
        assert sum(item["source"]["endUs"] - item["source"]["startUs"] for item in forward) == expected * 1_000_000
        for start, end in cuts:
            assert mapping(client, url, [micros(start, end)], timeBase="source") == []
        if cuts:
            undo(client, url, edl["revisionId"])


def test_preview_time_step_keeps_source_ranges_after_revalidation(client, tmp_path):
    uploaded = upload(client, long_video(tmp_path / "minute.mp4", 1)).json()
    url = f"/api/projects/{uploaded['id']}"
    apply(client, url, "remove", [micros(10, 15)])
    plan, draft = stage(client, url, "remove", [micros(30, 40)])
    reviewed = preview(client, plan, draft, ["timeline"])
    assert draft["timelineStep"]["sourceRangesUs"] == [[35_000_000, 45_000_000]]

    changed = apply(client, url, "remove", [micros(0, 2)])
    assert commit(client, plan, reviewed["identity"]).status_code == 412
    response = client.post(f"{plan}/revalidate", headers={"Idempotency-Key": "rebase-preview"}, json={
        "expectedDraftVersion": draft["version"], "currentRevision": changed["revisionId"],
    })
    assert response.status_code == 200, response.text
    updated = next(value for value in response.json()["drafts"] if value["id"] == draft["id"])
    assert preview(client, plan, updated, ["timeline"])["cutIntervals"] == [
        span(0, 2), span(10, 15), span(35, 45),
    ]


def test_merging_existing_cuts_reports_the_new_speech_join(tmp_path):
    (tmp_path / "asr.json").write_text(json.dumps({"segments": [span(9, 17)]}))
    before = Timeline(60, [span(10, 12), span(14, 16)])
    after = before.apply(before.plan("remove", [span(12, 14)], "source"))
    assert cut_warnings(before, after, {"originalAsrFile": "asr.json"}, tmp_path, set()) == ["SPEECH_JOIN"]
