# 38: Reverse selected edits and confirm Agent exports

**What to build:** Expand a committed task, reverse individual changes or the whole group and request an export.

**Blocked by:** 33 Preview and render synchronized cuts; 37 Plan and commit a compound video edit

**Status:** ready-for-agent

**Spec and tests:** Q47–48 T9 T11

- [ ] Preview dependencies and create a compensating revision for partial reversal. Preserve other steps and persist Redo.
- [ ] Show format, language, Display Mode, filename, resolution, duration, style limits and overwrite effect. Require bound approval and default to new output.
- [ ] Test removing only highlights, rejecting stale export approval and blocking source overwrite. Show progress and offer download only after success.
