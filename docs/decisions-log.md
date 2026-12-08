# Requirements Interview — Decisions Log

Running record of confirmed decisions from the grilling session. Final PRD / architecture / plan will be consolidated from this.

## Environment facts (verified 2026-12-08)

- Dev machine: Apple M2 Pro, 16 GB RAM.
- `ffmpeg`/`ffprobe` (Homebrew) present but **built without libass**: no `subtitles`/`ass` filter. Burn-in requires `brew install ffmpeg-full` (keg-only; backend must take ffmpeg path from env `FFMPEG_BIN`).
- System Python 3.9 — use `uv` with Python 3.11+.
- Node 26 available.
- iAI gateway (`https://www.iai.nkust.edu.tw/aihub/v1`) is a LiteLLM proxy in front of vLLM. Single key in `.env` as `API_KEY` serves ASR and LLM.

## iAI API probe results (2026-12-08)

- **ASR `Asr`** (Whisper-family, 448-token window): `verbose_json` returns `segments[{start,end,text}]`, `words: null`. Only `text|json|verbose_json` accepted (SRT → 400). ~0.5 s per 14 s clip; 30-min 7 MB mp3 accepted, 25 s.
- Long files unreliable: starts snap to 30 s multiples, merged/truncated segments, end > duration. ≤30 s requests accurate (~1 s). → ADR-0003.
- Output mixes Simplified/Traditional across requests → always OpenCC.
- With `language=zh` forced (or detected), English speech gets *translated* to Chinese. Language must be consistent per Project; mixed-language videos unsupported.
- **LLM**: `Furen-std` (262k ctx) returns valid JSON with `response_format: json_object`, ~0.7 s for 3 Cues. `Nkust` is a reasoning model (slow, leaks reasoning) — avoid. Default `LLM_MODEL=Furen-std`.

## Round 1 (2026-12-08)

| # | Topic | Decision |
|---|---|---|
| Q1 | Runtime | Frontend + backend run locally on the Mac (localhost). No Docker, no remote deploy. |
| Q2 | ASR engine | School iAI ASR API (`model=Asr`). Timestamp support pending verification — see ADR-0002. |
| Q3 | LLM | OpenAI-compatible client; `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` in `.env`; default iAI. |
| Q4 | Preview vs export | CSS overlay preview + ASS/libass export, constrained style model — ADR-0001. |
| Q5 | Languages | Target menu: zh-TW, en, ja, ko. Only zh-TW ↔ en verified/accepted. |
| Q6 | AI Polish | Off by default, user-triggered, per-line diff accept/revert, never alters timing/IDs/count. |
| Q7 | Editor scope | MVP: edit original/translation text, numeric start/end + "set to current time", add, delete, click-to-seek, active-line highlight. Optional: split, merge, undo/redo, read-only timeline. Future: drag timeline, zoom, word highlight. |
| Q8 | Jobs | In-process background thread, state in memory + persisted to project folder, frontend polls `/jobs/{id}` every 1 s. One job at a time. Retry button resumes from failed step. |
| Q9 | Storage | `data/projects/<id>/` with source video, audio, `project.json`, exports, `tmp/` (cleaned after job). Home page lists recent projects (open/delete). No SQLite. |

## Round 2 (2026-12-08)

| # | Topic | Decision |
|---|---|---|
| Q10 | ASR fallback | If iAI lacks segment timestamps, add local `mlx-whisper` (large-v3-turbo) switched by `ASR_ENGINE=iai\|mlx`. Else iAI only. |
| Q11 | Chunking | Single path for all lengths: 16 kHz mono mp3 32 kbps; cut ~5 min at nearest `silencedetect` silence, no overlap; ≤2 concurrent requests; 3 retries w/ exponential backoff; offset + merge; progress = chunks done/total. Chunk length tuned to API limits. |
| Q12 | Terms | **Cue** = on-screen subtitle entry; **Chunk** = ASR audio slice. "Segment" only for raw ASR response. |
| Q13 | Cue shaping | Deterministic rules: zh ≤16 chars/line, en ≤42 chars; Cue 1–7 s; split at punctuation, time by word timestamps else char-proportional; merge too-short; zh always OpenCC `s2twp`. |
| Q14 | Translation | Batches of 40 Cues + 5 read-only context Cues each side; JSON `[{id,text}]` in/out; validate exact ID set; retry batch once, then per-Cue for missing; progress by batch; only fills Translation. |
| Q15 | Stale | Editing original after translation flags Stale Translation + "re-translate this Cue"; no auto re-translate; manually edited Translations not overwritten by batch without confirmation. |
| Q16 | Style model | Shared: bundled font only (Noto Sans TC / Noto Serif TC), bold, position top/middle/bottom + vertical margin %, alignment L/C/R, bilingual order. Per-row (original/Translation): size (% of video height), color. 3 Presets: Short-form, Lecture, Cinema. |
| Q17 | Outline vs Box | Mutually exclusive (ASS `BorderStyle=3` reuses OutlineColour as box). Outline: width + color. Box: color + opacity. |
| Q18 | Video export | `ffmpeg-full` via `FFMPEG_BIN`, startup check for `subtitles` filter; libx264 `-crf 20 -preset veryfast`, `yuv420p`, source resolution; AAC 192k; progress from `-progress out_time`; content follows current Display Mode. |
| Q19 | Input & errors | ffprobe validation: unreadable reject with reason; no audio track: preview + manual Cues, Generate disabled with reason. Unplayable codec: error (proxy transcode = optional). Silence/empty ASR: 0 Cues + "no speech detected". Filter hallucination Cues in silent regions. Limits: 2 GB, 2 h. |

## Round 3 (2026-12-08)

| # | Topic | Decision |
|---|---|---|
| Q20 | Subtitle files | SRT/VTT follow export Display Mode; Bilingual = 2 lines per Cue in style order. ASS carries full style; bilingual via two Styles in one Dialogue (`\N` + `{\r<TranslationStyle>}`). Filenames `<project>.<lang>.srt`, `.bi` for bilingual. Download ASS == burn-in ASS. |
| Q21 | Flow | "Generate" dialog: source lang + optional target → chained Job (ASR → Cue shaping → translate). Separate "Translate" later. Regenerate overwrites after confirm. States: empty (drop zone) / processing (progress bar over preview, playback ok, editor locked) / editing. |
| Q22 | Saving | Auto-save, debounce 1 s, `PUT project.json`; saved/saving indicator. |
| Q23 | Stack | Monorepo `frontend/` + `backend/`. React + Vite + TS + Tailwind + shadcn/ui + Zustand. FastAPI, Python 3.12 via uv, pysubs2, opencc, openai SDK. Video via Range-capable FileResponse; Vite proxy `/api`. |
| Q24 | UI language | English UI, no i18n. |
| Q25 | Acceptance | See PRD (A ≤3 min end-to-end 45 s clip; B 30 min ≤15 min w/ live progress, SRT spot-check; C visual match; D no crash + retry). pytest on Cue shaping, translation ID validation, ASS generation, offset merge. No frontend tests. |
| Q26 | Milestones | M1 upload→ASR→editor→preview→SRT/VTT; M2 translate, bilingual, style, ASS, burn-in; M3 long-video hardening, AI Polish, optional editor features, docs/demo. `git init` now, public GitHub near end. |

## Round 4 (2026-12-08) — after API probe

| # | Topic | Decision |
|---|---|---|
| Q10′ | ASR fallback | Resolved: iAI timestamps sufficient; **no mlx fallback**. |
| Q27 | Chunking (supersedes Q11 5-min) | Chunks ≤ ~25 s cut at longest silence near limit; hard cut at energy minimum if none; ≤4 concurrent; snap Cue edges to speech onset/offset within ±1.5 s using same `silencedetect` pass — ADR-0003. |
| Q28 | Language | "Auto" = detect on first speech Chunk, then lock for all Chunks. One main language per Project; mixed-language = known limitation. |
| Q29 | Timing accuracy | Cue start after a pause ≤0.5 s off; char-proportional split Cues ≤1 s off. |
| Q30 | Env vars | `API_KEY`, `API_BASE_URL`, `ASR_MODEL=Asr`, `LLM_MODEL=Furen-std`, `FFMPEG_BIN`, `FFPROBE_BIN`. |

Interview closed. Consolidated into `PRD.md`, `ARCHITECTURE.md`, `PLAN.md`.
