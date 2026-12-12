# 08: Isolate background work by draft

**What to build:** Analyze A while editing and committing B in the same Project.

**Blocked by:** 06 Preview and commit a draft atomically; 07 Pause and recover background Jobs

**Status:** ready-for-agent

**Spec and tests:** Q4–7 T3

- [ ] Lock only A and keep inputs fixed. Show global progress and cancellation. Reject a second Job.
- [ ] Return results only to A and require revalidation after B commits. Keep B selected.
- [ ] Interleave A checkpoints on revision 10 with B committing 11. Restart and verify both drafts and exclusions.
