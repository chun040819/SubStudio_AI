# 07: Translation and Display Mode

**What to build:** The user translates Cues (in the Generate dialog or later via Translate), edits Translations, and switches between Original, Translation and Bilingual Display Modes in preview and subtitle files. Editing original text after translating flags a Stale Translation that can be re-translated per Cue. Spec stories 18, 34–42, 55–56, 71.

**Blocked by:** #05, #06

**Status:** ready-for-agent

- [ ] Translate Job: batches of 40 Cues + 5 read-only context Cues each side, `json_object` response `{items:[{id,text}]}`, exact ID set validated, batch retried once then per-Cue for missing IDs; writes Translation only; progress by batch
- [ ] Generate dialog optional target language chains translation; Translate button for existing Cues; targets zh-TW, en, ja, ko
- [ ] Translation editable inline; manual edit sets `translationEdited`
- [ ] Editing original text after translation sets Stale Translation flag (visible marker); per-Cue re-translate clears it
- [ ] Batch re-translate asks before overwriting manually edited Translations
- [ ] Display Mode toggle affects preview; switching never regenerates text
- [ ] SRT/VTT for `translation` and `bilingual` modes (bilingual = two lines per Cue, order from style, default original first)
- [ ] Tests (fake LLM): Cue count and timing unchanged after translation; missing/extra IDs handled via retry and per-Cue fallback; malformed JSON retried; stale flag set on original edit; bilingual SRT layout
