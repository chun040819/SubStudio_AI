# 32: Review context-sensitive filler cuts

**What to build:** Identify fillers and preview safe removal candidates.

**Blocked by:** 16 Project aligned words across cuts; 30 Edit cuts on an interactive waveform

**Status:** done

**Spec and tests:** Q54–55 T10

- [x] Use Chinese, English and custom dictionaries, contextual intent and verified word timing.
- [x] Protect meaningful 那個 and 就是. Merge overlaps and display affected Cues and duration.
- [x] Test repeated fillers, missing alignment and partial words. Block unreliable automatic cuts.

## Comments

The workspace review finds Chinese, English and custom filler candidates locally. Words whose meaning depends on context are displayed for inspection when isolated or repeated. Verified word alignment is required for staging. The preview shows merged source cuts, resulting duration, affected Cues and join warnings. Staging creates a separate revision-bound draft for normal preview and approval.
