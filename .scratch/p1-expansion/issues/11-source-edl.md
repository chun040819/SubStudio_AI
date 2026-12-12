# 11: Edit video through a source-time EDL

**What to build:** Trim, keep, remove and restore preview intervals without changing the source.

**Blocked by:** 06 Preview and commit a draft atomically

**Status:** done

**Spec and tests:** Q13–14 Q50 Q55 T4

- [x] Support explicit Source Time and default to Preview Time. Map ranges across joins without restoring gaps.
- [x] Merge adjacent and overlapping removals. Reject invalid bounds and full-video removal.
- [x] Test a 60 s source minus 10–15 s. Source 20 maps to 15, preview 30–40 maps to 35–45 and Undo restores 60 s.


## Comments

The Project Timeline API reads, maps, previews and applies source-anchored edits. Under `/api/projects/{projectId}/timeline`, `GET` returns retained source/preview pairs, `POST /map` maps ranges, `POST /preview` returns the proposed timeline and warnings, and `POST` applies the edit in one revision. Preview and apply accept the current `If-Match` revision. Ranges use seconds and default to Preview Time. Use Source Time to restore part of a cut. A Preview Time restore selects collapsed joins inside the range or at the selected video edges.

Draft review uses the same EDL validation and duration calculation. Interactive playback, Cue synchronization and rendering are covered by later tickets.
