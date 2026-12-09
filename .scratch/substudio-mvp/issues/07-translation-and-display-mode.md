# 07: Translation and Display Mode

**What to build:** The user translates Cues (in the Generate dialog or later via Translate), edits Translations, and switches between Original, Translation and Bilingual Display Modes in preview and subtitle files. Editing original text after translating flags a Stale Translation that can be re-translated per Cue. Spec stories 18, 34–42, 55–56, 71.

**Blocked by:** #05, #06

**Status:** resolved

- [x] Translate Job: batches of 40 Cues + 5 read-only context Cues each side, `json_object` response `{items:[{id,text}]}`, exact ID set validated, batch retried once then per-Cue for missing IDs; writes Translation only; progress by batch
- [x] Generate dialog optional target language chains translation; Translate button for existing Cues; targets zh-TW, en, ja, ko
- [x] Translation editable inline; manual edit sets `translationEdited`
- [x] Editing original text after translation sets Stale Translation flag (visible marker); per-Cue re-translate clears it
- [x] Batch re-translate asks before overwriting manually edited Translations
- [x] Display Mode toggle affects preview; switching never regenerates text
- [x] SRT/VTT for `translation` and `bilingual` modes (bilingual = two lines per Cue, order from style, default original first)
- [x] Tests (fake LLM): Cue count and timing unchanged after translation; missing/extra IDs handled via retry and per-Cue fallback; malformed JSON retried; stale flag set on original edit; bilingual SRT layout

## Comments

- Implemented in a999eee, review fixes on top. Batch re-translate confirmation is an opt-in checkbox in the Translate dialog (edited Translations kept by default). Translation-mode files skip untranslated Cues. Bilingual order reads `style.order` (from #08), original first until then. A Cue the LLM never answers fails the Job but keeps the other Translations; #10 may refine this.
