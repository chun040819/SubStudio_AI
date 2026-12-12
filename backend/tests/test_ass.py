from tests.project_api import update_project
from tests import media_fixtures as media
from tests.test_generate import upload


def project_with(client, tmp_path, cues, size=media.LANDSCAPE, style=None, name="talk.mp4") -> dict:
    project = upload(client, media.silent(tmp_path / name, size)).json()
    edit: dict = {"cues": cues}
    if style:
        edit["style"] = {**project["style"], **style}
    response = update_project(client, f"/api/projects/{project['id']}", json=edit)
    assert response.status_code == 200, response.text
    return response.json()


def ass(client, project, mode="original"):
    response = client.get(f"/api/projects/{project['id']}/export/ass", params={"mode": mode})
    assert response.status_code == 200, response.text
    return response


def sections(text: str) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    current = ""
    for line in text.splitlines():
        if line.startswith("[") and line.endswith("]"):
            current = line[1:-1]
            found[current] = []
        elif line.strip():
            found[current].append(line)
    return found


def info(text: str) -> dict[str, str]:
    return dict(line.split(": ", 1) for line in sections(text)["Script Info"] if not line.startswith(";"))


def styles(text: str) -> dict[str, dict[str, str]]:
    lines = sections(text)["V4+ Styles"]
    fields = [f.strip() for f in lines[0].removeprefix("Format:").split(",")]
    rows = [dict(zip(fields, (v.strip() for v in line.removeprefix("Style:").split(",")))) for line in lines[1:]]
    return {row["Name"]: row for row in rows}


def events(text: str) -> list[tuple[str, str, str, str]]:
    """(start, end, style, text) of each Dialogue line."""
    lines = sections(text)["Events"]
    found = []
    for line in lines[1:]:
        _, start, end, style, _, _, _, _, _, body = line.removeprefix("Dialogue:").split(",", 9)
        found.append((start.strip(), end.strip(), style, body))
    return found


def picked(found: dict, expected: dict) -> bool:
    assert {key: found.get(key) for key in expected} == expected
    return True


CUES = [
    {"start": 3.5, "end": 5.25, "text": "第二句", "translation": "Second"},
    {"start": 0.0, "end": 1.2, "text": "第一句", "translation": "First"},
    {"start": 6.0, "end": 7.0, "text": "沒有翻譯", "translation": None},
]


def test_ass_export_sizes_the_lecture_preset_from_the_video_height(client, tmp_path):
    project = project_with(client, tmp_path, CUES)

    response = ass(client, project)

    assert 'filename="talk.ass"' in response.headers["content-disposition"]
    text = response.text
    assert picked(info(text), {"ScriptType": "v4.00+", "PlayResX": "320", "PlayResY": "180", "ScaledBorderAndShadow": "yes"})
    original = styles(text)["Original"]
    # Lecture: 5% of 180 px = 9 px em; libass sizes by ascent+descent (1.448 em in Noto Sans TC).
    assert picked(original, {
        "Fontname": "Noto Sans TC",
        "Fontsize": "13.03",
        "PrimaryColour": "&H00FFFFFF",
        "OutlineColour": "&H00000000",
        "Bold": "0",
        "BorderStyle": "1",
        "Outline": "0.54",
        "Shadow": "0",
        "Alignment": "2",
        "MarginL": "13",
        "MarginR": "13",
        "MarginV": "11",
    })
    translation = styles(text)["Translation"]
    assert (translation["Fontsize"], translation["PrimaryColour"]) == ("9.9", "&H0066E0FF")
    assert events(text) == [
        ("0:00:00.00", "0:00:01.20", "Original", "第一句"),
        ("0:00:03.50", "0:00:05.25", "Original", "第二句"),
        ("0:00:06.00", "0:00:07.00", "Original", "沒有翻譯"),
    ]


def test_translation_mode_uses_the_translation_style_and_leaves_untranslated_cues_out(client, tmp_path):
    project = project_with(client, tmp_path, CUES)

    response = ass(client, project, "translation")

    assert events(response.text) == [
        ("0:00:00.00", "0:00:01.20", "Translation", "First"),
        ("0:00:03.50", "0:00:05.25", "Translation", "Second"),
    ]


def test_bilingual_puts_both_rows_in_one_dialogue_switching_style(client, tmp_path):
    project = project_with(client, tmp_path, CUES)

    response = ass(client, project, "bilingual")

    assert 'filename="talk.bi.ass"' in response.headers["content-disposition"]
    assert events(response.text) == [
        ("0:00:00.00", "0:00:01.20", "Original", "第一句\\N{\\rTranslation}First"),
        ("0:00:03.50", "0:00:05.25", "Original", "第二句\\N{\\rTranslation}Second"),
        ("0:00:06.00", "0:00:07.00", "Original", "沒有翻譯"),
    ]


def test_bilingual_translation_first_starts_with_the_translation_style(client, tmp_path):
    project = project_with(client, tmp_path, CUES[:1], style={"order": "translationFirst"})

    assert events(ass(client, project, "bilingual").text) == [
        ("0:00:03.50", "0:00:05.25", "Translation", "Second\\N{\\rOriginal}第二句"),
    ]


def test_box_decoration_is_border_style_3_with_padding_and_opacity(client, tmp_path):
    cinema = client.get("/api/styles").json()["presets"]["cinema"]
    project = project_with(client, tmp_path, CUES, style=cinema)

    original = styles(ass(client, project).text)["Original"]

    # Padding 0.4% of 180 px; opacity 0.55 is alpha 0.45 = 0x73. Serif: 4.4% x 180 x 1.437.
    assert picked(original, {
        "Fontname": "Noto Serif TC",
        "Fontsize": "11.38",
        "BorderStyle": "3",
        "Outline": "0.72",
        "OutlineColour": "&H73000000",
        "BackColour": "&H73000000",
        "MarginV": "9",
    })


def test_position_and_align_pick_the_numpad_alignment(client, tmp_path):
    project = project_with(client, tmp_path, CUES, style={"position": "top", "align": "left", "bold": True})
    top = styles(ass(client, project).text)["Original"]
    project = project_with(client, tmp_path, CUES, style={"position": "middle", "align": "right"}, name="b.mp4")
    middle = styles(ass(client, project).text)["Original"]

    assert (top["Alignment"], top["MarginV"], top["Bold"]) == ("7", "11", "-1")
    # MarginV means nothing in the middle position.
    assert (middle["Alignment"], middle["MarginV"]) == ("6", "0")


def test_portrait_video_scales_from_its_own_height_and_width(client, tmp_path):
    project = project_with(client, tmp_path, CUES, size=media.PORTRAIT)

    text = ass(client, project).text

    original = styles(text)["Original"]
    assert picked(info(text), {"PlayResX": "180", "PlayResY": "320"})
    # 5% of 320 px x 1.448; margins 4% of 180 px wide and 6% of 320 px high.
    assert picked(original, {"Fontsize": "23.17", "Outline": "0.96", "MarginL": "7", "MarginV": "19"})


def test_line_breaks_and_override_characters_in_cue_text_are_made_safe(client, tmp_path):
    project = project_with(client, tmp_path, [{"start": 0, "end": 1, "text": "a {b}\\c\nd"}])

    assert events(ass(client, project).text)[0][3] == "a ｛b｝＼c\\Nd"
