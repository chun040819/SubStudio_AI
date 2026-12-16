"""Shorten pauses with adjustable pacing (p1-expansion #31)."""

import pytest

from app import pauses
from tests.media_fixtures import tones
from tests.test_cue_sync import cue
from tests.test_projects import upload
from tests.test_timeline import apply, micros
from app import projectdb

S = 1_000_000


def detect(client, url, **options):
    return client.post(f"{url}/pauses", json=options)


def project_url(client, path):
    return f"/api/projects/{upload(client, path).json()['id']}"


# ---- the pacing rules, exactly -------------------------------------------------

def test_presets_use_the_documented_thresholds_and_retention():
    assert pauses.PACING == {"natural": (2.0, 0.8), "balanced": (1.5, 0.5), "fast": (1.0, 0.25)}
    assert pauses.DEFAULT_PACING == "balanced"


@pytest.mark.parametrize("name, threshold", [("natural", 2 * S), ("balanced", 1.5 * S), ("fast", 1 * S)])
def test_a_pause_is_only_shortened_when_strictly_longer_than_the_threshold(name, threshold):
    rule = pauses.rule_for(name)
    threshold = int(threshold)
    assert pauses.shorten((10 * S, 10 * S + threshold), rule) is None
    assert pauses.shorten((10 * S, 10 * S + threshold - 1), rule) is None
    assert pauses.shorten((10 * S, 10 * S + threshold + 1), rule) is not None


def test_balanced_removes_the_middle_2_5_seconds_of_a_3_second_pause():
    rule = pauses.rule_for("balanced")
    assert pauses.shorten((10 * S, 13 * S), rule) == (10 * S + 250_000, 13 * S - 250_000)
    assert pauses.shorten((10 * S, int(11.5 * S)), rule) is None  # 1.5 s stays untouched


def test_an_odd_retention_splits_to_the_microsecond():
    rule = pauses.Rule(thresholdUs=1 * S, retainUs=3)
    shortened = pauses.shorten((0, 2 * S), rule)
    assert shortened is not None
    start, end = shortened
    assert (start - 0) + (2 * S - end) == 3 and (end - start) == 2 * S - 3


@pytest.mark.parametrize("threshold, retain", [(1.0, 1.0), (1.0, 1.5), (1.0, -0.1), (0, 0)])
def test_retention_must_be_below_the_threshold(threshold, retain):
    with pytest.raises(ValueError):
        pauses.custom_rule(threshold, retain)


# ---- detection over real audio -----------------------------------------------

def test_balanced_removes_the_middle_of_a_3_second_pause_without_clipping_speech(client, tmp_path):
    url = project_url(client, tones(tmp_path / "p.mp4", (2, 0.8), (3, 0), (2, 0.8)))

    body = detect(client, url).json()

    assert body["pacing"] == "balanced" and body["thresholdSec"] == 1.5 and body["retainSec"] == 0.5
    [pause] = body["candidates"]
    assert pause["kind"] == "pause" and pause["selected"] and not pause["uncertain"]
    start, end = pause["startUs"], pause["endUs"]
    assert 1.9 * S < start < 2.2 * S and 4.8 * S < end < 5.2 * S
    removed = pause["removeEndUs"] - pause["removeStartUs"]
    assert removed == end - start - 500_000  # keeps 0.5 s in total, half on each side
    assert pause["removeStartUs"] - start == 250_000 and end - pause["removeEndUs"] == 250_000
    assert body["afterDurationUs"] == body["beforeDurationUs"] - removed


def test_a_pause_at_the_threshold_is_left_alone_and_a_faster_pacing_takes_it(client, tmp_path):
    url = project_url(client, tones(tmp_path / "p.mp4", (2, 0.8), (1.2, 0), (2, 0.8)))

    assert detect(client, url).json()["candidates"] == []
    fast = detect(client, url, pacing="fast").json()
    assert fast["thresholdSec"] == 1.0 and fast["retainSec"] == 0.25 and len(fast["candidates"]) == 1
    custom = detect(client, url, pacing="custom", thresholdSec=0.5, retainSec=0.1).json()
    assert custom["thresholdSec"] == 0.5 and len(custom["candidates"]) == 1


def test_music_or_speech_between_cues_is_not_a_pause(client, settings, tmp_path):
    # Cues end at 4 s and resume at 10 s; the gap holds quiet music, then a loud voice.
    path = tones(tmp_path / "gap.mp4", (4, 0.8), (3, 0.2), (3, 0.8), (2, 0.8))
    url = project_url(client, path)
    projectdb.write_fields(
        settings.data_dir / "projects" / url.rsplit("/", 1)[1] / "project.db",
        {"cues": [cue("a", 0, 4, "first"), cue("b", 10, 12, "second")]},
    )

    assert detect(client, url).json()["candidates"] == []


def test_a_gap_between_cues_with_real_silence_is_found_by_the_audio_not_the_cues(client, tmp_path):
    url = project_url(client, tones(tmp_path / "p.mp4", (2, 0.8), (3, 0), (2, 0.8)))
    assert len(detect(client, url).json()["candidates"]) == 1  # the project has no cues at all


def test_noise_near_the_floor_needs_review_and_is_not_selected(client, tmp_path):
    url = project_url(client, tones(tmp_path / "p.mp4", (2, 0.8), (3, 0.012), (2, 0.8)))

    [pause] = detect(client, url).json()["candidates"]

    assert pause["uncertain"] and not pause["selected"] and "NOISY" in pause["reasons"]


def test_opening_and_closing_silence_wait_for_confirmation(client, tmp_path):
    url = project_url(client, tones(tmp_path / "p.mp4", (3, 0), (2, 0.8), (3, 0)))

    body = detect(client, url).json()
    edges = {item["kind"]: item for item in body["candidates"]}

    assert set(edges) == {"opening", "closing"}
    assert all(item["needsConfirmation"] and not item["selected"] for item in edges.values())
    assert edges["opening"]["removeStartUs"] == edges["opening"]["startUs"] == 0
    assert edges["opening"]["endUs"] - edges["opening"]["removeEndUs"] == 500_000  # retains 0.5 s before speech
    assert edges["closing"]["removeEndUs"] == edges["closing"]["endUs"]
    assert body["afterDurationUs"] == body["beforeDurationUs"]  # nothing selected, nothing removed

    confirmed = detect(client, url, opening={"confirmed": True}).json()
    chosen = {item["kind"]: item["selected"] for item in confirmed["candidates"]}
    assert chosen == {"opening": True, "closing": False}
    assert confirmed["afterDurationUs"] < confirmed["beforeDurationUs"]


def test_edges_take_their_own_threshold_and_retention(client, tmp_path):
    url = project_url(client, tones(tmp_path / "p.mp4", (1.2, 0), (2, 0.8), (3, 0)))

    body = detect(client, url, opening={"thresholdSec": 1.0, "retainSec": 0.2}, closing={"thresholdSec": 5}).json()

    [opening] = body["candidates"]  # 1.2 s opening qualifies at 1.0 s; the 3 s ending does not at 5 s
    assert opening["kind"] == "opening" and opening["endUs"] - opening["removeEndUs"] == 200_000


def test_a_restricted_range_only_shortens_pauses_inside_it(client, tmp_path):
    url = project_url(client, tones(tmp_path / "p.mp4", (2, 0.8), (3, 0), (2, 0.8), (3, 0), (2, 0.8)))
    assert len(detect(client, url).json()["candidates"]) == 2

    [only] = detect(client, url, ranges=[{"startUs": 8 * S, "endUs": 20 * S}]).json()["candidates"]

    assert only["removeStartUs"] == 8 * S and only["startUs"] < 8 * S  # the part of the pause before 8 s stays


def test_a_range_cuts_a_pause_down_to_the_part_inside_it(client, tmp_path):
    url = project_url(client, tones(tmp_path / "p.mp4", (2, 0.8), (3, 0), (2, 0.8)))

    [pause] = detect(client, url, ranges=[{"startUs": 3 * S, "endUs": 20 * S}]).json()["candidates"]

    assert pause["removeStartUs"] == 3 * S and pause["removeEndUs"] > 4 * S


def test_invalid_pacing_is_rejected(client, tmp_path):
    url = project_url(client, tones(tmp_path / "p.mp4", (2, 0.8), (3, 0), (2, 0.8)))
    for options in (
        {"pacing": "slow"}, {"pacing": "custom"}, {"pacing": "custom", "thresholdSec": 1, "retainSec": 1},
        {"pacing": "custom", "thresholdSec": 1, "retainSec": -1}, {"thresholdSec": 1},
        {"opening": {"thresholdSec": 1, "retainSec": 2}}, {"ranges": []},
        {"ranges": [{"startUs": 5, "endUs": 5}]},
    ):
        assert detect(client, url, **options).status_code == 422, options


def test_selected_pauses_stage_as_a_remove_edit_and_shorten_the_preview(client, tmp_path):
    url = project_url(client, tones(tmp_path / "p.mp4", (2, 0.8), (3, 0), (2, 0.8)))
    body = detect(client, url).json()
    [pause] = body["candidates"]

    assert body["selectedRangesUs"] == [[pause["removeStartUs"], pause["removeEndUs"]]]
    applied = apply(
        client, url, "remove",
        [{"startUs": a, "endUs": b} for a, b in body["selectedRangesUs"]], timeBase="source",
    )

    assert applied["previewDurationSec"] * S == body["afterDurationUs"]
    assert detect(client, url).json()["candidates"] == []  # the retained 0.5 s is below the threshold


def test_already_cut_audio_is_not_proposed_again(client, tmp_path):
    url = project_url(client, tones(tmp_path / "p.mp4", (2, 0.8), (3, 0), (2, 0.8)))
    apply(client, url, "remove", [micros(2.5, 4.5)], timeBase="source")

    assert detect(client, url).json()["candidates"] == []
