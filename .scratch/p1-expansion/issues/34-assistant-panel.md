# 34: Ask about the current Project in the Assistant panel

**What to build:** Open a collapsible right panel, search Cues and continue a scoped conversation after reopening.

**Blocked by:** 05 Manage alternative Draft Edit Plans; 09 Control AI disclosures and inspect usage

**Status:** ready-for-agent

**Spec and tests:** Q43 Q46 Q49 T9

- [ ] Use the existing bilingual controls. Persist messages, summaries, targets and references by Project. Clearing a chat leaves edit history intact.
- [ ] Refresh selection and draft context before each turn. Show matching excerpts and seek to their source.
- [ ] Test two Projects, switching drafts, clearing chat and ambiguous follow-ups without leaking context.
