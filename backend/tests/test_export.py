import json

from tests.test_generate import generate, new_project, segments
from tests.test_translate import translate


def export(client, project, kind, mode="original"):
    return client.get(f"/api/projects/{project['id']}/export/{kind}", params={"mode": mode})


def test_srt_export_numbers_cues_in_time_order(client, gateway, tmp_path):
    gateway.transcript = segments((3.5, 5.25, "Second"), (0.0, 1.2, "First"))
    _, project = generate(client, new_project(client, tmp_path))

    response = export(client, project, "srt")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-subrip")
    assert 'filename="talk.en.srt"' in response.headers["content-disposition"]
    assert response.text == (
        "1\n00:00:00,000 --> 00:00:01,200\nFirst\n\n"
        "2\n00:00:03,500 --> 00:00:05,250\nSecond\n"
    )


def test_vtt_export_uses_webvtt_timestamps(client, gateway, tmp_path):
    gateway.transcript = segments((0.0, 1.2, "First"), (3.5, 5.25, "Second"))
    _, project = generate(client, new_project(client, tmp_path))

    response = export(client, project, "vtt")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/vtt")
    assert 'filename="talk.en.vtt"' in response.headers["content-disposition"]
    assert response.text == (
        "WEBVTT\n\n"
        "00:00:00.000 --> 00:00:01.200\nFirst\n\n"
        "00:00:03.500 --> 00:00:05.250\nSecond\n"
    )


def test_empty_cue_list_exports_valid_empty_files(client, tmp_path):
    project = new_project(client, tmp_path)

    srt, vtt = export(client, project, "srt"), export(client, project, "vtt")

    assert (srt.status_code, srt.text) == (200, "")
    assert (vtt.status_code, vtt.text) == (200, "WEBVTT\n")
    assert 'filename="talk.srt"' in srt.headers["content-disposition"]


def test_unknown_format_or_mode_is_rejected(client, tmp_path):
    project = new_project(client, tmp_path)

    assert export(client, project, "doc").status_code == 422
    assert export(client, project, "srt", mode="both").status_code == 422


def test_export_orders_cues_by_start_even_when_stored_unsorted(client, tmp_path, settings):
    project = new_project(client, tmp_path)
    # Written straight to disk: the save endpoint itself always sorts.
    path = settings.data_dir / "projects" / project["id"] / "project.json"
    document = json.loads(path.read_text("utf-8"))
    document["cues"] = [
        {"id": "c_0002", "start": 3.5, "end": 5.25, "text": "Second", "translation": None},
        {"id": "c_0001", "start": 0.0, "end": 1.2, "text": "First", "translation": None},
    ]
    path.write_text(json.dumps(document), "utf-8")

    assert export(client, project, "srt").text == (
        "1\n00:00:00,000 --> 00:00:01,200\nFirst\n\n"
        "2\n00:00:03,500 --> 00:00:05,250\nSecond\n"
    )


def translated(client, gateway, tmp_path) -> dict:
    """Three Cues; the last one's Translation removed again."""
    project = new_project(client, tmp_path)
    cues = [
        {"start": 3.5, "end": 5.25, "text": "第二"},
        {"start": 0.0, "end": 1.2, "text": "第一"},
        {"start": 6.0, "end": 7.0, "text": "第三"},
    ]
    client.put(f"/api/projects/{project['id']}", json={"cues": cues})
    gateway.llm_script = [json.dumps({"items": [
        {"id": "c_0001", "text": "First"}, {"id": "c_0002", "text": "Second"}, {"id": "c_0003", "text": "Third"},
    ]})]
    _, project = translate(client, project)
    cues = project["cues"]
    cues[2] = {**cues[2], "translation": None}
    return client.put(f"/api/projects/{project['id']}", json={"cues": cues, "displayMode": "bilingual"}).json()


def test_display_mode_is_saved_with_the_project(client, gateway, tmp_path):
    project = translated(client, gateway, tmp_path)

    assert project["displayMode"] == "bilingual"
    bad = client.put(f"/api/projects/{project['id']}", json={"displayMode": "subtitles"})
    assert bad.status_code == 422


def test_translation_srt_has_translations_and_skips_untranslated_cues(client, gateway, tmp_path):
    project = translated(client, gateway, tmp_path)

    response = export(client, project, "srt", mode="translation")

    assert 'filename="talk.en.srt"' in response.headers["content-disposition"]
    assert response.text == (
        "1\n00:00:00,000 --> 00:00:01,200\nFirst\n\n"
        "2\n00:00:03,500 --> 00:00:05,250\nSecond\n"
    )


def test_bilingual_srt_has_two_lines_per_cue_original_first(client, gateway, tmp_path):
    project = translated(client, gateway, tmp_path)

    response = export(client, project, "srt", mode="bilingual")

    assert 'filename="talk.bi.srt"' in response.headers["content-disposition"]
    assert response.text == (
        "1\n00:00:00,000 --> 00:00:01,200\n第一\nFirst\n\n"
        "2\n00:00:03,500 --> 00:00:05,250\n第二\nSecond\n\n"
        "3\n00:00:06,000 --> 00:00:07,000\n第三\n"
    )


def test_bilingual_vtt_follows_the_style_order(client, gateway, tmp_path):
    project = translated(client, gateway, tmp_path)
    style = {**project["style"], "order": "translationFirst"}
    client.put(f"/api/projects/{project['id']}", json={"style": style})

    response = export(client, project, "vtt", mode="bilingual")

    assert response.text == (
        "WEBVTT\n\n"
        "00:00:00.000 --> 00:00:01.200\nFirst\n第一\n\n"
        "00:00:03.500 --> 00:00:05.250\nSecond\n第二\n\n"
        "00:00:06.000 --> 00:00:07.000\n第三\n"
    )
