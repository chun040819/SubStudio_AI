# 04: Persist Project Revisions and Undo/Redo

**What to build:** Undo and redo Cue and style edits after restart.

**Blocked by:** 01 Open and migrate SQLite Projects

**Status:** ready-for-agent

**Spec and tests:** Q1 Q8 T1

- [ ] Record actor, time, operation group and distinct before and after revisions. Preserve source and original ASR.
- [ ] Reject stale writes and atomically update history and head. Editing after Undo clears Redo.
- [ ] Test two restarts and a failure between history and revision writes without partial changes.
