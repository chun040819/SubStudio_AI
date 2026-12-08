from app.subtitles import render
from tests.test_generate import generate, new_project, segments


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
    assert export(client, project, "srt", mode="bilingual").status_code == 422


def test_export_orders_cues_by_start_even_when_given_unsorted():
    cues = [{"start": 3.5, "end": 5.25, "text": "Second"}, {"start": 0.0, "end": 1.2, "text": "First"}]

    assert render(cues, "srt") == (
        "1\n00:00:00,000 --> 00:00:01,200\nFirst\n\n"
        "2\n00:00:03,500 --> 00:00:05,250\nSecond\n"
    )
