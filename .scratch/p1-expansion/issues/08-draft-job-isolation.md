# 08: Isolate background work by draft

**What to build:** Analyze A while editing and committing B in the same Project.

**Blocked by:** 06 Preview and commit a draft atomically; 07 Pause and recover background Jobs

**Status:** done

**Spec and tests:** Q4–7 T3

- [x] Lock only A and keep inputs fixed. Show global progress and cancellation. Reject a second Job.
- [x] Return results only to A and require revalidation after B commits. Keep B selected.
- [x] Interleave A checkpoints on revision 10 with B committing 11. Restart and verify both drafts and exclusions.

## Comments

The Translate action runs against the selected draft's base Revision. Its results remain a proposal until preview and confirmation. Other drafts can save changes and commit during the Job. Revalidation retains translations when their inputs are unchanged and clears the proposal when its dependencies change. Cut exclusions and translation selection are saved to the draft as they are toggled.
