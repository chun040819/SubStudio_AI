# SubStudio AI — Product Requirements

> [P1 product requirements and scope](p1/README.md) extend the MVP below with single-source editing, multimodal correction and semantic captions. See the [confirmed functional specification](../.scratch/p1-expansion/spec.md) for acceptance criteria.

Deep-learning course term project. Due **2027-01-03 23:59**. Terms follow [`GLOSSARY.md`](../GLOSSARY.md); decision history in [`decisions-log.md`](./decisions-log.md).

## 1. Product

A local, single-user AI subtitle studio. User drops in a video, gets timed subtitles (ASR), optional translation (LLM), edits them against a live preview, styles them, and exports subtitle files or a burned-in MP4. Not a video editor.

**Users**: short-form creators, long-form/podcast creators, teachers/students, bilingual creators.

**Runs**: frontend + backend on the developer's Mac (localhost). AI via school iAI API (OpenAI-compatible).

## 2. Feature priority

### MVP (must)

| Area | Requirement |
|---|---|
| Import | Upload MP4/MOV/WebM (≤2 GB, ≤2 h). ffprobe metadata (duration, resolution, aspect, audio presence). Reject unreadable files with reason. Preview immediately, aspect preserved (portrait and landscape). |
| Projects | One video per Project. Home lists recent Projects (open/delete). Auto-save (debounce 1 s). |
| Interface | Five workspace sections (Cues, AI tools, Style, Cutting, Export), following the system light or dark scheme with an override in Settings. Available in Traditional Chinese (Taiwan) and English. The Interface Language follows the browser on first visit, switches in place on Home and in the editor, and remembers manual choices per browser. It is independent of subtitle and Translation settings. |
| ASR | Generate dialog: source language (Auto/zh/en/ja/ko) + optional translation target. Chained Job with step + progress display. Any length via ≤25 s Chunks. zh output always Traditional (Taiwan). |
| Cue shaping | Deterministic: zh ≤16 chars, en ≤42 chars; 1–7 s; split at punctuation; merge too-short; snap edges to speech; drop hallucinations in silent regions. |
| Translation | zh-TW ↔ en verified; ja/ko available, unverified. Context-aware batches, ID-locked. Stale Translation flag + per-Cue re-translate. |
| Editor | Cue list; edit original/Translation; numeric start/end + "set to current time"; add; delete; click-to-seek; active-Cue highlight; live preview of edits. |
| Display Mode | Original / Translation / Bilingual toggle, preview and export. |
| Style | Subtitle Style: bundled font (Noto Sans TC / Noto Serif TC), bold, position (top/middle/bottom + margin %), alignment, bilingual order, Outline **or** Box, per-row size (% height) + color. Presets: Short-form, Lecture, Cinema. Live CSS preview. |
| Export files | SRT, VTT, ASS (per Display Mode). |
| Export video | Burn-in MP4 (H.264/AAC, source resolution) with progress. |
| Errors | Clear messages for invalid file, no audio track, no speech, API/key/network failure, missing libass. Failed Job retries from failed step. |

### Optional (if time)

Split Cue at playhead, merge with next, undo/redo, read-only bottom timeline (click to seek), AI Polish (user-triggered, per-Cue diff accept/revert), preview proxy transcode for unplayable codecs.

> AI Polish is planned in M3; treat as "should" once MVP passes.

### Future / out of scope

Drag/zoom timeline, word-level highlight, speaker diarization, animated captions, mixed-language videos, accounts, collaboration, cloud storage, streaming, model training, remote/cloud deploy (local Docker is the supported way to run it).

## 3. Acceptance criteria

| ID | Scenario | Pass condition |
|---|---|---|
| A | ~45 s portrait zh video | Upload → zh-TW Cues + en Translation → Short-form Preset → edit a few Cues → bilingual MP4 export in **≤3 min** total. Aspect preserved; subtitle position visually matches preview. |
| B | ~30 min landscape lecture/interview | ASR + Cue shaping complete in **≤15 min** with continuously updating progress. SRT exported. Spot-check 5 points: Cue start after a pause ≤0.5 s off; proportional-split Cues ≤1 s off. |
| C | Style customisation | Changing size, color, position, Outline/Box, bilingual order updates preview instantly. Exported MP4 frame vs preview screenshot side by side: visually consistent. |
| D | Failure handling | Invalid file, no-audio video, silent video, wrong API key, offline network: understandable message, no crash. Interrupted Job can be retried. |
| E | Switch Interface Language | Home and editor update immediately, including supported Job states and error summaries. The manual choice survives reload. Cue edits, source and target languages, and Display Mode stay intact. |
| T | Automated tests | pytest passes for Cue shaping, Chunk offset merge, translation ID validation, ASS generation. |

## 4. Known limitations (to report in README)

- One main language per Project; code-switching speech gets translated into the locked language by the ASR model.
- No word timestamps: Cues split inside a long ASR segment use char-proportional timing (±1 s).
- Preview (CSS) and export (libass) are near-identical, not pixel-identical.
- Requires school iAI API access and Docker (or, without Docker, `ffmpeg-full` with libass).

## 5. Course deliverables

Public GitHub repo, source, dependency lists (`pyproject.toml`/`uv.lock`, `package.json`), `.env.example`, `.gitignore`, English README following <https://github.com/dr-chenglung/term-project-guide>, architecture diagram, ≥3 screenshots, ≤3 min English demo video (subtitled by SubStudio itself), test results + known limitations, models/tools/references.
