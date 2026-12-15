# 31: Shorten pauses with adjustable pacing

**What to build:** Review detected pauses and shorten selected ones while preserving speech edges.

**Blocked by:** 30 Edit cuts on an interactive waveform

**Status:** done

**Spec and tests:** Q51–53 Q55 T10

- [x] Use FFmpeg audio evidence and optional VAD. Flag uncertainty and confirm edge silence separately.
- [x] Natural, Balanced and Fast detect strictly over 2/1.5/1 s and retain 0.8/0.5/0.25 s. Default Balanced. Support custom ranges and thresholds.
- [x] Test removing the middle 2.5 s of a 3 s pause, exact thresholds, music and speech in a Cue gap.


## Comments

`POST /pauses` returns Cut Candidates without writing; stage `selectedRangesUs` as a source `remove` timeline edit and commit it through the normal draft flow. A pause is silence that FFmpeg finds in the source audio (-35 dB), so music or an unsubtitled voice in a Cue gap is never proposed. Natural, Balanced (default) and Fast detect strictly over 2/1.5/1 s and keep 0.8/0.5/0.25 s, half on each side of the removed middle; custom pacing needs 0 ≤ retain < threshold. `ranges` restricts removal to Source Time ranges. Opening and closing silence use their own threshold and retention, are listed with `needsConfirmation` and stay unselected until `confirmed`. A pause whose RMS level is above -45 dB is flagged `uncertain` (`NOISY`) and unselected for review. Optional VAD verification is not wired: the `verify` flag only controls this energy check.
