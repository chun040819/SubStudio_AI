# 28: Preview controlled word-level effects

**What to build:** Watch highlighted terms follow speech.

**Blocked by:** 14 Align verified speech to words; 25 Combine Presets with semantic emphasis

**Status:** done

**Spec and tests:** Q15 Q39 T7 T8

- [x] Offer None, Fade, Pop, Color Reveal and Karaoke. Reject generated CSS and ASS.
- [x] Fall back to static emphasis for the two speech-driven effects without reliable alignment.
- [x] Test seeking across words, invalid timing and disabling animation without changing text.
