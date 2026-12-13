# 13: Reuse valid analysis after local edits

**What to build:** Edit one Cue and inspect stale dependencies.

**Blocked by:** 07 Pause and recover background Jobs; 12 Protect exact text occurrences in a Cue

**Status:** done

**Spec and tests:** Q3 Q33 Q59 T3 T7

- [x] Check text, source, ranges, context, model, prompt and settings dependencies before reuse.
- [x] Mark dependent Translation and alignment stale. Preserve manual changes and valid source analysis. Escalate unknown scope to full plan rebuild.
- [x] Count provider calls for local edits and verify color-only changes invoke no inference.
