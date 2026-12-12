# 15: Synchronize Cues and Translations after cuts

**What to build:** Preview affected bilingual subtitles before applying a cut.

**Blocked by:** 11 Edit video through a source-time EDL; 12 Protect exact text occurrences in a Cue

**Status:** ready-for-agent

**Spec and tests:** Q16–17 T4

- [ ] Hide fully removed Cues and map surviving Cues through the EDL. Require review for ambiguous text.
- [ ] Keep Translation timing attached and mark changed segmentation stale. Preserve protected text.
- [ ] Test cuts before, inside and across Cues. Undo restores text, times and flags.
