# 11: Edit video through a source-time EDL

**What to build:** Trim, keep, remove and restore preview intervals without changing the source.

**Blocked by:** 06 Preview and commit a draft atomically

**Status:** ready-for-agent

**Spec and tests:** Q13–14 Q50 Q55 T4

- [ ] Support explicit Source Time and default to Preview Time. Map ranges across joins without restoring gaps.
- [ ] Merge adjacent and overlapping removals. Reject invalid bounds and full-video removal.
- [ ] Test a 60 s source minus 10–15 s. Source 20 maps to 15, preview 30–40 maps to 35–45 and Undo restores 60 s.
