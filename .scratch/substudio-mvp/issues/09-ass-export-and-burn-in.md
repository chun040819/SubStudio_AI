# 09: ASS export and burn-in MP4

**What to build:** The user downloads an ASS file carrying the Subtitle Style and exports an MP4 with subtitles burned in that looks like the preview, with render progress. Spec stories 70, 73–77.

**Blocked by:** #08

**Status:** resolved

- [x] ASS generator: `PlayResX/Y` = source resolution, sizes/margins from % of height, Outline → `BorderStyle=1`, Box → `BorderStyle=3`, bilingual = one Dialogue with two named styles via `\N{\r…}`, Display Mode respected
- [x] ASS download identical to the ASS used for burn-in
- [x] Render Job: libx264 crf 20 veryfast yuv420p, AAC 192k, source resolution, libass `fontsdir` = bundled fonts; progress from `-progress out_time / duration`
- [x] Rendered MP4 downloadable from the UI
- [x] Clear error when ffmpeg lacks the `subtitles` filter
- [x] Tests (real ffmpeg): ASS contains expected styles/events per mode; rendered MP4 is valid with source width/height and duration within tolerance for portrait and landscape fixtures

## Comments

- From #08 review: read Presets/layout from `app/style.py`. Outline → `Outline = width/100 × H`; Box → `BorderStyle=3`, `Outline = boxPaddingPct/100 × H`, alpha = 1 − opacity; `MarginL/R = sideMarginPct/100 × W`; middle position ignores MarginV. Set `ScaleBorderAndShadow: yes`. The CSS overlay uses `line-height: 1.3` and pads the inline line box, so check vertical placement and bilingual row gap against libass in the visual comparison.
- Implemented in 7ffe877, review fixes on top. ASS lives in `backend/app/ass.py`, the Render Job in `backend/app/render.py`; rendered MP4 at `GET /api/projects/{id}/render` (only the last Render is kept, with its `render.ass`). ASS `Fontsize` = em × `layout.lineHeightEm[font]` (1.448 Sans / 1.437 Serif, the fonts' winAscent + winDescent), because libass sizes by that span; the CSS overlay now uses the same value as `line-height`, which replaces 1.3, so row gaps and bottom placement match. Visual check of 1280×720 frames from the three Presets: font, size, Outline/Box and position match. The host's Homebrew ffmpeg has no libass, so burn-in tests skip there and run in the Docker test image (`docker build --target test`).
- Two test choices kept on purpose: the byte-identical check reads `render.ass` from the Project folder, and the missing-libass test swaps in a fake `ffmpeg` script, since no real build without libass is available. Neither is fully covered by the "public interface only / real ffmpeg" testing rule.
