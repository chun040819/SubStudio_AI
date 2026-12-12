# 06: Preview and commit a draft atomically

**What to build:** Review the exact changes, select a subset and commit once.

**Blocked by:** 05 Manage alternative Draft Edit Plans

**Status:** done

**Spec and tests:** Q2–3 Q7 T3

- [x] Bind approval to Project, base revision, draft version and preview digest.
- [x] Reject stale previews and require fresh confirmation. Preserve valid steps for retry.
- [x] Test mid-commit failure and duplicate transport replay. One successful group takes one Undo.

## Comments

The Workspace reviews a subset of saved source-time cuts. Commit stores the resulting cuts in one revision and retains the draft. Revalidation preserves saved cuts and recalculates their impact against the new head. Timeline mapping, Cue remapping and cut rendering are tracked in #11, #15 and #33.
