# 04: Full Cue shaping rules

**What to build:** Generated Cues are comfortable to read: short lines, sensible durations, splits at punctuation, no phantom Cues during silence. Spec stories 25–27, 29.

**Blocked by:** #02

**Status:** resolved

- [x] zh ≤16 chars, en ≤42 chars per Cue line
- [x] Cue duration 1–7 s; too-short Cues merged with neighbour
- [x] Long segments split at punctuation with char-proportional timing (no word timestamps exist)
- [x] Cues inside silent regions and known hallucination phrases dropped
- [x] Table-driven tests against the Cue shaping public function covering each rule and edge cases (no punctuation, single long word, mixed punctuation, empty text)

## Comments

- Implemented on integration/mvp-04-06 (commits 5f8cf8c, 39d4825, c5a3a01, review fixes dcdf672)
