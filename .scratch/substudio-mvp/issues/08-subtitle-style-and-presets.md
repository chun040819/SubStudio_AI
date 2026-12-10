# 08: Subtitle Style and Presets

**What to build:** The user styles subtitles from the right panel and sees every change instantly in the preview, starting from Short-form, Lecture or Cinema Presets. Spec stories 57–67.

**Blocked by:** #07

**Status:** resolved

- [x] Subtitle Style persisted with the Project per the spec type shape
- [x] Controls: font (bundled Noto Sans TC / Serif TC), bold, position top/middle/bottom + margin %, alignment, bilingual order, Outline (width, color) xor Box (color, opacity), per-row size % and color for original and Translation
- [x] Three Presets; editing any control switches preset to `custom`
- [x] CSS overlay sizes and margins computed as % of rendered video height; correct in portrait and landscape at any window size
- [x] Fonts loaded via `@font-face` from the same bundled files libass will use
- [x] Tests: save endpoint validates style (Outline/Box exclusivity, ranges)
- [x] Default Subtitle Style defined in one place and read by both the preview and (in #09) ASS; remove the stand-in `SIZE_PCT` / `COLOR` / `MARGIN_PCT` constants in `frontend/src/components/Preview.tsx` (left by #07)
- [x] Bilingual order test goes through the API: save `style.order`, then `GET /export/vtt?mode=bilingual`; replace the direct `render()` calls in `backend/tests/test_export.py` (`test_bilingual_vtt_follows_the_style_order`, `test_export_orders_cues_by_start_even_when_given_unsorted`)

## Comments

- Implemented in b3a97bc, review fixes on top. Presets, default (Lecture) and fixed layout (side margin 4 % of width, Box padding 0.4 % of height) live in `backend/app/style.py`, served at `GET /api/styles`. Outline `width` is now % of video height (ARCHITECTURE §4). Saved styles that name a Preset they no longer match are stored as `custom`. Slider ranges in the panel repeat the backend limits by hand.
