# 04: Full Cue shaping rules

**What to build:** Generated Cues are comfortable to read: short lines, sensible durations, splits at punctuation, no phantom Cues during silence. Spec stories 25–27, 29.

**Blocked by:** #02

**Status:** ready-for-agent

- [ ] zh ≤16 chars, en ≤42 chars per Cue line
- [ ] Cue duration 1–7 s; too-short Cues merged with neighbour
- [ ] Long segments split at punctuation with char-proportional timing (no word timestamps exist)
- [ ] Cues inside silent regions and known hallucination phrases dropped
- [ ] Table-driven tests against the Cue shaping public function covering each rule and edge cases (no punctuation, single long word, mixed punctuation, empty text)
