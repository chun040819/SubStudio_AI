# SubStudio AI — Implementation Plan

> Follow the [P1 implementation sequence](p1/PLAN.md) and [release tests](p1/TESTS.md) for the expansion. The original MVP milestones follow.

Due 2027-01-03. Each milestone ends with an end-to-end demoable state. Specs: [PRD](./PRD.md), [Architecture](./ARCHITECTURE.md).

## M0 — Setup (½ h)

- [x] `brew install ffmpeg-full`; verify `subtitles` filter.
- [x] Download Noto Sans TC / Noto Serif TC into `backend/fonts/`.
- [x] Scaffold `backend/` (uv, FastAPI) and `frontend/` (Vite React TS, Tailwind, shadcn/ui).
- [x] `/api/health` reports ffmpeg/libass + API key status.

## M1 — End-to-end transcription (day 1)

- [x] Upload + ffprobe validation + project folder/`project.json`; home list.
- [x] Range video endpoint; workspace layout (top bar, left Cue list, center player, right panel).
- [x] Job runner + polling + progress UI + retry.
- [x] `media.py`: extract audio, silencedetect, Chunking. **Test**: chunk boundaries.
- [x] `asr.py`: per-Chunk calls, language lock, offset merge, cache. **Test**: offset merge.
- [x] `cues.py`: shaping, snapping, hallucination filter, OpenCC. **Test**: shaping rules.
- [x] Editor MVP: edit text, times, set-to-current, add, delete, seek, active highlight; auto-save.
- [x] CSS overlay preview (default style).
- [x] SRT/VTT export.
- ✅ Exit: scenario B minus timing tuning works on a real video.

## M2 — Translation, style, render (day 2)

- [x] `translate.py` batched ID-locked translation. **Test**: ID validation + fallback.
- [x] Stale Translation flag + per-Cue re-translate; Display Mode toggle.
- [x] Style panel + 3 Presets + CSS overlay honoring full Subtitle Style.
- [x] `subtitles.py` ASS generation (bilingual styles). **Test**: ASS output.
- [x] Render Job (burn-in MP4) with progress + download.
- ✅ Exit: scenarios A and C pass.

## M3 — Hardening & extras

- [x] 30-min run: measure time, spot-check timing, tune Chunk/snap params (scenario B).
- [x] Scenario D sweep: invalid file, no audio, silence, bad key, offline.
- [x] AI Polish (diff accept/revert).
- [x] Optional editor features: split, merge, undo/redo, read-only timeline.
- [x] UI polish (empty states, loading, keyboard: space play/pause).

## M4 — Deliverables

- [x] English README per course template; architecture diagram; ≥3 screenshots.
- [x] Test results + known limitations; models/tools/references.
- [x] Demo video ≤3 min, subtitled with SubStudio.
- [x] Public GitHub repo, push.
