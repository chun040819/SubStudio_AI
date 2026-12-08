# 01: Walking skeleton: upload and play a video

**What to build:** A user starts the app, sees the home screen, drops a video file, and lands in the workspace with the video playing at its true aspect ratio. Recent Projects are listed and can be reopened or deleted. A health check reports whether ffmpeg has libass and whether the API key works. This ticket also establishes the test harness every later ticket uses: HTTP-API tests, a fake AI gateway client injected as a dependency, and fixture media generated at test time. Spec stories 1–3, 6–9, 11–12, 85–87.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

- [ ] Backend (uv, Python 3.12, FastAPI) and frontend (Vite + React + TS + Tailwind + shadcn/ui + Zustand) scaffolded; dev proxy routes `/api` to backend
- [ ] `.env` read for `API_KEY`, `API_BASE_URL`, `ASR_MODEL`, `LLM_MODEL`, `FFMPEG_BIN`, `FFPROBE_BIN`, `DATA_DIR`; nothing secret reaches the browser
- [ ] Health endpoint reports ffmpeg `subtitles` filter availability and API key validity; UI shows a warning banner when either fails
- [ ] Upload of MP4/MOV/WebM creates a Project with ffprobe metadata (duration, width, height, hasAudio, codec); unreadable file rejected with a reason
- [ ] Video streamed with HTTP Range support; portrait and landscape both preview uncropped
- [ ] Home screen lists recent Projects; open and delete work
- [ ] Bundled Noto Sans TC / Noto Serif TC fonts present for later style work
- [ ] Test harness: API tests via FastAPI test client; fake AI gateway via dependency override; fixture generator makes speech (macOS `say`), silent, no-audio, corrupt, portrait and landscape media
- [ ] Tests: upload valid/corrupt files, list/delete Projects, Range request returns 206
