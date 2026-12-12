# 10: Compare and apply independent ASR Runs

**What to build:** Regenerate recognition and review differences before replacing Cues.

**Blocked by:** 04 Persist Project Revisions and Undo/Redo; 07 Pause and recover background Jobs; 09 Control AI disclosures and inspect usage

**Status:** done

**Spec and tests:** Q11–12 T2

- [x] Retain raw and processed results. Flag missing legacy provenance and never invent confidence.
- [x] Match by time overlap and text similarity including split, merged and uncertain groups. Preview protected conflicts.
- [x] Test selected, batch and confirmed full replacement followed by grouped Undo. Both Runs remain available.
