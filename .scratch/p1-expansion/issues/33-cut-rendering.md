# 33: Preview and render synchronized cuts

**What to build:** Review joins in a proxy and export synchronized media.

**Blocked by:** 16 Project aligned words across cuts; 29 Preview and export precise styled captions; 30 Edit cuts on an interactive waveform

**Status:** ready-for-agent

**Spec and tests:** Q18 Q55 Q57 T8 T11

- [ ] Use mapped playback, on-demand proxies and identical retained intervals in FFmpeg export.
- [ ] Hard-cut video with optional adjustable 10 ms audio fades. Loop up to 2 s either side.
- [ ] Decode multiple cuts and verify duration, word emphasis, Translation timing and unchanged source.
