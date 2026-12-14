"""Lock individual highlight properties (p1-expansion #26)."""

from tests.test_semantic_styles import emphasis
from tests.test_semantics import SPEED, analyse, reply, span, two_cues

SECOND_LORA = SPEED.rindex("LoRA")  # the text has no emoji, so UTF-16 and scalar offsets agree


def setup(client, gateway, tmp_path):
    url, (first, second) = two_cues(client, tmp_path)
    gateway.llm_script = [reply(**{first: ("Highlight", 80, [
        span("三倍", "number", 90), span("LoRA", "concept", 60), span("LoRA", "concept", 55, occurrence=1),
    ]), second: ("Normal", 0, [])})]
    analyse(client, url)
    return url, first, second


def etag(client, url):
    return {"If-Match": client.get(url).headers["ETag"]}


def lock(client, url, cue_id, start=SECOND_LORA, **body):
    body = {"start": start, "end": start + 4, "text": SPEED, **body}
    return client.post(f"{url}/cues/{cue_id}/highlights", json=body, headers=etag(client, url))


def spans_of(client, url, cue_id, **query):
    return emphasis(client, url, intensity="high", **query)[cue_id]["spans"]


def occurrence(spans, start):
    return next(s for s in spans if s["range"]["start"] == start)


def test_locking_one_occurrence_keeps_its_color_while_unlocked_properties_follow_the_style(client, gateway, tmp_path):
    url, first, _ = setup(client, gateway, tmp_path)
    assert lock(client, url, first, properties={"color": "#ff0000"}).status_code == 201
    calls = len(gateway.llm_requests)

    for name in ("social", "educational"):
        found = spans_of(client, url, first, semanticStyle=name)
        locked, other = occurrence(found, SECOND_LORA), occurrence(found, SPEED.index("LoRA"))
        assert locked["properties"]["color"] == "#FF0000" and locked["sources"]["color"] == "manualRange"
        assert locked["sources"]["scale"] == "semanticStyle" and other["sources"]["color"] == "semanticStyle"
        assert other["properties"]["color"] != "#FF0000"
        assert locked["properties"]["scale"] == other["properties"]["scale"]
    assert len(gateway.llm_requests) == calls


def test_reanalysis_updates_unlocked_attributes_but_not_the_locked_one(client, gateway, tmp_path):
    url, first, second = setup(client, gateway, tmp_path)
    lock(client, url, first, properties={"color": "#ff0000"})
    gateway.llm_script = [reply(**{first: ("Highlight", 80, [
        span("LoRA", "concept", 20), span("LoRA", "concept", 99, occurrence=1),
    ]), second: ("Normal", 0, [])})]
    analyse(client, url, force=True)

    found = spans_of(client, url, first, semanticStyle="business")
    locked = occurrence(found, SECOND_LORA)
    assert locked["properties"]["color"] == "#FF0000"
    assert locked["properties"]["scale"] == 1.1 and locked["sources"]["scale"] == "semanticStyle"
    assert locked["origin"] == "manual" and len([s for s in found if s["range"]["start"] == SECOND_LORA]) == 1


def test_resolution_order_manual_range_then_cue_then_style_then_base(client, gateway, tmp_path):
    url, first, _ = setup(client, gateway, tmp_path)
    lock(client, url, first, properties={"scale": 1.5})
    patched = client.patch(
        f"{url}/cues/{first}/highlight-style", json={"properties": {"scale": 1.9, "color": "#00ff00", "motion": "pop"}},
        headers=etag(client, url),
    )
    assert patched.status_code == 200, patched.text
    found = spans_of(client, url, first)
    locked, other = occurrence(found, SECOND_LORA), occurrence(found, SPEED.index("LoRA"))
    assert (locked["properties"]["scale"], locked["sources"]["scale"]) == (1.5, "manualRange")
    assert (locked["properties"]["color"], locked["sources"]["color"]) == ("#00FF00", "manualCue")
    assert (other["properties"]["scale"], other["sources"]["scale"]) == (1.9, "manualCue")
    assert locked["sources"]["bold"] == "semanticStyle"


def test_unlock_follows_the_style_again_and_reset_brings_back_the_automatic_span(client, gateway, tmp_path):
    url, first, _ = setup(client, gateway, tmp_path)
    made = lock(client, url, first, properties={"color": "#ff0000", "scale": 1.5}, importance=70)
    highlight_id = client.get(f"{url}/cues/{first}/highlights").json()["items"][0]["id"]
    assert made.status_code == 201

    unlocked = client.patch(
        f"{url}/cues/{first}/highlights/{highlight_id}", json={"properties": {"color": None}}, headers=etag(client, url),
    )
    assert unlocked.status_code == 200
    review = client.get(f"{url}/cues/{first}/highlights").json()["items"][0]
    assert review["properties"] == {"scale": 1.5} and review["importance"] == 70
    assert occurrence(spans_of(client, url, first, semanticStyle="social"), SECOND_LORA)["sources"]["color"] == "semanticStyle"

    assert client.delete(f"{url}/cues/{first}/highlights/{highlight_id}", headers=etag(client, url)).status_code == 200
    assert client.get(f"{url}/cues/{first}/highlights").json()["items"] == []
    back = occurrence(spans_of(client, url, first), SECOND_LORA)
    assert back["origin"] == "model" and back["properties"]["scale"] != 1.5


def test_undo_removes_the_lock_and_redo_restores_it(client, gateway, tmp_path):
    url, first, _ = setup(client, gateway, tmp_path)
    lock(client, url, first, properties={"color": "#ff0000"})
    assert client.post(f"{url}/history/undo", headers=etag(client, url)).status_code == 200
    assert client.get(f"{url}/cues/{first}/highlights").json()["items"] == []
    assert occurrence(spans_of(client, url, first), SECOND_LORA)["sources"]["color"] == "semanticStyle"
    assert client.post(f"{url}/history/redo", headers=etag(client, url)).status_code == 200
    assert occurrence(spans_of(client, url, first), SECOND_LORA)["properties"]["color"] == "#FF0000"


def test_only_supported_properties_and_values_are_accepted(client, gateway, tmp_path):
    url, first, _ = setup(client, gateway, tmp_path)
    for properties in ({"font": "x"}, {"color": "red"}, {"scale": 9}, {"bold": "yes"}, {"motion": "spin"}):
        assert lock(client, url, first, properties=properties).status_code == 422, properties
    assert lock(client, url, first, importance=0).status_code == 422
    assert lock(client, url, first, properties={"color": "#ff0000"}).status_code == 201
    assert lock(client, url, first, properties={"color": "#00ff00"}).status_code == 422  # overlaps the first


def test_plain_range_removes_one_occurrence_and_importance_can_change(client, gateway, tmp_path):
    url, first, _ = setup(client, gateway, tmp_path)
    assert lock(client, url, first, kind="plain").status_code == 201
    found = spans_of(client, url, first)
    assert all(s["range"]["start"] != SECOND_LORA for s in found) and found
    plain = client.get(f"{url}/cues/{first}/highlights").json()["items"][0]
    rejected = client.patch(
        f"{url}/cues/{first}/highlights/{plain['id']}", json={"importance": 5}, headers=etag(client, url),
    )
    assert rejected.status_code == 422


def test_plain_caption_restoration_needs_a_review_of_the_manual_choices(client, gateway, tmp_path):
    url, first, _ = setup(client, gateway, tmp_path)
    lock(client, url, first, properties={"color": "#ff0000"})
    client.patch(f"{url}/cues/{first}/highlight-style", json={"properties": {"scale": 1.3}}, headers=etag(client, url))
    review = client.get(f"{url}/cues/{first}/highlights").json()
    assert review["manualCount"] == 2 and review["cueProperties"] == {"scale": 1.3}

    refused = client.post(f"{url}/cues/{first}/plain-caption", json={"confirmCount": 1}, headers=etag(client, url))
    assert refused.status_code == 409 and spans_of(client, url, first)
    done = client.post(f"{url}/cues/{first}/plain-caption", json={"confirmCount": 2}, headers=etag(client, url))
    assert done.status_code == 200
    assert spans_of(client, url, first) == []
    after = client.get(f"{url}/cues/{first}/highlights").json()
    assert after["plainCaption"] and after["manualCount"] == 0

    assert client.delete(f"{url}/cues/{first}/plain-caption", headers=etag(client, url)).status_code == 200
    assert spans_of(client, url, first)
    assert client.post(f"{url}/history/undo", headers=etag(client, url)).status_code == 200
    assert spans_of(client, url, first) == []


def test_editing_other_words_keeps_the_lock_on_its_occurrence(client, gateway, tmp_path):
    url, first, _ = setup(client, gateway, tmp_path)
    lock(client, url, first, properties={"color": "#ff0000"})
    cues = client.get(url).json()["cues"]
    cues[0]["text"] = "快速" + cues[0]["text"]
    saved = client.put(url, json={"cues": cues}, headers=etag(client, url))
    assert saved.status_code == 200, saved.text
    item = client.get(f"{url}/cues/{first}/highlights").json()["items"][0]
    assert not item["flagged"] and item["range"]["start"] == SECOND_LORA + 2


def test_cue_lock_unlocks_and_survives_reanalysis_and_plain_caption(client, gateway, tmp_path):
    url, first, second = setup(client, gateway, tmp_path)
    client.patch(f"{url}/cues/{first}/highlight-style", json={"properties": {"color": "#00ff00"}}, headers=etag(client, url))
    gateway.llm_script = [reply(**{first: ("Highlight", 80, [span("LoRA", "concept", 60)]), second: ("Normal", 0, [])})]
    analyse(client, url, force=True)
    assert all(s["sources"]["color"] == "manualCue" for s in spans_of(client, url, first))

    client.patch(f"{url}/cues/{first}/highlight-style", json={"properties": {"color": None}}, headers=etag(client, url))
    assert all(s["sources"]["color"] == "semanticStyle" for s in spans_of(client, url, first))

    client.post(f"{url}/cues/{first}/plain-caption", json={"confirmCount": 0}, headers=etag(client, url))
    gateway.llm_script = [reply(**{first: ("Highlight", 80, [span("LoRA", "concept", 60)]), second: ("Normal", 0, [])})]
    analyse(client, url, force=True)
    assert spans_of(client, url, first) == []  # reanalysis does not undo the user's plain caption


def test_base_style_fills_a_property_the_semantic_style_leaves_unset():
    from app import highlights

    values, sources = highlights.resolve({}, {}, {"color": "#112233"}, "cinema")
    assert (values["color"], sources["color"]) == ("#112233", "semanticStyle")
    assert sources["motion"] == "baseStyle" and values["bold"] is False
