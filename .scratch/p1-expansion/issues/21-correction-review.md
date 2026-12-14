# 21: Review and batch-approve corrections

**What to build:** Compare a suggestion against audio and frames, then edit, accept or reject it.

**Blocked by:** 06 Preview and commit a draft atomically; 20 Propose evidence-based corrections

**Status:** done

**Spec and tests:** Q29–30 T6

- [x] Show diff, grade, evidence, time and audio replay separately from AI Polish.
- [x] Filter by grade, type and time. Require confirmation even for Strong. Weak is inspect-only and Rejected cannot apply.
- [x] Test subset approval, stale review and grouped rollback. Excluded Cues remain intact.

## Comments

`POST /candidates/review` accepts or rejects chosen candidates atomically; accepting needs `confirmCount` equal to the number of ids, applies optional edited replacements, and writes all Cues in one revision so one Undo reverts the batch. The Workspace "Corrections" dialog (separate from AI Polish) shows diff, grade, reasons, timed sources, audio replay of the Cue, and filters by grade, type and time. Rejections are remembered per Cue text. Candidate-level undo and history are #22.
