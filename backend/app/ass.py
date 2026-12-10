"""ASS subtitles carrying the Subtitle Style, for download and for burn-in (ADR-0001).

`PlayResX/Y` is the source resolution, so every % of video height in the style maps
to pixels of the video itself, exactly as the CSS overlay maps it to the player.
"""

from app import style as styles
from app.subtitles import DisplayMode, RowKind, in_time_order

MEDIA_TYPE = "text/x-ssa"

# libass scales a font so ascent + descent (OS/2 winAscent + winDescent) equals
# Fontsize, while CSS font-size is the em. These are the bundled Noto fonts' ratios.
_LINE_HEIGHT_EM = {"Noto Sans TC": 1.448, "Noto Serif TC": 1.437}
_STYLE_NAMES: dict[RowKind, str] = {"original": "Original", "translation": "Translation"}
# Numpad alignment: bottom row 1-3, middle 4-6, top 7-9; left, center, right.
_ROW = {"bottom": 0, "middle": 3, "top": 6}
_COLUMN = {"left": 1, "center": 2, "right": 3}
_FIELDS = (
    "Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
    "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
    "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding"
)


def _number(value: float) -> str:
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
    text = text.replace("\\", "＼").replace("{", "｛").replace("}", "｝")
    return "\\N".join(line.strip() for line in text.strip().splitlines())


def _style_line(kind: RowKind, style: dict, width: int, height: int) -> str:
    pct = lambda value: value / 100 * height  # noqa: E731
    decoration = style["decoration"]
    if decoration["type"] == "outline":
        border, outline = 1, pct(decoration["width"])
        outline_colour = back_colour = _colour(decoration["color"])
    else:
        # BorderStyle=3 draws an opaque box in OutlineColour, Outline px around the text.
        border, outline = 3, pct(styles.LAYOUT["boxPaddingPct"])
        outline_colour = back_colour = _colour(decoration["color"], decoration["opacity"])
    side = round(styles.LAYOUT["sideMarginPct"] / 100 * width)
    vertical = 0 if style["position"] == "middle" else round(pct(style["marginPct"]))
    row = style[kind]
    values = [
        _STYLE_NAMES[kind],
        style["font"],
        _number(pct(row["sizePct"]) * _LINE_HEIGHT_EM[style["font"]]),
        _colour(row["color"]),
        _colour(row["color"]),
        outline_colour,
        back_colour,
        "-1" if style["bold"] else "0",
        "0", "0", "0", "100", "100", "0", "0",
        str(border),
        _number(outline),
        "0",
        str(_ROW[style["position"]] + _COLUMN[style["align"]]),
        str(side), str(side), str(vertical),
        "1",
    ]
    return "Style: " + ",".join(values)


def render(project: dict, mode: DisplayMode) -> str:
    """The ASS file for a Project in a Display Mode. One Dialogue per Cue; in
    Bilingual the second row switches style with `\\N{\\r<style>}`."""
    style, video = project["style"], project["video"]
    width, height = video["width"], video["height"]
    dialogues = []
    for cue, shown in in_time_order(project.get("cues") or [], mode, style["order"]):
        (first_kind, first_text), *rest = shown
        body = _text(first_text) + "".join(f"\\N{{\\r{_STYLE_NAMES[k]}}}{_text(t)}" for k, t in rest)
        timing = f"{_time(cue['start'])},{_time(cue['end'])}"
        dialogues.append(f"Dialogue: 0,{timing},{_STYLE_NAMES[first_kind]},,0,0,0,,{body}")
    lines = [
        "[Script Info]",
        "; Written by SubStudio AI",
        "ScriptType: v4.00+",
        f"PlayResX: {width}",
        f"PlayResY: {height}",
        "WrapStyle: 0",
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
