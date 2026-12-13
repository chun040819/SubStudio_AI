# 14: Align verified speech to words

**What to build:** Request optional alignment and inspect word times or fallback state.

**Blocked by:** 09 Control AI disclosures and inspect usage; 10 Compare and apply independent ASR Runs; 12 Protect exact text occurrences in a Cue

**Status:** done

**Spec and tests:** Q15 Q20 T4

- [x] Use a replaceable adapter with mixed-language support. Require grants for external audio and text.
- [x] Bind alignment to exact text. Reject invalid intervals, changed words and unreliable timings.
- [x] Test valid alignment, provider failure and mismatched text. Expose static-only fallback and block automatic fine cuts.
