"""Subtitle Style: its validated shape, the Presets, and the default every Project starts from.

The one definition read by the browser preview (via `/api/styles` and each Project
document) and by the ASS export. Sizes, margins and Outline width are % of video
height, so the look is the same at any resolution and preview size (ADR-0001).
"""

import copy
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

PresetName = Literal["shortform", "lecture", "cinema"]
Color = Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]


class _Strict(BaseModel):
    # An Outline carrying a Box field (or the reverse) is an error, not silently dropped.
    model_config = ConfigDict(extra="forbid")


class Outline(_Strict):
    type: Literal["outline"]
    width: float = Field(ge=0, le=2)
    color: Color


class Box(_Strict):
    type: Literal["box"]
    color: Color
    opacity: float = Field(ge=0, le=1)


class RowStyle(_Strict):
    sizePct: float = Field(ge=1, le=20)
    color: Color


class SubtitleStyle(_Strict):
    preset: PresetName | Literal["custom"]
    font: Literal["Noto Sans TC", "Noto Serif TC"]
    bold: bool
    position: Literal["top", "middle", "bottom"]
    # Ignored in the middle position, as ASS ignores MarginV there.
    marginPct: float = Field(ge=0, le=40)
    align: Literal["left", "center", "right"]
    order: Literal["originalFirst", "translationFirst"]
    # Mutually exclusive: ASS BorderStyle=3 reuses OutlineColour as the box color.
    decoration: Annotated[Outline | Box, Field(discriminator="type")]
    original: RowStyle
    translation: RowStyle


PRESETS: dict[str, dict] = {
    "shortform": {
        "preset": "shortform",
        "font": "Noto Sans TC",
        "bold": True,
        "position": "bottom",
        "marginPct": 18,
        "align": "center",
        "order": "originalFirst",
        "decoration": {"type": "outline", "width": 0.5, "color": "#000000"},
        "original": {"sizePct": 6.5, "color": "#FFFFFF"},
        "translation": {"sizePct": 4.5, "color": "#FFE066"},
    },
    "lecture": {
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
    },
    "cinema": {
        "preset": "cinema",
        "font": "Noto Serif TC",
        "bold": False,
        "position": "bottom",
        "marginPct": 5,
        "align": "center",
        "order": "originalFirst",
        "decoration": {"type": "box", "color": "#000000", "opacity": 0.55},
        "original": {"sizePct": 4.4, "color": "#FFFFFF"},
        "translation": {"sizePct": 3.6, "color": "#D9D9D9"},
    },
}
DEFAULT_PRESET: PresetName = "lecture"

# Layout the style model leaves fixed; the preview and ASS must both apply them.
LAYOUT = {
    # Left/right margin as % of video width (ASS MarginL/MarginR).
    "sideMarginPct": 4,
    # Box padding around the text as % of video height (ASS Outline under BorderStyle=3).
    "boxPaddingPct": 0.4,
    # Line pitch in em per font: libass sizes a font so winAscent + winDescent equals
    # its Fontsize and stacks lines at that span, so the CSS overlay uses it as
    # line-height and ASS Fontsize = em x this.
    "lineHeightEm": {"Noto Sans TC": 1.448, "Noto Serif TC": 1.437},
}


def default() -> dict:
    return copy.deepcopy(PRESETS[DEFAULT_PRESET])


def normalized(style: SubtitleStyle) -> dict:
    """The style as saved: named after a Preset only while it still matches that Preset."""
    data = style.model_dump()
    if data["preset"] != "custom" and data != PRESETS[data["preset"]]:
        data["preset"] = "custom"
    return data
