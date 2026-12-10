# 12: Optional editor features

**What to build:** Faster editing: split a Cue at the playhead, merge with the next Cue, undo/redo, and a read-only timeline that shows Cue positions and seeks on click. Spec stories 81–84.

**Blocked by:** #05

**Status:** resolved

- [x] Split at playhead produces two Cues with new IDs, text split at cursor/nearest boundary
- [x] Merge with next joins text and spans both times
- [x] Undo/redo for Cue edits within the session
- [x] Read-only bottom timeline: Cue blocks, playhead, click to seek
- [x] Tests: split/merge via save endpoint keep IDs unique and times valid
