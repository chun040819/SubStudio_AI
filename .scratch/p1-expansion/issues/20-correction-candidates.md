# 20: Propose evidence-based corrections

**What to build:** Opt into correction during generation or rerun selected Cues.

**Blocked by:** 13 Reuse valid analysis after local edits; 18 Inspect Nkust visual evidence; 19 Manage a portable Project Glossary

**Status:** done

**Spec and tests:** Q11 Q25–29 T6

- [x] Use three neighbors each side, same-scene evidence within 15 s, summary, glossary and accepted context. Support text-only fallback.
- [x] Attach range, replacement, type, reasons and timed sources. Grade Strong, Moderate, Weak or Rejected. Count one frame once.
- [x] Test phonetic LoRA support, conflicting OCR and unrelated slides. Suggestions never edit Cues automatically.

## Comments

Job `correct` (params `cueIds`, `neighbourCues` = 3, `windowUs` = 15 s) or `generate` with `correct: true`. One summary request, then batches of Cues, each with its neighbours, same-scene frame evidence in the window (other-scene evidence is sent flagged `otherScene`), the glossary and accepted corrections. `ocrText` is declared for consent only when frame text is sent; with no frames the run is text-only. The grade is computed here: Rejected if protected or not a plausible mishearing (Glossary variant or spelling similarity); Weak if on-screen text conflicts, nothing supports it or only another scene does; Moderate for neighbour, accepted-precedent or frame-context support; Strong for same-scene slide text or a Glossary term. A slide counts once however many frames show it. Candidates are stored in `project.db`; accept/reject UI is #21.
