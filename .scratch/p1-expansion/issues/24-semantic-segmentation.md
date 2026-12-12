# 24: Preview lossless semantic resegmentation

**What to build:** Review suggested boundaries and configurable reading limits before applying.

**Blocked by:** 06 Preview and commit a draft atomically; 23 Inspect ranked semantic annotations

**Status:** ready-for-agent

**Spec and tests:** Q34–35 T7

- [ ] Validate timing programmatically, use reliable alignment when present and protect manual boundaries and terms.
- [ ] Default to 16 Chinese or 42 English characters per line, two lines per language, 1–7 s and 10/20 characters per second.
- [ ] Test mixed text, repeated phrases and short exceptions. Retain exact text and legal nonoverlapping times. Flag stale Translations.
