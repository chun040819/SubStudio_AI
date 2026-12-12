# 31: Shorten pauses with adjustable pacing

**What to build:** Review detected pauses and shorten selected ones while preserving speech edges.

**Blocked by:** 30 Edit cuts on an interactive waveform

**Status:** ready-for-agent

**Spec and tests:** Q51–53 Q55 T10

- [ ] Use FFmpeg audio evidence and optional VAD. Flag uncertainty and confirm edge silence separately.
- [ ] Natural, Balanced and Fast detect strictly over 2/1.5/1 s and retain 0.8/0.5/0.25 s. Default Balanced. Support custom ranges and thresholds.
- [ ] Test removing the middle 2.5 s of a 3 s pause, exact thresholds, music and speech in a Cue gap.
