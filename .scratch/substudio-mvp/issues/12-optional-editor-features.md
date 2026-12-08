# 12: Optional editor features

**What to build:** Faster editing: split a Cue at the playhead, merge with the next Cue, undo/redo, and a read-only timeline that shows Cue positions and seeks on click. Spec stories 81–84.

**Blocked by:** #05

**Status:** ready-for-agent

- [ ] Split at playhead produces two Cues with new IDs, text split at cursor/nearest boundary
- [ ] Merge with next joins text and spans both times
- [ ] Undo/redo for Cue edits within the session
- [ ] Read-only bottom timeline: Cue blocks, playhead, click to seek
- [ ] Tests: split/merge via save endpoint keep IDs unique and times valid
