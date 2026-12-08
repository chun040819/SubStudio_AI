# 05: Cue editor

**What to build:** The user fixes recognition errors and timing directly in the Cue list while watching the preview; every change is auto-saved. Spec stories 14–15, 33, 43–44, 46–54.

**Blocked by:** #02

**Status:** ready-for-agent

- [ ] Inline edit of original text; preview updates immediately
- [ ] Numeric start/end inputs and "set to current time" buttons; start ≥ end rejected, overlaps flagged
- [ ] Add Cue at playhead; delete Cue
- [ ] Click Cue seeks video; active Cue highlighted and scrolled into view during playback
- [ ] Space toggles play/pause outside text fields
- [ ] Auto-save debounced 1 s via Project save endpoint; saved/saving indicator
- [ ] Regenerate asks for confirmation before overwriting Cues
- [ ] Project rename
- [ ] Tests: save endpoint persists Cue edits and rejects invalid times; Cue IDs never reused after delete + add
