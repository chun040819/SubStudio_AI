# 26: Lock individual highlight properties

**What to build:** Add or remove spans, change importance and retain manual choices.

**Blocked by:** 25 Combine Presets with semantic emphasis

**Status:** done

**Spec and tests:** Q40 T7

- [x] Resolve each property by manual range, manual Cue, semantic style then base style. Allow supported fields only.
- [x] Offer unlock, reset and plain-caption restoration with review of manual choices.
- [x] Test locking one occurrence, reanalyzing unlocked attributes and Undo.

## Comments

- Manual highlights live on the Cue (`highlights`, `highlightStyle`, `plainCaption`), so reanalysis, text edits and Undo keep them. Each property resolves manual range, manual Cue, semantic style, then base style; `GET semantic-style` reports the `sources`.
- `importance` is stored and shown as the span's `priority`; manual spans always stay outside the intensity limits, so it does not change what is shown.
- Plain-caption restoration also drops the Cue-level lock, and needs `confirmCount` equal to the review's `manualCount`.
