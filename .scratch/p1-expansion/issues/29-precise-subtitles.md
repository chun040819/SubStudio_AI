# 29: Preview and export precise styled captions

**What to build:** Compare responsive CSS playback with precise libass preview before export.

**Blocked by:** 26 Lock individual highlight properties; 27 Link highlights across bilingual rows; 28 Preview controlled word-level effects

**Status:** ready-for-agent

**Spec and tests:** Q41 T8 T11

- [ ] Share fonts, layout and ASS events with burned-in MP4. Preserve bilingual styling.
- [ ] Warn about SRT, player-dependent VTT and ASS limitations before export.
- [ ] Compare decoded frames near animation peaks within one frame. Check clipping and subtitle timing.
