# 37: Plan and commit a compound video edit

**What to build:** Ask to remove pauses, translate into English and emphasize terms, then review one coherent plan.

**Blocked by:** 08 Isolate background work by draft; 31 Shorten pauses with adjustable pacing; 32 Review context-sensitive filler cuts; 36 Edit captions and highlights through conversation

**Status:** ready-for-agent

**Spec and tests:** Q2–7 Q42–45 Q54 T3 T9

- [ ] Show ordered inputs, results, cut cards and durations. Support filler removal, changing selected cuts, partial retry, discard and fresh confirmation.
- [ ] Adapt to empty results. Default to 20 calls per turn, three replans and two transient retries. Pause with an explanation when exhausted.
- [ ] Fail Translation after staging cuts. Verify no partial edits, retry without repeating valid analysis, then commit and undo once.
