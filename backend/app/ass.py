"""ASS subtitles carrying the Subtitle Style, for download and for burn-in (ADR-0001).

`PlayResX/Y` is the source resolution, so every % of video height in the style maps
to pixels of the video itself, exactly as the CSS overlay maps it to the player.
"""

from app.style import LAYOUT
from app.subtitles import DisplayMode, RowKind, in_time_order

MEDIA_TYPE = "text/x-ssa"
_TEXT_ESCAPES = str.maketrans({"\\": "＼", "{": "｛", "}": "｝"})

_STYLE_NAMES: dict[RowKind, str] = {"original": "Original", "translation": "Translation"}
# Numpad alignment: bottom row 1-3, middle 4-6, top 7-9; left, center, right.
_ROW = {"bottom": 0, "middle": 3, "top": 6}
_COLUMN = {"left": 1, "center": 2, "right": 3}
_FIELDS = (
    "Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
    "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
    "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding"
)


def _ass_number(value: float) -> str:
    return f"{round(value, 2):g}"


def _colour(hex_color: str, opacity: float = 1.0) -> str:
    """`&HAABBGGRR`, where alpha 00 is opaque."""
    red, green, blue = hex_color[1:3], hex_color[3:5], hex_color[5:7]
    alpha = round((1 - opacity) * 255)
    return f"&H{alpha:02X}{blue}{green}{red}".upper()


def _time(seconds: float) -> str:
    centis = round(seconds * 100)
    hours, centis = divmod(centis, 360_000)
    minutes, centis = divmod(centis, 6000)
    secs, centis = divmod(centis, 100)
    return f"{hours}:{minutes:02d}:{secs:02d}.{centis:02d}"


def _text(text: str) -> str:
    """Cue text as ASS event text: line breaks become `\\N`; override braces and
    backslashes, which ASS cannot escape, become their full-width look-alikes."""
    text = text.translate(_TEXT_ESCAPES)
    return "\\N".join(line.strip() for line in text.strip().splitlines())


def _style_line(kind: RowKind, style: dict, width: int, height: int) -> str:
    pct = lambda value: value / 100 * height  # noqa: E731
    decoration = style["decoration"]
    if decoration["type"] == "outline":
        border, outline = 1, pct(decoration["width"])
        outline_colour = back_colour = _colour(decoration["color"])
    else:
        # BorderStyle=3 draws an opaque box in OutlineColour, Outline px around the text.
        border, outline = 3, pct(LAYOUT["boxPaddingPct"])
        outline_colour = back_colour = _colour(decoration["color"], decoration["opacity"])
    side = round(LAYOUT["sideMarginPct"] / 100 * width)
    vertical = 0 if style["position"] == "middle" else round(pct(style["marginPct"]))
    row = style[kind]
    values = [
        _STYLE_NAMES[kind],
        style["font"],
        _ass_number(pct(row["sizePct"]) * LAYOUT["lineHeightEm"][style["font"]]),
        _colour(row["color"]),
        _colour(row["color"]),
        outline_colour,
        back_colour,
        "-1" if style["bold"] else "0",
        "0", "0", "0", "100", "100", "0", "0",
        str(border),
        _ass_number(outline),
        "0",
        str(_ROW[style["position"]] + _COLUMN[style["align"]]),
        str(side), str(side), str(vertical),
        "1",
    ]
    return "Style: " + ",".join(values)


def _text_fragments(text: str) -> list[str]:
    """Escape text and trim lines while keeping each fragment at its original span offset."""
    fragments = [""] * len(text)
    offset = len(text) - len(text.lstrip())
    for line in text.strip().splitlines(keepends=True):
        content = line.splitlines()[0]
        start = offset + len(content) - len(content.lstrip())
        end = offset + len(content.rstrip())
        fragments[start:end] = list(content.strip().translate(_TEXT_ESCAPES))
        if len(content) < len(line):
            fragments[offset + len(content)] = r"\N"
        offset += len(line)
    return fragments


def _tags(properties: dict, effect: str) -> str:
    scale = properties["scale"] * 100
    size = rf"\fscx{_ass_number(scale)}\fscy{_ass_number(scale)}"
    color = _colour(properties["color"])[4:]
    tags = rf"\1c&H{color}&\b{int(properties['bold'])}"
    if effect == "pop":
        peak = _ass_number(scale * 1.15)
        return tags + size + rf"\t(0,120,\fscx{peak}\fscy{peak})\t(120,260,{size})"
    if effect == "fade":
        tags += r"\1a&HFF&\t(0,220,\1a&H00&)"
    return tags + size


def _span_text(fragments: list[str], span: dict, cue_start: float, base_color: str) -> str:
    bounds, effect = span["range"], span["effect"]
    start, end = bounds["start"], bounds["end"]
    tags = _tags(span["properties"], effect)
    timing = span["timing"]
    if effect == "colorReveal":
        base = _colour(base_color)[4:]
        color = _colour(span["properties"]["color"])[4:]
        offset = round(cue_start * 100) * 10
        onset = max(0, round(timing["start"] * 1000) - offset)
        finish = max(onset + 1, round(timing["end"] * 1000) - offset)
        tags += rf"\1c&H{base}&\t({onset},{finish},\1c&H{color}&)"
    if effect != "karaoke":
        return "{" + tags + "}" + "".join(fragments[start:end])
    secondary = _colour(base_color)[4:]
    parts = ["{" + tags + rf"\2c&H{secondary}&" + "}"]
    offset = round(cue_start * 100)
    for word in timing["words"]:
        word_start, word_end = max(start, word["from"]), min(end, word["to"])
        if start < word_start:
            parts.append(r"{\kt0\k0}" + "".join(fragments[start:word_start]))
        onset = max(0, round(word["start"] * 100) - offset)
        finish = max(onset + 1, round(word["end"] * 100) - offset)
        parts.append(rf"{{\kt{onset}\kf{finish - onset}}}" + "".join(fragments[word_start:word_end]))
        start = word_end
    return "".join(parts) + r"{\kt0\k0}" + "".join(fragments[start:end])


def _row_text(text: str, spans: list[dict], kind: RowKind, cue_start: float, base_color: str) -> str:
    if not spans:
        return _text(text)
    fragments = _text_fragments(text)
    parts = []
    at = 0
    for span in spans:
        start, end = span["range"]["start"], span["range"]["end"]
        parts.extend(("".join(fragments[at:start]), _span_text(fragments, span, cue_start, base_color), rf"{{\r{_STYLE_NAMES[kind]}}}"))
        at = end
    return "".join(parts) + "".join(fragments[at:])


def render(project: dict, mode: DisplayMode, spans: dict | None = None) -> str:
    """The ASS file for a Project in a Display Mode. One Dialogue per Cue; in
    Bilingual the second row switches style with `\\N{\\r<style>}`."""
    style, video = project["style"], project["video"]
    width, height = video["width"], video["height"]
    dialogues = []
    for cue, shown in in_time_order(project.get("cues") or [], mode, style["order"]):
        marks = (spans or {}).get(cue.get("id"), {})
        styled: list[tuple[RowKind, str]] = [
            (kind, _row_text(text, marks.get(kind, []), kind, cue["start"], style[kind]["color"]))
            for kind, text in shown
        ]
        (first_kind, first_text), *rest = styled
        body = first_text + "".join(f"\\N{{\\r{_STYLE_NAMES[k]}}}{text}" for k, text in rest)
        timing = f"{_time(cue['start'])},{_time(cue['end'])}"
        dialogues.append(f"Dialogue: 0,{timing},{_STYLE_NAMES[first_kind]},,0,0,0,,{body}")
    lines = [
        "[Script Info]",
        "; Written by SubStudio AI",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        # End-of-line (greedy) wrapping, as the browser wraps the overlay.
        "WrapStyle: 1",
        "ScaledBorderAndShadow: yes",
        "YCbCr Matrix: None",
        "",
        "[V4+ Styles]",
        f"Format: {_FIELDS}",
        _style_line("original", style, width, height),
        _style_line("translation", style, width, height),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        *dialogues,
    ]
    return "\n".join(lines) + "\n"
