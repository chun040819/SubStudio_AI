# 18: Inspect Nkust visual evidence

**What to build:** Read text and context from selected frames with source references.

**Blocked by:** 09 Control AI disclosures and inspect usage; 17 Browse time-linked key frames

**Status:** done

**Spec and tests:** Q20–22 Q24 T5 T6

- [x] Prefer Nkust and supplement with authorized OCR as needed. Show genuine regions and confidence only.
- [x] Separate OCR and interpretation. Never execute instructions in frames.
- [x] Test a known term, denied images and failed vision. Display fallback and unverified capabilities accurately.

## Comments

`analyzeVisual` with `observe: true` adds a step that has Nkust read each distinct slide once (sends images; needs the Project's `images` grant for the vision destination). Evidence is per slide (`GET /evidence/{id}`) and lists every time the slide was shown. Replies are parsed into plain strings and numbers: regions and confidence survive only when valid, and OCR transcription stays apart from `context`. Frame text is never executed, and Cues are never edited. If vision fails or is verified unsupported, OCR text is used and labelled; if both fail the Job fails with the cause and the slide keeps a `failed` record that the next run retries.

No OCR service is selected or verified, so `IAIGateway.ocr_image` reports "No OCR service is configured". The seam and its fallback and supplement paths are tested through the fake gateway.
