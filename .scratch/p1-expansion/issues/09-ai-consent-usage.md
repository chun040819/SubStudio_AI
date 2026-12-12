# 09: Control AI disclosures and inspect usage

**What to build:** Manage per-Project provider grants and inspect usage without quotas.

**Blocked by:** 01 Open and migrate SQLite Projects; 02 Configure AI providers and inspect capabilities

**Status:** ready-for-agent

**Spec and tests:** Q21 Q24 Q61 T5

- [ ] Separate audio, subtitle text, OCR text and images. Block unauthorized transfers after revocation or destination change.
- [ ] Show calls, available tokens, audio duration, frames, time and cache hits. Estimate points only at verified rates.
- [ ] Test high counters and missing costs without alerts or caps. Respect provider limits and at most two transient retries.
