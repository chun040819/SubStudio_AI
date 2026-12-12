# 12: Protect exact text occurrences in a Cue

**What to build:** Protect one occurrence of repeated text without locking other words.

**Blocked by:** 04 Persist Project Revisions and Undo/Redo

**Status:** ready-for-agent

**Spec and tests:** Q31 Q40 T7

- [ ] Bind row, Cue, Unicode scalar range, substring and hash. Convert browser offsets without splitting graphemes.
- [ ] Reanchor unchanged protected text only when unique. Flag ambiguous changes and offer unlock.
- [ ] Test two LoRA occurrences beside emoji and combining marks, preceding edits, reload and Undo.
