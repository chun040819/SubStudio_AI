"""Portable Project Glossary (p1-expansion #19)."""

from tests import media_fixtures as media
from tests.project_api import update_project
from tests.test_projects import upload

ENTRY = {
    "canonical": "LoRA", "aliases": ["Low-Rank Adaptation"], "variants": ["Laura", "羅拉"],
    "language": "en", "domain": "machine learning", "note": "Not the name Laura",
}


def make_project(client, tmp_path, name, cues=()):
    project = upload(client, media.speech(tmp_path / f"{name}.mp4")).json()
    url = f"/api/projects/{project['id']}"
    update_project(client, url, json={"cues": [{"start": a, "end": b, "text": t} for a, b, t in cues]})
    return url


def put(client, url, **body):
    return client.put(f"{url}/glossary", json=body)


def test_edit_every_field_of_a_term(client, tmp_path):
    url = make_project(client, tmp_path, "a")

    saved = put(client, url, entries=[ENTRY]).json()

    assert saved["version"] == 1
    item = saved["items"][0]
    assert {k: v for k, v in item.items() if k != "id"} == ENTRY
    assert client.get(f"{url}/glossary").json() == saved

    edited = put(client, url, entries=[{**ENTRY, "aliases": [], "note": "x", "domain": "vision"}], expectedVersion=1).json()
    assert edited["version"] == 2 and edited["items"][0]["domain"] == "vision" and edited["items"][0]["aliases"] == []


def test_stale_version_is_rejected(client, tmp_path):
    url = make_project(client, tmp_path, "a")
    put(client, url, entries=[ENTRY])

    assert put(client, url, entries=[], expectedVersion=0).status_code == 409
    assert len(client.get(f"{url}/glossary").json()["items"]) == 1


def test_invalid_entries_report_every_field(client, tmp_path):
    url = make_project(client, tmp_path, "a")

    reply = put(client, url, entries=[
        {"canonical": " ", "language": "not a tag!"},
        {**ENTRY, "aliases": ["ok", ""], "bogus": 1},
        {"canonical": "lora", "language": "EN"},
        {"canonical": "x" * 201},
    ])

    assert reply.status_code == 422
    paths = {e["path"] for e in reply.json()["errors"]}
    assert paths >= {
        "entries[0].canonical", "entries[0].language", "entries[1].aliases[1]", "entries[1].bogus",
        "entries[2].canonical", "entries[3].canonical",
    }
    assert client.get(f"{url}/glossary").json()["items"] == []


def test_json_round_trip_into_another_project_is_an_independent_copy(client, tmp_path):
    source = make_project(client, tmp_path, "a")
    other = make_project(client, tmp_path, "b")
    put(client, source, entries=[ENTRY, {"canonical": "學習率", "language": "zh-TW", "variants": ["學習律"]}])

    exported = client.get(f"{source}/glossary").json()
    imported = put(client, other, entries=exported["items"]).json()
    assert [{k: v for k, v in i.items() if k != "id"} for i in imported["items"]] == [
        {k: v for k, v in i.items() if k != "id"} for i in exported["items"]
    ]

    put(client, other, entries=[{**imported["items"][0], "canonical": "LoRA v2"}])
    assert client.get(f"{source}/glossary").json() == exported


def test_csv_round_trip_keeps_mixed_scripts_commas_quotes_and_lines(client, tmp_path):
    source = make_project(client, tmp_path, "a")
    other = make_project(client, tmp_path, "b")
    entries = [
        ENTRY,
        {"canonical": "學習率, \"lr\"", "aliases": ["learning rate", "ＬＲ"], "variants": ["學習律"],
         "language": "zh-TW", "domain": "", "note": "line one\nline two"},
        {"canonical": "café", "language": "fr"},
    ]
    put(client, source, entries=entries)

    csv_text = client.get(f"{source}/glossary", params={"format": "csv"})
    assert csv_text.headers["content-type"].startswith("text/csv")
    imported = put(client, other, csv="﻿" + csv_text.text).json()

    original = client.get(f"{source}/glossary").json()["items"]
    assert [{k: v for k, v in i.items() if k != "id"} for i in imported["items"]] == [
        {k: v for k, v in i.items() if k != "id"} for i in original
    ]
    assert client.get(f"{other}/glossary", params={"format": "csv"}).text == csv_text.text


def test_malformed_csv_is_rejected_without_changing_the_glossary(client, tmp_path):
    url = make_project(client, tmp_path, "a")
    put(client, url, entries=[ENTRY])

    for bad in ("term,note\nx,y\n", "canonical,note\nonly-one-cell\n", "canonical,note\n\"unterminated"):
        reply = put(client, url, csv=bad)
        assert reply.status_code == 422, bad
    assert [i["canonical"] for i in client.get(f"{url}/glossary").json()["items"]] == ["LoRA"]


def test_body_needs_exactly_one_source(client, tmp_path):
    url = make_project(client, tmp_path, "a")

    assert put(client, url).status_code == 422
    assert put(client, url, entries=[], csv="canonical\n").status_code == 422


def test_importing_never_rewrites_cues(client, tmp_path):
    cues = [(0.0, 1.0, "we tuned Laura on the Laura dataset")]
    url = make_project(client, tmp_path, "a", cues)
    before = client.get(url)

    put(client, url, entries=[ENTRY])

    after = client.get(url)
    assert after.json()["cues"] == before.json()["cues"]
    assert after.headers["ETag"] == before.headers["ETag"]


def test_ids_are_stable_for_own_terms_and_never_imported(client, tmp_path):
    url = make_project(client, tmp_path, "a")
    other = make_project(client, tmp_path, "b")

    first = put(client, url, entries=[{"id": "g_mine", **ENTRY}]).json()["items"][0]
    assert first["id"] != "g_mine"
    again = put(client, url, entries=[{**first, "note": "edited"}]).json()["items"][0]
    assert again["id"] == first["id"]
    assert put(client, other, entries=[first]).json()["items"][0]["id"] != first["id"]


def test_notes_may_hold_tabs_and_windows_line_endings(client, tmp_path):
    url = make_project(client, tmp_path, "a")

    csv_text = 'canonical,note\r\nLoRA,"a\tb\r\nc"\r\n'
    assert put(client, url, csv=csv_text).json()["items"][0]["note"] == "a\tb\nc"


def test_csv_copy_edits_leave_the_source_alone(client, tmp_path):
    source = make_project(client, tmp_path, "a")
    other = make_project(client, tmp_path, "b")
    put(client, source, entries=[ENTRY])
    before = client.get(f"{source}/glossary").json()

    put(client, other, csv=client.get(f"{source}/glossary", params={"format": "csv"}).text)
    put(client, other, entries=[])

    assert client.get(f"{source}/glossary").json() == before


def test_unknown_project_is_not_found(client):
    assert client.get("/api/projects/nope/glossary").status_code == 404
