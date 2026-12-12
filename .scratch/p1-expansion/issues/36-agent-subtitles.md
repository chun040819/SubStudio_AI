# 36: Edit captions and highlights through conversation

**What to build:** Request translation, corrections, resegmentation and semantic emphasis on selected Cues.

**Blocked by:** 22 Protect and undo reviewed corrections; 24 Preview lossless semantic resegmentation; 27 Link highlights across bilingual rows; 35 Run validated single-step Agent edits

**Status:** ready-for-agent

**Spec and tests:** Q30 Q40 Q42–44 T9

- [ ] Expose typed domain actions for adding, editing, deleting, splitting, merging and retiming Cues. Show exact diffs and protected conflicts.
- [ ] Stage proposed corrections for human review and preserve manual overrides. Skip uncertain bilingual matches.
- [ ] Test selecting two Cues, requesting yellow terms then red terms and limiting scope. Verify unrelated Cues remain intact.
