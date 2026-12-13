# 17: Browse time-linked key frames

**What to build:** Select a range and inspect frames with source playback links.

**Blocked by:** 07 Pause and recover background Jobs

**Status:** done

**Spec and tests:** Q25–27 T6

- [x] Sample every 5 s by default, at scene changes and within 2 s either side of suspicious Cues.
- [x] Deduplicate slides while preserving occurrence times.
- [x] Test repeated slides, scene changes and interruption without duplicate analysis.

## Comments

`analyzeVisual` Jobs plan and extract frames locally; no provider is called, so observations arrive with #18. Each frame is keyed by its Source Time, so a repeated or resumed request never extracts or fingerprints a frame twice. Frames showing one slide (8x8 colour fingerprint) share a stored JPEG and keep their own times. Suspicious Cues are passed as `cueIds`; deciding which Cues are suspicious belongs to #20. The frame index is created lazily in the Project's `project.db` without bumping the schema version.
