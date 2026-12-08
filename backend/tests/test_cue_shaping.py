"""Table-driven tests for the Cue shaping public function."""

import pytest

from app.cues import shape


def seg(start: float, end: float, text: str) -> dict:
    return {"start": start, "end": end, "text": text}


def run(segments, language="en", silences=()):
    return [(c["start"], c["end"], c["text"]) for c in shape(segments, language, 1, list(silences))]


@pytest.mark.parametrize(
    "segments, language, expected",
    [
        pytest.param([], "en", [], id="no segments"),
        pytest.param([seg(0, 2, "   ")], "en", [], id="empty text"),
        pytest.param([seg(0, 2, "Hello there.")], "en", [(0, 2, "Hello there.")], id="short cue kept"),
        pytest.param(
            [seg(0, 4, "今天天氣很好，我們去公園散步吧。")],
            "zh",
            [(0, 4, "今天天氣很好，我們去公園散步吧。")],
            id="zh exactly 16 chars kept",
        ),
        pytest.param(
            [seg(0, 6, "今天天氣很好，我們一起去公園散步，然後吃午餐。")],
            "zh",
            [(0, 1.826, "今天天氣很好，"), (1.826, 6, "我們一起去公園散步，然後吃午餐。")],
            id="zh split at punctuation, char-proportional",
        ),
        pytest.param(
            [seg(0, 6, "我们今天介绍软件和网络还有很多其他的东西真的")],
            "zh",
            [(0, 4.364, "我們今天介紹軟體和網路還有很多其"), (4.364, 6, "他的東西真的")],
            id="zh no punctuation hard split, OpenCC applied",
        ),
        pytest.param(
            [seg(0, 5, "This is the first part of a sentence, and this is the second part of it.")],
            "en",
            [(0, 2.606, "This is the first part of a sentence,"), (2.606, 5, "and this is the second part of it.")],
            id="en split at comma",
        ),
        pytest.param(
            [seg(0, 4, "one two three four five six seven eight nine ten eleven twelve")],
            "en",
            [(0, 2.557, "one two three four five six seven eight"), (2.557, 4, "nine ten eleven twelve")],
            id="en no punctuation split at word",
        ),
        pytest.param(
            [seg(0, 4, "Supercalifragilisticexpialidocious-and-even-longer-word")],
            "en",
            [(0, 3.055, "Supercalifragilisticexpialidocious-and-eve"), (3.055, 4.055, "n-longer-word")],
            id="single long word hard cut, short tail stretched to 1 s",
        ),
        pytest.param(
            [seg(0, 4, "Wait! Really? Yes; okay: fine, then. Let's go now, everyone, right away!")],
            "en",
            [
                (0, 2.028, "Wait! Really? Yes; okay: fine, then."),
                (2.028, 4, "Let's go now, everyone, right away!"),
            ],
            id="mixed punctuation",
        ),
    ],
)
def test_lines_are_short_and_split_at_punctuation(segments, language, expected):
    assert run(segments, language) == expected


@pytest.mark.parametrize(
    "segments, expected",
    [
        pytest.param(
            [seg(0, 10, "Short words.")],
            [(0, 4.545, "Short"), (4.545, 10, "words.")],
            id="too long split between words, not clipped",
        ),
        pytest.param(
            # No punctuation; 27 chars over 20 s would outlast 7 s, so split into words:
            # 22 chars -> 20/22 s per char. Join while chars (minus space) * 20/22 <= 7:
            # "one two" (6 -> 5.45 s), "three" ("three four" 9 -> 8.2 s, too long),
            # "four" ("four five" 8 -> 7.3 s, too long), "five six" (7 -> 6.4 s).
            # Re-time by line length incl. spaces: 7+5+4+8 = 24 chars -> 20/24 s per char,
            # so edges after 7, 12, 16 chars = 5.833, 10, 13.333, then 20.
            [seg(0, 20, "one two three four five six")],
            [(0, 5.833, "one two"), (5.833, 10, "three"), (10, 13.333, "four"), (13.333, 20, "five six")],
            id="far too long split into pieces of at most 7 s",
        ),
        pytest.param([seg(0, 10, "Word.")], [(0, 7, "Word.")], id="single word too long clipped to 7 s"),
        pytest.param(
            [seg(0, 12, "First part here, second part here.")],
            [(0, 5.818, "First part here,"), (5.818, 12, "second part here.")],
            id="too long split at punctuation",
        ),
        pytest.param(
            [seg(0, 2, "Hello."), seg(2, 2.4, "Hi."), seg(5, 7, "Later.")],
            [(0, 2.4, "Hello. Hi."), (5, 7, "Later.")],
            id="too short merged into previous",
        ),
        pytest.param(
            [seg(0, 0.3, "So"), seg(0.3, 2, "we begin.")],
            [(0, 2, "So we begin.")],
            id="too short merged into next",
        ),
        pytest.param(
            [seg(0, 0.3, "Alone."), seg(5, 7, "Later.")],
            [(0, 1, "Alone."), (5, 7, "Later.")],
            id="lone short cue stretched to 1 s",
        ),
        pytest.param(
            [seg(0, 0.3, "Alone."), seg(0.6, 3, "This one is quite a long sentence here.")],
            [(0, 1, "Alone."), (1, 3, "This one is quite a long sentence here.")],
            id="short cue that cannot merge borrows time from its neighbour",
        ),
        pytest.param(
            [
                seg(0, 1.5, "A sentence that is almost forty chars."),
                seg(1.5, 1.8, "Tiny."),
                seg(1.8, 3, "Another sentence of almost forty chars."),
            ],
            [
                (0, 1.8, "A sentence that is almost forty chars.\nTiny."),
                (1.8, 3, "Another sentence of almost forty chars."),
            ],
            id="short cue that can neither merge nor borrow joins nearer neighbour on a new line",
        ),
    ],
)
def test_cues_last_one_to_seven_seconds(segments, expected):
    assert run(segments) == expected


@pytest.mark.parametrize(
    "segments, language, silences, expected",
    [
        pytest.param(
            [seg(0, 2, "Real speech."), seg(4, 6, "Phantom words.")],
            "en",
            [(3.5, 7)],
            [(0, 2, "Real speech.")],
            id="cue inside silence dropped",
        ),
        pytest.param(
            [seg(0, 2, "Real speech."), seg(3, 5, "Thanks for watching!")],
            "en",
            [],
            [(0, 2, "Real speech.")],
            id="hallucination phrase dropped",
        ),
        pytest.param(
            [seg(0, 2, "请不吝点赞 订阅 转发 打赏支持明镜与点点栏目")], "zh", [], [], id="zh hallucination phrase dropped"
        ),
        pytest.param(
            [seg(0, 2, "Thanks for watching the demo.")],
            "en",
            [],
            [(0, 2, "Thanks for watching the demo.")],
            id="phrase inside real speech kept",
        ),
    ],
)
def test_phantom_cues_are_dropped(segments, language, silences, expected):
    assert run(segments, language, silences) == expected
