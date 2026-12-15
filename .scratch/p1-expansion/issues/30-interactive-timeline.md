# 30: Edit cuts on an interactive waveform

**What to build:** Select multiple Cues or intervals and inspect cut impacts.

**Blocked by:** 15 Synchronize Cues and Translations after cuts

**Status:** done

**Spec and tests:** Q43 Q50 Q56 T10

- [x] Show waveform, Cues and cut markers. Support drag, numeric boundaries, zoom, scroll, seeking and looping.
- [x] Switch time bases without losing selection.
- [x] Test a range across a join, invalid boundaries and Undo.


## Comments

Read waveform peaks (0–1, one per equal slice of the source) with `GET /timeline/waveform?buckets=N` (1–8000). Inspect an edit without staging it with `POST /timeline/impact`, which takes the same `action`, `ranges` and `timeBase` as a draft `timelineEdit` and returns the Source Time ranges, before and after Preview durations, resulting cuts, changed Cue entries and boundary warnings. It never writes. The workspace timeline keeps its selection in Source Time, so switching time base only changes labels and numeric fields. `Stage in draft` sends the edit to the active draft (creating one if none), then the existing draft preview and commit apply it.
