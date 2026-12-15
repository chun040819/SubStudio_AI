# 34: Ask about the current Project in the Assistant panel

**What to build:** Open a collapsible right panel, search Cues and continue a scoped conversation after reopening.

**Blocked by:** 05 Manage alternative Draft Edit Plans; 09 Control AI disclosures and inspect usage

**Status:** done

**Spec and tests:** Q43 Q46 Q49 T9

- [x] Use the existing bilingual controls. Persist messages, summaries, targets and references by Project. Clearing a chat leaves edit history intact.
- [x] Refresh selection and draft context before each turn. Show matching excerpts and seek to their source.
- [x] Test two Projects, switching drafts, clearing chat and ambiguous follow-ups without leaking context.


## Comments

Conversations, messages, the last target and a summary live in each Project's `project.db`. A turn rereads the Project, the active draft and its Cues, then resolves the target in the Q43 order and asks (`needsInput`) instead of widening. The Assistant calls no model here: it searches Cues (literal or Glossary-aware `term`), shows excerpts with a Source Time to seek to, and records the target. Tool execution and plans arrive with #35–38.
