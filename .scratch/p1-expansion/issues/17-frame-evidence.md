# 17: Browse time-linked key frames

**What to build:** Select a range and inspect frames with source playback links.

**Blocked by:** 07 Pause and recover background Jobs

**Status:** ready-for-agent

**Spec and tests:** Q25–27 T6

- [ ] Sample every 5 s by default, at scene changes and within 2 s either side of suspicious Cues.
- [ ] Deduplicate slides while preserving occurrence times.
- [ ] Test repeated slides, scene changes and interruption without duplicate analysis.
