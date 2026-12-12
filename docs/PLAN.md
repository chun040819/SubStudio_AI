# SubStudio AI — Implementation Plan

> Follow the [P1 implementation sequence](p1/PLAN.md) and [release tests](p1/TESTS.md) for the expansion. The original MVP milestones follow.

Due 2027-01-03. Each milestone ends with an end-to-end demoable state. Specs: [PRD](./PRD.md), [Architecture](./ARCHITECTURE.md).

## M0 — Setup (½ h)

- [ ] `brew install ffmpeg-full`; verify `subtitles` filter.
- [ ] Download Noto Sans TC / Noto Serif TC into `backend/fonts/`.
- [ ] Scaffold `backend/` (uv, FastAPI) and `frontend/` (Vite React TS, Tailwind, shadcn/ui).
- [ ] `/api/health` reports ffmpeg/libass + API key status.

## M1 — End-to-end transcription (day 1)

- [ ] Upload + ffprobe validation + project folder/`project.json`; home list.
- [ ] Range video endpoint; workspace layout (top bar, left Cue list, center player, right panel).
- [ ] Job runner + polling + progress UI + retry.
- [ ] `media.py`: extract audio, silencedetect, Chunking. **Test**: chunk boundaries.
- [ ] `asr.py`: per-Chunk calls, language lock, offset merge, cache. **Test**: offset merge.
- [ ] `cues.py`: shaping, snapping, hallucination filter, OpenCC. **Test**: shaping rules.
- [ ] Editor MVP: edit text, times, set-to-current, add, delete, seek, active highlight; auto-save.
- [ ] CSS overlay preview (default style).
- [ ] SRT/VTT export.
- ✅ Exit: scenario B minus timing tuning works on a real video.

## M2 — Translation, style, render (day 2)

- [ ] `translate.py` batched ID-locked translation. **Test**: ID validation + fallback.
- [ ] Stale Translation flag + per-Cue re-translate; Display Mode toggle.
- [ ] Style panel + 3 Presets + CSS overlay honoring full Subtitle Style.
- [ ] `subtitles.py` ASS generation (bilingual styles). **Test**: ASS output.
- [ ] Render Job (burn-in MP4) with progress + download.
- ✅ Exit: scenarios A and C pass.

## M3 — Hardening & extras

- [ ] 30-min run: measure time, spot-check timing, tune Chunk/snap params (scenario B).
- [ ] Scenario D sweep: invalid file, no audio, silence, bad key, offline.
- [ ] AI Polish (diff accept/revert).
- [ ] Optional editor features: split, merge, undo/redo, read-only timeline.
- [ ] UI polish (empty states, loading, keyboard: space play/pause).

## M4 — Deliverables

- [ ] English README per course template; architecture diagram; ≥3 screenshots.
- [ ] Test results + known limitations; models/tools/references.
- [ ] Demo video ≤3 min, subtitled with SubStudio.
- [ ] Public GitHub repo, push.
