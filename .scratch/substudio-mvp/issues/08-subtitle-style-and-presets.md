# 08: Subtitle Style and Presets

**What to build:** The user styles subtitles from the right panel and sees every change instantly in the preview, starting from Short-form, Lecture or Cinema Presets. Spec stories 57–67.

**Blocked by:** #07

**Status:** ready-for-agent

- [ ] Subtitle Style persisted with the Project per the spec type shape
- [ ] Controls: font (bundled Noto Sans TC / Serif TC), bold, position top/middle/bottom + margin %, alignment, bilingual order, Outline (width, color) xor Box (color, opacity), per-row size % and color for original and Translation
- [ ] Three Presets; editing any control switches preset to `custom`
- [ ] CSS overlay sizes and margins computed as % of rendered video height; correct in portrait and landscape at any window size
- [ ] Fonts loaded via `@font-face` from the same bundled files libass will use
- [ ] Tests: save endpoint validates style (Outline/Box exclusivity, ranges)
