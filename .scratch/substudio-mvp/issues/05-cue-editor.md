# 05: Cue editor

**What to build:** The user fixes recognition errors and timing directly in the Cue list while watching the preview; every change is auto-saved. Spec stories 14–15, 33, 43–44, 46–54.

**Blocked by:** #02

**Status:** resolved

- [x] Inline edit of original text; preview updates immediately
- [x] Numeric start/end inputs and "set to current time" buttons; start ≥ end rejected, overlaps flagged
- [x] Add Cue at playhead; delete Cue
- [x] Click Cue seeks video; active Cue highlighted and scrolled into view during playback
- [x] Space toggles play/pause outside text fields
- [x] Auto-save debounced 1 s via Project save endpoint; saved/saving indicator
- [x] Regenerate asks for confirmation before overwriting Cues
- [x] Project rename
- [x] Tests: save endpoint persists Cue edits and rejects invalid times; Cue IDs never reused after delete + add

## Comments

- Implemented on integration/mvp-04-06 (commits 5f8cf8c, 39d4825, c5a3a01, review fixes dcdf672)
