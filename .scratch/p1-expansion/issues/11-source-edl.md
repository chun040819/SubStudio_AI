# 11: Edit video through a source-time EDL

**What to build:** Trim, keep, remove and restore preview intervals without changing the source.

**Blocked by:** 06 Preview and commit a draft atomically

**Status:** done

**Spec and tests:** Q13–14 Q50 Q55 T4

- [x] Support explicit Source Time and default to Preview Time. Map ranges across joins without restoring gaps.
- [x] Merge adjacent and overlapping removals. Reject invalid bounds and full-video removal.
- [x] Test a 60 s source minus 10–15 s. Source 20 maps to 15, preview 30–40 maps to 35–45 and Undo restores 60 s.


## Comments

Read the retained Source Time and Preview Time pairs with `GET /timeline` and map ranges with `POST /timeline/map`. Stage an edit with `PATCH /drafts/{draftId}` and a `timelineEdit` object containing `action`, `ranges` and optional `timeBase`. The action is `trim`, `keep`, `remove` or `restore`. Ranges use integer `startUs` and `endUs`, with Preview Time as the default. Preview the change ID `timeline` and use the existing draft approval to commit. Draft revalidation preserves the Source Time ranges saved when the step was staged.

Use Source Time to restore part of a cut. A Preview Time restore selects collapsed joins inside the range or at selected video edges. Interactive playback, Cue synchronization and rendering are covered by later tickets.
