import json

from tests.project_api import update_project
from tests.legacy import legacy_project
from tests.test_generate import new_project


def save_style(client, project, style):
    return update_project(client, f"/api/projects/{project['id']}", json={"style": style})


def presets(client) -> dict:
    return client.get("/api/styles").json()["presets"]


def test_a_new_project_starts_with_the_lecture_preset(client, tmp_path):
    project = new_project(client, tmp_path)

    assert project["style"] == {
        "preset": "lecture",
        "font": "Noto Sans TC",
        "bold": False,
        "position": "bottom",
        "marginPct": 6,
        "align": "center",
        "order": "originalFirst",
        "decoration": {"type": "outline", "width": 0.3, "color": "#000000"},
        "original": {"sizePct": 5, "color": "#FFFFFF"},
        "translation": {"sizePct": 3.8, "color": "#FFE066"},
    }


def test_choosing_a_preset_saves_it_with_the_project(client, tmp_path):
    project = new_project(client, tmp_path)
    cinema = presets(client)["cinema"]

    response = save_style(client, project, cinema)

    assert response.status_code == 200, response.text
    stored = client.get(f"/api/projects/{project['id']}").json()["style"]
    assert stored["preset"] == "cinema"
    assert stored["font"] == "Noto Serif TC"
    assert stored["decoration"]["type"] == "box"


def test_changing_any_control_of_a_preset_makes_the_style_custom(client, tmp_path):
    project = new_project(client, tmp_path)
    style = {**project["style"], "bold": True}

    stored = save_style(client, project, style).json()["style"]

    assert stored["preset"] == "custom"
    assert stored["bold"] is True


def test_a_decoration_cannot_be_both_outline_and_box(client, tmp_path):
    project = new_project(client, tmp_path)
    both = {"type": "outline", "width": 0.3, "color": "#000000", "opacity": 0.6}

    response = save_style(client, project, {**project["style"], "decoration": both})

    assert response.status_code == 422
    assert client.get(f"/api/projects/{project['id']}").json()["style"] == project["style"]


def test_out_of_range_or_malformed_values_are_rejected(client, tmp_path):
    project = new_project(client, tmp_path)
    style = project["style"]
    bad = [
        {**style, "original": {"sizePct": 0, "color": "#FFFFFF"}},
        {**style, "translation": {"sizePct": 50, "color": "#FFE066"}},
        {**style, "original": {"sizePct": 5, "color": "white"}},
        {**style, "marginPct": -1},
        {**style, "marginPct": 41},
        {**style, "decoration": {"type": "outline", "width": 3, "color": "#000000"}},
        {**style, "decoration": {"type": "box", "color": "#000000", "opacity": 1.5}},
        {**style, "decoration": {"type": "shadow", "color": "#000000"}},
        {**style, "font": "Comic Sans"},
        {**style, "position": "left"},
        {**style, "preset": "karaoke"},
    ]

    assert [save_style(client, project, s).status_code for s in bad] == [422] * len(bad)


def test_every_preset_is_a_valid_style(client, tmp_path):
    project = new_project(client, tmp_path)

    for name, preset in presets(client).items():
        assert save_style(client, project, preset).json()["style"]["preset"] == name


def test_a_project_saved_before_styles_existed_reads_with_the_default(client, tmp_path, settings):
    old = legacy_project(settings, tmp_path, cues=False)
    path = settings.data_dir / "projects" / old["id"] / "project.json"
    document = json.loads(path.read_text("utf-8"))
    del document["style"]
    path.write_text(json.dumps(document), "utf-8")

    assert client.post(f"/api/projects/{old['id']}/open").json()["style"] == presets(client)["lecture"]
    assert client.get(f"/api/projects/{old['id']}").json()["style"] == presets(client)["lecture"]

