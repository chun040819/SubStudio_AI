# 11: AI Polish

**What to build:** The user triggers AI Polish and reviews per-Cue suggestions (typos, punctuation, filler words) as diffs to accept or revert; timing and Cue count never change. Spec stories 78–80.

**Blocked by:** #07

**Status:** ready-for-agent

- [ ] Polish Job reuses ID-locked batching; returns suggestions, does not write original text directly
- [ ] Diff view per Cue with accept / revert, plus accept-all
- [ ] Accepting marks the Cue's Translation stale if one exists
- [ ] Tests (fake LLM): suggestions keyed by existing IDs only; timing/count untouched; accepting updates text
