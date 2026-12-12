# 05: Manage alternative Draft Edit Plans

**What to build:** Name, duplicate, switch and discard alternatives with one Active Draft per Project.

**Blocked by:** 04 Persist Project Revisions and Undo/Redo

**Status:** done

**Spec and tests:** Q4–5 T1

- [x] Show base revisions and independent settings. Editing a copy leaves the original unchanged.
- [x] Persist selections without advancing committed history.
- [x] Test two alternatives after reopening. Deleting one preserves shared evidence.


## Comments

The Workspace stores alternative cut settings in SQLite and previews their saved source-time intervals. Copies retain their base revision and reference the same Project assets. Enter cut intervals manually at this stage. Automatic pause detection is tracked in #31.
