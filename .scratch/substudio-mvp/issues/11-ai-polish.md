# 11: AI Polish

**What to build:** The user triggers AI Polish and reviews per-Cue suggestions (typos, punctuation, filler words) as diffs to accept or revert; timing and Cue count never change. Spec stories 78–80.

**Blocked by:** #07

**Status:** resolved

- [x] Polish Job reuses ID-locked batching; returns suggestions, does not write original text directly
- [x] Diff view per Cue with accept / revert, plus accept-all
- [x] Accepting marks the Cue's Translation stale if one exists
- [x] Tests (fake LLM): suggestions keyed by existing IDs only; timing/count untouched; accepting updates text

After review fixes, the full backend suite passed with `docker compose --profile test run --rm --build test` (138 passed, zero skips, 50.23 seconds). Python type checking and the frontend build passed.
