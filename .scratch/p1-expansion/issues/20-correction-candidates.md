# 20: Propose evidence-based corrections

**What to build:** Opt into correction during generation or rerun selected Cues.

**Blocked by:** 13 Reuse valid analysis after local edits; 18 Inspect Nkust visual evidence; 19 Manage a portable Project Glossary

**Status:** ready-for-agent

**Spec and tests:** Q11 Q25–29 T6

- [ ] Use three neighbors each side, same-scene evidence within 15 s, summary, glossary and accepted context. Support text-only fallback.
- [ ] Attach range, replacement, type, reasons and timed sources. Grade Strong, Moderate, Weak or Rejected. Count one frame once.
- [ ] Test phonetic LoRA support, conflicting OCR and unrelated slides. Suggestions never edit Cues automatically.
