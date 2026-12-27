# SubStudio AI — Architecture

> The sections below describe the MVP. See [P1 architecture](p1/ARCHITECTURE.md), [data model](p1/DATA.md), [HTTP contract](p1/API.md) and [Agent tools](p1/TOOLS.md) for the target design.

See ADRs in [`adr/`](./adr/) for the non-obvious choices.

## 1. Overview

```mermaid
flowchart LR
  subgraph Browser
    UI[React SPA<br/>Cue editor · Video + CSS overlay · Style panel]
  end
  subgraph Mac["Local backend (FastAPI)"]
    API[REST /api]
    JOB[Job runner<br/>in-process thread, 1 at a time]
    FF[ffmpeg-full / ffprobe]
    FS[(data/projects/&lt;id&gt;/)]
  end
  subgraph iAI["iAI gateway (OpenAI-compatible)"]
    ASR[Asr<br/>/audio/transcriptions]
    LLM[Furen-std<br/>/chat/completions]
  end
  UI -- poll /jobs/id 1s, PUT project --> API
  UI -- Range GET video --> API
  API --> JOB
  JOB --> FF
  JOB -- ≤4 concurrent Chunks --> ASR
  JOB -- batches of 40 Cues --> LLM
  API --> FS
  JOB --> FS
```

## 2. Stack

| Layer | Choice |
|---|---|
| Frontend | React, Vite, TypeScript, Tailwind CSS with Apple HIG tokens (ADR-0019), Zustand. Traditional Chinese and English UI. Vite dev proxy → `/api`; in the container FastAPI serves the built `frontend/dist`. |
| Backend | Python 3.12 (uv), FastAPI, `openai` SDK (ASR + LLM), `pysubs2`, `opencc` (`s2twp`), pytest. |
| Media | Debian ffmpeg 7 (has libass) inside the container; locally `ffmpeg-full` (Homebrew, keg-only). Via `FFMPEG_BIN` / `FFPROBE_BIN`. Startup check for `subtitles` filter. |
| Runtime | One Docker image (`Dockerfile`, target `app`) run by `compose.yaml`: port 8000, `./data` mounted at `/data`, `.env` for the API key. Target `test` runs pytest. See ADR-0004. |
| Fonts | Noto Sans TC, Noto Serif TC bundled in repo; served to browser (`@font-face`) and passed to libass (`fontsdir`). |

## 3. Repository layout

```
SubStudio_AI/
├── backend/
│   ├── app/
│   │   ├── main.py          # FastAPI app, routes
│   │   ├── config.py        # env vars
│   │   ├── gateway.py       # only boundary to the iAI API (faked in tests)
│   │   ├── projects.py      # project folder + project.json IO
│   │   ├── jobs.py          # job runner, status, retry
│   │   ├── media.py         # ffprobe, audio extract, silencedetect, chunking, burn-in
│   │   ├── generate.py      # Generate Job step chain
│   │   ├── asr.py           # iAI transcription per Chunk, language lock, merge
│   │   ├── cues.py          # Cue shaping, snapping, hallucination filter, OpenCC
│   │   ├── translate.py     # Translation and shared ID-locked text batches
│   │   ├── polish.py        # AI Polish suggestions and review decisions
│   │   └── subtitles.py     # SRT / VTT / ASS generation
│   ├── fonts/
│   ├── tests/
│   └── pyproject.toml
├── frontend/
├── Dockerfile               # targets: app (runtime), test
├── compose.yaml
├── data/projects/           # runtime, gitignored
├── docs/
├── GLOSSARY.md
├── .env.example
└── README.md
```

## 4. Data model — `data/projects/<id>/project.json`

```jsonc
{
  "id": "p_20261208_ab12",
  "name": "lecture-01",
  "createdAt": "...", "updatedAt": "...",
  "video": {
    "file": "source.mp4", "durationSec": 1800.0,
    "width": 1920, "height": 1080, "hasAudio": true, "codec": "h264"
  },
  "sourceLang": "zh",            // locked after detection
  "targetLang": "en" | null,
  "cues": [
    {
      "id": "c_0001",            // stable, never reused
      "start": 12.34, "end": 15.80,
      "text": "今天我們要介紹深度學習。",
      "translation": "Today we will introduce deep learning." | null,
      "translationStale": false,
      "translationEdited": false  // manual edit: batch re-translate asks first
    }
  ],
  "displayMode": "original" | "translation" | "bilingual",
  "style": {
    "preset": "lecture",
    "font": "Noto Sans TC", "bold": false,
    "position": "bottom", "marginPct": 6,
    "align": "center",
    "order": "originalFirst" | "translationFirst",
    "decoration": { "type": "outline", "width": 0.3, "color": "#000000" }
               // or { "type": "box", "color": "#000000", "opacity": 0.6 }
    , "original":    { "sizePct": 5.0, "color": "#FFFFFF" },
    "translation": { "sizePct": 3.8, "color": "#FFE066" }
  },
  "polishSuggestions": { "c_0001": { "original": "helo", "text": "Hello." } },
  "lastJob": { "id": "...", "type": "generate", "status": "failed", "step": "transcribe",
               "progress": 0.25, "message": "...", "error": "..." }
}
```

Folder: `source.<ext>`, `audio.mp3`, `silences.json`, `chunks/` (raw ASR responses, for resume), `render.ass` + `render.mp4` (last Render), `tmp/`.

Size unit rule: `sizePct` = font size as % of video height. ASS uses `PlayResX/Y = video width/height`, so `Fontsize = sizePct/100 × height × k`, where `k` = `layout.lineHeightEm[font]` (1.448 Noto Sans TC, 1.437 Noto Serif TC) converts the CSS em to libass's size, which spans the font's winAscent + winDescent; the overlay uses the same `k` as CSS `line-height` so row pitch and bottom placement match libass; CSS uses `sizePct/100 × rendered video height` px. Margins and Outline `width` likewise. Ranges: `sizePct` 1–20, `marginPct` 0–40, Outline `width` 0–2, Box `opacity` 0–1, colors `#RRGGBB`.

Presets, the default style (Lecture) and the fixed layout (side margin 4 % of width, Box padding 0.4 % of height, per-font line pitch `lineHeightEm`) live in `backend/app/style.py`, served at `GET /api/styles`; the preview and the ASS export both read them from there. A saved style still named after a Preset that no longer matches it is stored as `custom`.

## 5. API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | ffmpeg/libass + API key check |
| GET | `/api/styles` | Presets, default Preset, shared layout constants |
| GET | `/api/projects` | recent list |
| POST | `/api/projects` | multipart upload → ffprobe → create |
| GET / PUT / DELETE | `/api/projects/{id}` | read / auto-save (name, cues, style, displayMode; omitted fields and omitted Cue translation flags are kept) / delete |
| GET | `/api/projects/{id}/video` | Range-capable stream |
| POST | `/api/projects/{id}/jobs` | `{type: generate\|translate\|polish\|render, ...params}` → job id |
| GET | `/api/jobs/{jobId}` | `{status, step, progress 0–1, message, error}` |
| POST | `/api/jobs/{jobId}/retry` | resume from failed step |
| POST | `/api/projects/{id}/polish/review` | `{action: accept\|revert, suggestions: {cueId: {original, text}}}` → updated Project. Submit multiple suggestions to accept them together. Returns 409 if the Project is busy or the review is stale. |
| GET | `/api/projects/{id}/export/{srt\|vtt\|ass}?mode=` | subtitle file download |
| GET | `/api/projects/{id}/render` | last rendered MP4 download (404 until a Render Job finishes) |

## 6. Pipelines

**Generate** (steps: `extract → detect_silence → chunk → transcribe → shape → [translate]`)

1. `ffmpeg` → 16 kHz mono mp3 32 kbps. No audio track → Generate disabled upstream.
2. `silencedetect` (≈ −35 dB, ≥0.3 s) → `silences.json`. All silent → 0 Cues, "No speech detected".
3. Chunks ≤25 s cut at longest silence in the last ~8 s before the limit; else energy minimum.
4. First speech Chunk with `language` unset (or user's choice) → locked `sourceLang`. Remaining Chunks ≤4 concurrent, each 3 retries w/ exponential backoff. Raw responses cached in `chunks/` (retry skips done Chunks). Progress = done/total.
5. Offset segment times by Chunk start; merge; OpenCC `s2twp` for zh.
6. Shape Cues: split long segments at punctuation (char-proportional time), enforce length/duration limits, merge too-short, snap edges to speech onset/offset (±1.5 s), drop Cues in silent regions / known hallucination phrases.
7. Optional translate.

**Translate**: batches of 40 Cues + 5 read-only context Cues each side → `Furen-std`, `response_format: json_object`, `{items:[{id,text}]}`. Validate exact ID set; retry batch once; then per-Cue for missing. Writes `translation` only.

**AI Polish** uses the same batches to suggest corrections to original text. The Job stores changed text by Cue ID in `polishSuggestions`. A review removes the selected suggestions. Accepting updates the original text and marks any existing Translation stale. Cue IDs and times remain the same.

**Render** (params `{displayMode?}`, default the saved Display Mode): backend builds ASS from `project.json` (same generator as ASS download) → `ffmpeg -vf subtitles=…:fontsdir=fonts -c:v libx264 -crf 20 -preset veryfast -pix_fmt yuv420p -c:a aac -b:a 192k -progress pipe:1`; progress = `out_time / duration`. The ASS is kept as `render.ass`; the MP4 is written as `render.part.mp4` and swapped to `render.mp4` on success. Refused with HTTP 503 when ffmpeg lacks the `subtitles` filter.

## 7. Preview ↔ export consistency

| Style property | CSS overlay | ASS |
|---|---|---|
| Font | `@font-face` bundled Noto | `Fontname` + `fontsdir` |
| Size | `sizePct × videoHeight` px | `Fontsize` at PlayRes = source |
| Outline | `-webkit-text-stroke`/`paint-order` or multi text-shadow | `BorderStyle=1`, `Outline`, `OutlineColour` |
| Box | `background: rgba()` inline span w/ padding | `BorderStyle=3`, `OutlineColour` (alpha) |
| Position / align | absolute container, `marginPct × height` | `Alignment` (numpad) + `MarginV` |
| Bilingual | two stacked spans | one Dialogue, `\N`, `{\rTranslation}` |

## 8. Configuration (`.env`)

`API_KEY`, `API_BASE_URL=https://www.iai.nkust.edu.tw/aihub/v1`, `ASR_MODEL=Asr`, `LLM_MODEL=Furen-std`, `FFMPEG_BIN`, `FFPROBE_BIN`, `DATA_DIR=./data`.
