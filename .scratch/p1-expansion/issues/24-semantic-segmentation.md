# 24: Preview lossless semantic resegmentation

**What to build:** Review suggested boundaries and configurable reading limits before applying.

**Blocked by:** 06 Preview and commit a draft atomically; 23 Inspect ranked semantic annotations

**Status:** done

**Spec and tests:** Q34–35 T7

- [x] Validate timing programmatically, use reliable alignment when present and protect manual boundaries and terms.
- [x] Default to 16 Chinese or 42 English characters per line, two lines per language, 1–7 s and 10/20 characters per second.
- [x] Test mixed text, repeated phrases and short exceptions. Retain exact text and legal nonoverlapping times. Flag stale Translations.

## Comments

- Boundaries are computed without a model: punctuation, spaces, word alignment, then protected text, Glossary terms and cached annotations kept whole.
- Limits can be overridden per Project. Per-style (Preset) overrides named in Q35 are not implemented.
- Without alignment, Chinese can be cut between any two characters unless a term, annotation or protection holds them.
