# 29: Preview and export precise styled captions

**What to build:** Compare responsive CSS playback with precise libass preview before export.

**Blocked by:** 26 Lock individual highlight properties; 27 Link highlights across bilingual rows; 28 Preview controlled word-level effects

**Status:** done

**Spec and tests:** Q41 T8 T11

- [x] Share fonts, layout and ASS events with burned-in MP4. Preserve bilingual styling.
- [x] Warn about SRT, player-dependent VTT and ASS limitations before export.
- [x] Compare decoded frames near animation peaks within one frame. Check clipping and subtitle timing.
