# 21: Review and batch-approve corrections

**What to build:** Compare a suggestion against audio and frames, then edit, accept or reject it.

**Blocked by:** 06 Preview and commit a draft atomically; 20 Propose evidence-based corrections

**Status:** ready-for-agent

**Spec and tests:** Q29–30 T6

- [ ] Show diff, grade, evidence, time and audio replay separately from AI Polish.
- [ ] Filter by grade, type and time. Require confirmation even for Strong. Weak is inspect-only and Rejected cannot apply.
- [ ] Test subset approval, stale review and grouped rollback. Excluded Cues remain intact.
