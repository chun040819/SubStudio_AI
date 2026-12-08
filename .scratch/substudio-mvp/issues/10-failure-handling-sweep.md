# 10: Failure handling sweep (scenario D)

**What to build:** Every expected failure produces an understandable message and no crash, and failed Jobs resume from the failed step. Spec stories 3–5, 10, 30–32.

**Blocked by:** #03

**Status:** ready-for-agent

- [ ] Upload > 2 GB or > 2 h refused with stated limits; upload progress shown
- [ ] No-audio video: Generate disabled with reason; manual Cues still possible
- [ ] Silent video: Job completes with 0 Cues and "No speech detected"
- [ ] Wrong API key, network failure, gateway 5xx: Job fails with a human-readable error naming the cause
- [ ] Retry resumes from failed step (cached Chunks skipped, finished steps not re-run)
- [ ] Tests (fake gateway + fixtures) for each case above
