import pytest

from app import protection
from app.config import get_settings
from app.jobs import JobRunner, get_runner
from app.main import app
from fastapi.testclient import TestClient
from tests.legacy import legacy_project

TEXT = "LoRA 😀 LoRA é 👩🏽‍💻 LoRA"


def units(text: str, scalar: int) -> int:
    """Browser (UTF-16) offset of a scalar offset."""
    return len(text[:scalar].encode("utf-16-le")) // 2


def match(project):
    return {"If-Match": f'"{project["revisionId"]}"'}


def opened(client, settings, tmp_path):
    legacy = legacy_project(settings, tmp_path)
    url = f"/api/projects/{legacy['id']}"
    project = client.post(f"{url}/open").json()
    cues = [{**c, "text": TEXT if c["id"] == "c_0001" else c["text"]} for c in project["cues"]]
    response = client.put(url, headers=match(project), json={"cues": cues})
    assert response.status_code == 200, response.text
    return url, response.json()


def protect(client, url, project, start, end, text=TEXT, cue="c_0001"):
    body = {"start": units(text, start), "end": units(text, end), "text": text}
    return client.post(f"{url}/cues/{cue}/protections", headers=match(project), json=body)


def edit(client, url, project, text):
    cues = [{**c, "text": text if c["id"] == "c_0001" else c["text"]} for c in project["cues"]]
    response = client.put(url, headers=match(project), json={"cues": cues})
    assert response.status_code == 200, response.text
    return response.json()


def ranges(project):
    return project["cues"][0]["protectedRanges"]


def test_browser_offsets_never_split_graphemes():
    # Selecting half of a surrogate pair, a combining pair or a ZWJ emoji widens to the whole.
    start = TEXT.index("😀")
    assert protection.from_utf16(TEXT, units(TEXT, start) + 1, units(TEXT, start) + 2) == (start, start + 1)
    accent = TEXT.index("é")
    assert protection.from_utf16(TEXT, units(TEXT, accent), units(TEXT, accent) + 1) == (accent, accent + 2)
    family = TEXT.index("👩")
    assert protection.from_utf16(TEXT, units(TEXT, family) + 3, units(TEXT, family) + 4) == (family, family + 4)
    with pytest.raises(protection.ProtectionError):
        protection.from_utf16(TEXT, 5, 999)


def test_second_occurrence_stays_protected_through_edits_reload_and_undo(client, settings, tmp_path):
    url, project = opened(client, settings, tmp_path)
    second = TEXT.index("LoRA", 1)
    response = protect(client, url, project, second, second + 4)
    assert response.status_code == 201, response.text
    saved = response.json()
    (item,) = ranges(saved)
    assert (item["start"], item["end"], item["text"], item["cueId"], item["row"]) == (second, second + 4, "LoRA", "c_0001", 0)
    assert item["hash"] == protection.text_hash("LoRA") and not item["flagged"]

    # An edit before the range moves it; the other LoRA stays unlocked.
    edited = edit(client, url, saved, "Intro: " + TEXT)
    (moved,) = ranges(edited)
    assert edited["cues"][0]["text"][moved["start"]:moved["end"]] == "LoRA"
    assert moved["start"] == second + len("Intro: ") and not moved["flagged"]

    # Edit after the range leaves it alone.
    tail = edit(client, url, edited, "Intro: " + TEXT + "!")
    assert ranges(tail)[0]["start"] == moved["start"]

    # Reload from disk.
    app.dependency_overrides[get_settings] = lambda: settings
    runner = JobRunner()
    app.dependency_overrides[get_runner] = lambda: runner
    with TestClient(app) as restarted:
        reopened = restarted.post(f"{url}/open").json()
        assert ranges(reopened) == ranges(tail)
        reverted = restarted.post(f"{url}/history/undo", headers=match(reopened)).json()
        assert ranges(reverted) == ranges(edited)
        reverted = restarted.post(f"{url}/history/undo", headers=match(reverted)).json()
        assert ranges(reverted) == ranges(saved)
        reverted = restarted.post(f"{url}/history/undo", headers=match(reverted)).json()
        assert "protectedRanges" not in reverted["cues"][0]


def test_touched_duplicate_is_flagged_then_unlocked(client, settings, tmp_path):
    url, project = opened(client, settings, tmp_path)
    second = TEXT.index("LoRA", 1)
    saved = protect(client, url, project, second, second + 4).json()
    # Rewriting the protected word while another LoRA exists is ambiguous.
    changed = edit(client, url, saved, TEXT[:second] + "Lora" + TEXT[second + 4:])
    (item,) = ranges(changed)
    assert item["flagged"]
    unlocked = client.delete(f"{url}/cues/c_0001/protections/{item['id']}", headers=match(changed))
    assert unlocked.status_code == 200 and ranges(unlocked.json()) == []


def test_unique_text_reanchors_after_surrounding_rewrite(client, settings, tmp_path):
    url, project = opened(client, settings, tmp_path)
    plain = edit(client, url, project, "tune the Wan2 model")
    saved = protect(client, url, plain, 9, 13, text="tune the Wan2 model").json()
    moved = edit(client, url, saved, "Wan2 model tuning")
    (item,) = ranges(moved)
    assert (item["start"], item["end"], item["flagged"]) == (0, 4, False)


def test_rejects_stale_text_overlap_and_blank(client, settings, tmp_path):
    url, project = opened(client, settings, tmp_path)
    assert protect(client, url, project, 0, 4, text="old text").status_code == 422
    assert protect(client, url, project, 4, 5).status_code == 422
    saved = protect(client, url, project, 0, 4).json()
    assert protect(client, url, saved, 2, 6).status_code == 422
    assert protect(client, url, saved, 0, 4, cue="c_9999").status_code == 404


def test_row_follows_cue_order_after_cues_are_reordered(client, settings, tmp_path):
    url, project = opened(client, settings, tmp_path)
    saved = protect(client, url, project, 0, 4).json()
    assert ranges(saved)[0]["row"] == 0
    later = {**saved["cues"][0], "start": 3.0, "end": 3.5}
    kept = client.put(url, headers=match(saved), json={"cues": [later, saved["cues"][1]]})
    assert kept.status_code == 200
    moved = next(c for c in kept.json()["cues"] if c["id"] == "c_0001")
    assert moved["protectedRanges"][0]["row"] == 1


def _suggest(client, gateway, url, project, text):
    from tests.test_generate import finish
    from tests.test_translate import reply

    gateway.llm_script = [reply(("c_0001", text), ("c_0003", "world"))]
    started = client.post(f"{url}/jobs", json={"type": "polish"})
    assert finish(client, started.json()["jobId"])["status"] == "done"
    return client.get(url).json()


def test_polish_never_suggests_changes_to_protected_text(client, gateway, settings, tmp_path):
    url, project = opened(client, settings, tmp_path)
    saved = protect(client, url, project, 0, 4).json()
    assert _suggest(client, gateway, url, saved, TEXT.replace("LoRA", "Lora", 1))["polishSuggestions"] == {}
    # Changes elsewhere in the Cue are still offered and keep the protection in place.
    suggested = _suggest(client, gateway, url, saved, TEXT + "!")
    proposals = suggested["polishSuggestions"]
    assert list(proposals) == ["c_0001"]
    accepted = client.post(f"{url}/polish/review", headers=match(suggested),
                           json={"action": "accept", "suggestions": proposals})
    assert accepted.status_code == 200, accepted.text
    assert ranges(accepted.json())[0]["text"] == "LoRA" and not ranges(accepted.json())[0]["flagged"]


def test_polish_accept_rejects_a_suggestion_that_became_protected_after_it_was_made(client, gateway, settings, tmp_path):
    url, project = opened(client, settings, tmp_path)
    suggested = _suggest(client, gateway, url, project, TEXT.replace("LoRA", "Lora", 1))
    proposals = suggested["polishSuggestions"]
    locked = protect(client, url, suggested, 0, 4).json()
    response = client.post(f"{url}/polish/review", headers=match(locked),
                           json={"action": "accept", "suggestions": proposals})
    assert response.status_code == 409


def test_asr_replacement_keeps_protected_text_that_survives(client, gateway, tmp_path):
    from uuid import uuid4

    from tests.test_generate import generate, new_project, segments

    gateway.transcript = segments((0, 2, "Train the LoRA model"))
    _, first = generate(client, new_project(client, tmp_path))
    url = f"/api/projects/{first['id']}"
    text = first["cues"][0]["text"]
    start = text.index("LoRA")
    cue = first["cues"][0]["id"]
    body = {"start": start, "end": start + 4, "text": text}
    protected = client.post(f"{url}/cues/{cue}/protections", headers=match(first), json=body).json()

    def apply_run(transcript):
        gateway.transcript = segments((0, 2, transcript))
        _, current = generate(client, protected)
        runs = client.get(f"{url}/runs").json()["runs"]
        return client.post(
            f"{url}/runs/{runs[-1]['id']}/apply",
            headers={**match(current), "Idempotency-Key": uuid4().hex}, json={"mode": "full", "confirmed": True},
        )

    kept = apply_run("Train the LoRA models")
    assert kept.status_code == 200, kept.text
    (item,) = kept.json()["cues"][0]["protectedRanges"]
    assert item["text"] == "LoRA" and not item["flagged"]
