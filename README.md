# SubStudio AI

SubStudio AI is a local subtitle studio for video creators, teachers, and students who need editable captions and bilingual video exports.

## Demo video

[Download the 64-second English demo (MP4)](https://raw.githubusercontent.com/chun040819/SubStudio_AI/main/docs/demo.mp4). SubStudio generated and burned in the English narration captions. The demo opens with the original Mandarin interview audio and uses a synthetic macOS voice for the English narration.

## Screenshots

All interface controls use [Liquid Glass UI](https://liquidglass.onemorethink.dev) (WebGL2 glass buttons, tabs, selects, sliders, checkboxes, dialogs and accordions; see [ADR 0005](docs/adr/0005-use-liquid-glass-for-interface-controls.md)). The first three screenshots were taken from the Docker image with the public-domain demo clip and no API key.

**Projects.** Import a video or reopen a saved Project.

![Home screen with the upload area and a saved Project](images/home.png)

**Generate.** Choose the speech language from a glass select that opens inside the dialog.

![The Regenerate ASR dialog with the source-language glass select open](images/generate.png)

**Edit.** Edit Cues and timing beside the preview, and style captions with glass tabs, sliders and checkboxes.

![Cue editor, preview, timeline and subtitle style controls](images/bilingual-editor.png)

**Compare.** A custom Box style with English on top, shown in the browser preview on the left and the rendered MP4 on the right.

![Custom bilingual style in the preview and rendered MP4 at the same timestamp](images/preview-vs-export.png)

## 1. The problem and who it is for

Captioning a lecture or short video by hand means transcribing, aligning text to speech, and switching tools to translate and style the result. SubStudio combines those steps in one workspace. The project targets a 45-second bilingual portrait export in under three minutes and transcription of a 30-minute lecture in under 15 minutes.

## 2. What it does

- Imports MP4, MOV, and WebM videos with audio. Default limits are 2 GB and two hours.
- Generates timed Cues, normalizes Chinese to Taiwan Traditional Chinese, and optionally translates in context.
- Lets users edit text and timing, review AI Polish suggestions, and style captions over a live preview.
- Saves Projects locally and exports SRT, WebVTT, ASS, and an MP4 with the selected captions burned in.

## 3. How it works

![System architecture from browser and local Project storage through the iAI gateway to captioned export](images/architecture.png)

FastAPI stores each Project on disk and runs one background Job at a time. FFmpeg extracts the audio and detects pauses, and the backend sends short Chunks to the school gateway. It offsets the returned segments, shapes them into readable Cues, and requests translations by Cue ID. The browser and the ASS exporter share style settings and bundled font files.

| Area | Technology |
| --- | --- |
| Backend | Python 3.12, FastAPI, uv |
| Speech recognition | NKUST iAI `Asr` (Whisper large-v3-turbo), via the OpenAI-compatible API |
| Translation and AI Polish | NKUST iAI `Furen-std`, with structured responses keyed by Cue ID |
| Interface | TypeScript, React, Vite, Zustand, Tailwind CSS, Liquid Glass UI (UI SDK) |
| Media and text | FFmpeg, ffprobe, libass, OpenCC `s2twp`, Noto Sans TC and Noto Serif TC |
| Runtime | Single-user local app, packaged as one Docker container with an optional macOS development setup |

The hardest part was aligning long recordings using an ASR service that returns segment timestamps. SubStudio sends Chunks of at most 25 seconds, cutting at a pause or at a low-energy point when needed. The backend adds the Chunk offsets and snaps nearby segment boundaries to pauses. Timing inside a long segment uses the relative length of the surrounding text, so editors can adjust individual Cues when speech speed changes.

## 4. Results

- **Portrait workflow.** A 45-second Mandarin interview excerpt produced 15 Chinese Cues and 15 English translations. Upload, generation, two Cue edits, and the bilingual render took about 76 seconds. Export kept the 540 × 960 frame. The initial comparison found Chinese line clipping. The corrected render wraps the full text, with different line breaks possible at larger sizes.
- **Long video.** A 30-minute keynote produced 829 Cues and an SRT in about 25 seconds of Job time. Four of five timing samples met their thresholds. [See the timings and parameter comparison](docs/ACCEPTANCE.md).
- **Style preview.** Position, size, color, decoration, and bilingual row order changed immediately. The custom style comparison above shows matching placement, row order, color, and wrapping, with small differences in Box spacing.
- **Failure handling and tests.** The Docker backend suite passed all 140 tests at MVP time; the current suite is 600 tests (see release verification), including failure handling, retry, and real ffmpeg renders. The TypeScript build passed, including inside the Docker image build. Pyright passes with 0 errors; see [release verification](docs/RELEASE.md). Frontend lint reports warnings but no errors. Manual checks also exercised corrupt, silent, and no-audio uploads, invalid gateway credentials, and an unreachable gateway.

### Known limitations

- ASR locks one main language per Project. The model may translate speech in another language into that language.
- The gateway returns segment timestamps. Word-level timing and natural translation alignment inside long segments can require manual edits.
- CSS and libass render separately. Line breaks and spacing may differ. Unicode wrapping in burned-in ASS requires an ffmpeg/libass build that supports it.
- AI features require a school iAI account and send speech Chunks or Cue text to the gateway. Japanese and Korean translation quality has not been verified.
- One local user and one active Job are supported. Set `MAX_UPLOAD_BYTES` and `MAX_DURATION_SEC` in `.env` to change the import limits.

More precise timing inside long speech segments and closer preview/export wrapping would improve the editing workflow.

## 5. How to run it

### Docker

Install [Docker with Compose](https://docs.docker.com/compose/install/). Run the following from the repository root.

```bash
cp .env.example .env
# Edit .env and set API_KEY to your NKUST iAI key.
docker compose up -d --build
```

Docker publishes the app on localhost. Open <http://localhost:8000>. The startup health banner reports gateway and burn-in availability. Projects are stored in `./data`. Stop the app with `docker compose down`.

### macOS with hot reload

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), Node.js 22.12+ with npm, and the Homebrew ffmpeg build with libass. Create and configure the root `.env` as above.

```bash
brew install ffmpeg-full
# Put the printed bin paths in FFMPEG_BIN and FFPROBE_BIN in .env.
brew --prefix ffmpeg-full
```

Append `/bin/ffmpeg` and `/bin/ffprobe` to that prefix for the two settings. Then start each process in its own terminal from the repository root.

```bash
cd backend && uv sync --locked && uv run --locked uvicorn app.main:app --reload
```

```bash
cd frontend && npm ci && npm run dev
```

Open <http://localhost:5173>. The package manifests and lockfiles are under [backend](backend/) and [frontend](frontend/). Keep `.env` local. The checked-in [example](.env.example) lists the required settings.

### Repeat the checks

```bash
docker compose --profile test run --rm --build test
(cd backend && uv run --locked pyright)
(cd frontend && npm ci && npm run build && npm run lint)
```

The latest recorded results, versions, failures, and unsupported checks are in [P1 release verification](docs/RELEASE.md). There is no browser E2E command yet.

## 6. AI tools used

**Models at runtime** (NKUST iAI gateway, OpenAI-compatible; configured in `.env.example`): `Asr` (Whisper large-v3-turbo) for speech recognition, `Furen-std` for translation and AI Polish, and `Nkust` for vision, semantic and planning tasks.

**Development tools:** Claude Code (Claude Sonnet 5.5), Caveman Code and Codex assisted with implementation, testing, the Liquid Glass UI migration and submission preparation. Claude Code also checked the browser flows with a headless Chrome script. The demo uses macOS Samantha for synthetic English narration.

## 7. References and credits

- [Liquid Glass UI](https://github.com/bilalgursen/liquid-glass) (MIT) and [UI SDK](https://www.npmjs.com/package/@ui-sdk/react) provide the interface controls.
- [Course term project guide](https://github.com/dr-chenglung/term-project-guide), [Whisper paper](https://arxiv.org/abs/2212.04356), and [NKUST iAI gateway](https://www.iai.nkust.edu.tw/aihub/).
- [FFmpeg filters](https://ffmpeg.org/ffmpeg-filters.html#subtitles), [libass](https://github.com/libass/libass), and [OpenCC](https://github.com/BYVoid/OpenCC).
- Noto Sans TC and Noto Serif TC ship under the [SIL Open Font License](backend/fonts/OFL.txt).
- The interview footage in the demo and screenshots is excerpted, padded to portrait, and captioned from [Voice of America's Mandarin interview with Ma Ying-jeou](https://commons.wikimedia.org/wiki/File:%E9%A6%AC%E8%8B%B1%E4%B9%9D%E8%A9%95%E7%BE%8E%E5%8F%B0%E9%97%9C%E4%BF%8240%E5%B9%B4.webm), marked public domain in the United States.
- The long-video source is [Sumana Harihareswara and Jen Baek's WikiConference USA keynote recording](https://commons.wikimedia.org/wiki/File:Sumana-Harihareswara-wikicon-2014-keynote.webm). Its [English captions](https://commons.wikimedia.org/wiki/TimedText:Sumana-Harihareswara-wikicon-2014-keynote.webm.en.srt) provided reference timestamps.
