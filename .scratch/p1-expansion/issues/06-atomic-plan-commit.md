# 06: Preview and commit a draft atomically

**What to build:** Review the exact changes, select a subset and commit once.

**Blocked by:** 05 Manage alternative Draft Edit Plans

**Status:** ready-for-agent

**Spec and tests:** Q2–3 Q7 T3

- [ ] Bind approval to Project, base revision, draft version and preview digest.
- [ ] Reject stale previews and require fresh confirmation. Preserve valid steps for retry.
- [ ] Test mid-commit failure and duplicate transport replay. One successful group takes one Undo.
