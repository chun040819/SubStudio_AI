# Spec: SubStudio AI MVP

Status: ready-for-agent

Vocabulary per `GLOSSARY.md`. Respects ADR-0001 (CSS overlay preview + ASS/libass export), ADR-0002 (iAI ASR API, no local Whisper), ADR-0003 (≤25 s silence-cut Chunks). Background: `docs/PRD.md`, `docs/ARCHITECTURE.md`, `docs/PLAN.md`, `docs/decisions-log.md`.

## Problem Statement

Video creators, teachers and students spend hours hand-transcribing speech, aligning subtitle timing, translating, and styling captions — often across several tools (a transcriber, a subtitle editor, a translator, a video editor). Long videos make this worse: generic transcription tools either reject long files or return a transcript without usable timing. Bilingual subtitles double the work, and what the creator sees while styling rarely matches the final burned-in video.

## Solution

A local, single-user web app. The user drops in a video and gets a Project. One click generates timed, Traditional-Chinese-normalised Cues from the speech (any length, via the school iAI ASR API), optionally with a context-aware Translation from the school LLM. The user reviews and fixes Cues in an editor beside a live video preview, picks a Display Mode (Original / Translation / Bilingual), styles the subtitles from a Preset, and exports SRT / VTT / ASS files or an MP4 with the subtitles burned in — styled the same way the preview showed. Projects auto-save and can be reopened later.

## User Stories

### Projects and import

1. As a creator, I want to drag a video file onto the app, so that I can start a Project without navigating dialogs.
2. As a creator, I want MP4, MOV and WebM accepted, so that I can use footage straight from my phone or recorder.
3. As a creator, I want an unreadable or corrupt file rejected with a clear reason, so that I know the problem is the file, not the app.
4. As a creator, I want files over 2 GB or 2 hours refused up front with the limit stated, so that I don't wait for an upload that will fail.
5. As a creator, I want to see upload progress, so that I know a large file is still transferring.
6. As a creator, I want the video's duration, resolution and aspect ratio detected automatically, so that I don't have to enter them.
7. As a short-form creator, I want portrait videos previewed in portrait without cropping, so that I see the real frame.
8. As a long-form creator, I want landscape videos previewed correctly, so that the preview reflects my output.
9. As a creator, I want to play the video immediately after upload, so that I can confirm I picked the right file.
10. As a creator, I want a video with no audio track to still open, with Generate disabled and the reason shown, so that I can still add Cues manually.
11. As a returning user, I want a home screen listing recent Projects, so that I can resume earlier work.
12. As a returning user, I want to delete a Project, so that I can free disk space.
13. As a creator, I want to rename a Project, so that exported files get a meaningful name.
14. As a creator, I want every edit auto-saved within about a second, so that I never lose work.
15. As a creator, I want a saved/saving indicator, so that I trust my edits are persisted.

### Generating Cues (ASR)

16. As a creator, I want a Generate dialog where I choose the source language (Auto, zh, en, ja, ko), so that recognition uses the right language.
17. As a creator, I want "Auto" to detect the language once and keep it for the whole video, so that parts of the video don't flip language.
18. As a creator, I want to optionally choose a translation target in the same dialog, so that one click produces both Cues and Translations.
19. As a creator, I want to see which step is running (extracting audio, detecting silence, transcribing, shaping, translating) and a progress bar, so that I know the app is working.
20. As a long-form creator, I want progress to move steadily through a 30-minute video, so that I can estimate remaining time.
21. As a long-form creator, I want a 30-minute video transcribed in under 15 minutes, so that the tool is faster than doing it myself.
22. As a creator, I want to keep watching the video while a Job runs, so that I'm not blocked.
23. As a creator, I want the Cue editor locked during a Job, so that my edits don't collide with generated data.
24. As a Chinese-speaking creator, I want Chinese output always in Taiwan Traditional Chinese, so that I don't have to convert it.
25. As a viewer of my video, I want each Cue short enough to read (≤16 Chinese characters or ≤42 Latin characters per line), so that captions are comfortable to follow.
26. As a viewer, I want each Cue on screen 1–7 seconds, so that captions neither flash nor linger.
27. As a creator, I want long sentences split at punctuation, so that breaks feel natural.
28. As a creator, I want Cues to start when speech starts after a pause (within about half a second), so that captions feel in sync.
29. As a creator, I want no phantom Cues (e.g. "thanks for watching") during silence, so that I don't have to delete hallucinations.
30. As a creator, I want a silent video to finish with zero Cues and a "No speech detected" message, so that I understand why nothing appeared.
31. As a creator, I want a failed Job to show a clear error (bad API key, network down, service error), so that I know what to fix.
32. As a creator, I want to retry a failed Job and have it resume from the failed step without redoing finished Chunks, so that a transient failure doesn't cost me the whole run.
33. As a creator, I want regenerating Cues to ask for confirmation first, so that I don't accidentally overwrite my edits.

### Translation

34. As a bilingual creator, I want to translate existing Cues later via a Translate button, so that I can decide on translation after reviewing.
35. As a bilingual creator, I want zh-TW ↔ en translation that reads naturally in context, so that sentences split across Cues still make sense.
36. As a bilingual creator, I want every Translation attached to its Cue with the same timing, so that original and translation never drift apart.
37. As a bilingual creator, I want the number of Cues unchanged after translating, so that nothing goes missing.
38. As a creator, I want ja and ko available as targets, so that I can try other languages (unverified quality accepted).
39. As a creator, I want a Cue whose original text I edit after translation flagged as Stale Translation, so that I know its Translation may be wrong.
40. As a creator, I want to re-translate a single Cue, so that I can fix a Stale Translation without redoing everything.
41. As a creator, I want my manual Translation edits protected from batch re-translation unless I confirm, so that my fixes aren't silently lost.
42. As a creator, I want translation progress shown, so that I know how long it will take on a long video.

### Editing Cues

43. As a creator, I want to see all Cues in a scrollable list with start/end time, original and Translation, so that I can review everything.
44. As a creator, I want to edit a Cue's original text inline, so that I can fix recognition errors.
45. As a creator, I want to edit a Cue's Translation inline, so that I can polish wording.
46. As a creator, I want to type exact start and end times, so that I can fine-tune timing.
47. As a creator, I want "set start/end to current time" buttons, so that I can time Cues by ear while playing.
48. As a creator, I want start-after-end and overlapping times rejected or flagged, so that I don't create invalid Cues.
49. As a creator, I want to add a Cue at the current playhead, so that I can caption speech the ASR missed.
50. As a creator, I want to delete a Cue, so that I can remove junk.
51. As a creator, I want clicking a Cue to seek the video there, so that I can check it quickly.
52. As a creator, I want the currently playing Cue highlighted and scrolled into view, so that I can follow along.
53. As a creator, I want edits to show in the preview immediately, so that I see the result without re-rendering.
54. As a creator, I want space to toggle play/pause outside text fields, so that reviewing is fast.

### Display Mode and styling

55. As a creator, I want to switch between Original, Translation and Bilingual Display Modes, so that I can choose what viewers see.
56. As a creator, I want switching Display Mode to never regenerate text, so that switching is instant and safe.
57. As a creator, I want three Presets (Short-form, Lecture, Cinema), so that I get a good look in one click.
58. As a creator, I want to choose between bundled fonts, so that the preview and export use the same font.
59. As a creator, I want to set font size per row (original vs Translation), so that the secondary language can be smaller.
60. As a creator, I want to set text color per row, so that the two languages are distinguishable.
61. As a creator, I want bold on/off, so that captions stand out on busy footage.
62. As a creator, I want either an Outline (width, color) or a Box (color, opacity), so that text stays legible on any background.
63. As a creator, I want to place subtitles top, middle or bottom with a margin, so that they don't cover important content.
64. As a creator, I want left, center or right alignment, so that I can match my layout.
65. As a bilingual creator, I want to choose whether the original or the Translation sits on top, so that I control reading order.
66. As a creator, I want every style change reflected in the preview instantly, so that I can iterate quickly.
67. As a creator, I want font sizes relative to video height, so that the look is the same for portrait and landscape and at any preview size.

### Export

68. As a creator, I want to download an SRT file, so that I can upload captions to YouTube or other platforms.
69. As a web developer, I want to download a VTT file, so that I can use it with HTML5 video.
70. As a creator, I want to download an ASS file carrying my Subtitle Style, so that styled subtitles work in other players.
71. As a bilingual creator, I want subtitle files to follow the Display Mode (Bilingual = two lines per Cue in my chosen order), so that the files match what I designed.
72. As a creator, I want exported filenames to include the Project name and language, so that files are easy to organise.
73. As a creator, I want to export an MP4 with subtitles burned in, so that I can post it directly without a video editor.
74. As a creator, I want the burned-in MP4 to keep the original resolution and aspect ratio, so that quality isn't lost.
75. As a creator, I want the burned-in subtitles to look like the preview (same font, size, position, colors, Outline/Box), so that there are no surprises.
76. As a creator, I want render progress shown, so that I know how long export takes.
77. As a creator, I want a clear message if the installed ffmpeg can't burn subtitles, so that I know what to install.

### AI Polish (should, after MVP)

78. As a creator, I want to trigger AI Polish on my Cues, so that obvious recognition typos, punctuation and filler words get cleaned up.
79. As a creator, I want AI Polish shown as a per-Cue diff I accept or revert, so that the AI never changes meaning without my approval.
80. As a creator, I want AI Polish to never change Cue timing or count, so that sync is preserved.

### Optional editor features (if time)

81. As a creator, I want to split a Cue at the playhead, so that I can fix overlong Cues.
82. As a creator, I want to merge a Cue with the next, so that I can fix over-split sentences.
83. As a creator, I want undo/redo, so that I can recover from mistakes.
84. As a creator, I want a read-only timeline showing Cue positions that I can click to seek, so that I can see coverage at a glance.

### Developer / grader

85. As the developer, I want all secrets in a backend `.env` with a committed `.env.example`, so that keys never reach the browser or the repo.
86. As the developer, I want a health check that reports ffmpeg/libass and API key status, so that setup problems surface at startup.
87. As a grader, I want the app to run locally with documented `uv` and `npm` steps, so that I can reproduce the demo.

## Implementation Decisions

- **Runtime**: local only — React SPA + FastAPI backend on the developer's Mac, talking over localhost. No Docker, no remote deploy, single user, no auth.
- **Frontend**: React + Vite + TypeScript, Tailwind + shadcn/ui, Zustand store. English UI, no i18n. Single workspace: top bar (Project name, Generate, Translate, Export, save indicator), left Cue list, center player + CSS overlay, right panel (Display Mode, Preset, style controls). Home screen = recent Projects + drop zone.
- **Backend modules** (deep modules, small interfaces):
  - *Projects*: create from upload (ffprobe validation), list, read, save (cues/style/displayMode/name), delete. One folder per Project holding the source video, extracted audio, silence map, cached Chunk responses, exports, temp files.
  - *Jobs*: in-process background thread, one Job at a time; types `generate`, `translate`, `polish`, `render`. Each Job is an ordered list of named steps; status/step/progress/message/error persisted with the Project so a failed Job can resume from its failed step.
  - *Media*: probe, extract audio (16 kHz mono mp3 32 kbps), silence detection, Chunk planning, burn-in render with progress.
  - *ASR*: transcribe Chunks via the iAI gateway; language lock on first speech Chunk; ≤4 concurrent requests; 3 retries with exponential backoff; per-Chunk response cache; offset + merge.
  - *Cue shaping*: pure function from merged ASR segments + silence map + language → Cues. Rules: zh ≤16 chars, en ≤42 chars per line; 1–7 s; split at punctuation with char-proportional timing (no word timestamps exist); merge too-short; snap edges to speech onset/offset within ±1.5 s; drop Cues inside silent regions and known hallucination phrases; zh normalised with OpenCC `s2twp`.
  - *Translation*: batches of 40 Cues with 5 read-only context Cues each side; JSON `{items:[{id,text}]}` request/response with `response_format: json_object`; validate exact ID set; retry batch once, then per-Cue for missing IDs; writes Translation only. AI Polish reuses the same ID-locked batch mechanism, returning suggestions instead of writing directly.
  - *Subtitles*: generate SRT, VTT, ASS from Cues + Display Mode + Subtitle Style. The ASS used for burn-in is identical to the downloadable ASS.
  - *AI gateway client*: the single boundary to the iAI API (ASR + LLM), injected as a dependency so tests can substitute a fake.
- **iAI API facts (probed)**: OpenAI-compatible LiteLLM proxy. ASR model `Asr` returns `verbose_json` segments, no word timestamps, only `text|json|verbose_json`; unreliable on long files (ADR-0003); output may be Simplified or Traditional; forcing a language translates other-language speech into it. LLM `Furen-std` returns valid JSON quickly; `Nkust` is a slow reasoning model — not used.
- **Chunk planning** (ADR-0003): Chunks ≤ ~25 s, cut at the longest silence in the final ~8 s before the limit, else at the energy minimum; no overlap.
- **Config**: `API_KEY`, `API_BASE_URL`, `ASR_MODEL=Asr`, `LLM_MODEL=Furen-std`, `FFMPEG_BIN`, `FFPROBE_BIN`, `DATA_DIR`. ffmpeg must be `ffmpeg-full` (libass); health check verifies the `subtitles` filter.
- **Project document schema** (persisted JSON; shape decided during design):

  ```ts
  type Cue = { id: string; start: number; end: number; text: string;
               translation: string | null; translationStale: boolean; translationEdited: boolean };
  type DisplayMode = "original" | "translation" | "bilingual";
  type SubtitleStyle = {
    preset: "shortform" | "lecture" | "cinema" | "custom";
    font: "Noto Sans TC" | "Noto Serif TC"; bold: boolean;
    position: "top" | "middle" | "bottom"; marginPct: number;
    align: "left" | "center" | "right";
    order: "originalFirst" | "translationFirst";
    decoration: { type: "outline"; width: number; color: string }
              | { type: "box"; color: string; opacity: number };
    original: { sizePct: number; color: string };     // sizePct = % of video height
    translation: { sizePct: number; color: string };
  };
  ```
  Cue IDs are stable and never reused. Project also stores video metadata, locked `sourceLang`, `targetLang`, and the last Job state.
- **HTTP API contract**: health; list/create(upload)/read/save/delete Projects; Range-capable video stream; start Job `{type, params}` → job id; poll Job `{status, step, progress 0–1, message, error}`; retry Job; download SRT/VTT/ASS for a Display Mode; download rendered MP4. Frontend polls every 1 s; auto-save debounced 1 s.
- **Preview ↔ export consistency** (ADR-0001): CSS overlay and ASS share one unit system — sizes and margins as % of video height, ASS `PlayResX/Y` = source resolution — and the same bundled Noto fonts (browser `@font-face`, libass `fontsdir`). Outline and Box are mutually exclusive because ASS `BorderStyle=3` reuses OutlineColour as the box color. Bilingual ASS = one Dialogue per Cue with two named styles switched via `\N{\r…}`.
- **Render**: libx264 `crf 20 preset veryfast yuv420p`, AAC 192k, source resolution; progress from ffmpeg `-progress` `out_time / duration`; content follows current Display Mode.
- **Limits**: upload ≤2 GB, ≤2 h; one Job at a time.

## Testing Decisions

- **Good tests** exercise external behavior through a public interface — HTTP responses, Project documents, exported files — and never assert on internal function calls, private helpers or intermediate data structures. A refactor that keeps behavior must not break tests.
- **Primary seam: the backend HTTP API**, driven with FastAPI's test client. Upload, generate, poll, save, translate, export and render are all verified through it, including Cue shaping outcomes, Chunk offset merging, translation ID locking, Stale Translation behavior, ASS/SRT/VTT content, and every scenario-D failure (invalid file, no audio, silence, bad key, network failure, retry-resume).
- **The only substitution: the AI gateway client**, replaced by a fake via dependency override. Fake ASR returns scripted `verbose_json` per Chunk (Simplified text, long merged segments, empty results, hallucination text in silence, errors/timeouts). Fake LLM returns scripted JSON (correct, missing IDs, extra IDs, malformed, errors).
- **ffmpeg is real**, not mocked. Fixture media is generated at test time (ffmpeg `lavfi` tones/silence, macOS `say` speech, a video without audio, a truncated/corrupt file, portrait and landscape). Render tests assert the output is a valid MP4 with the source resolution and duration via ffprobe — no pixel comparison.
- **One exception: Cue shaping** gets an additional table-driven test suite against its public function, because its edge cases (punctuation splits, length/duration limits, merging, snapping, hallucination filtering, OpenCC) are too numerous to enumerate economically through the API.
- **No frontend automated tests**; scenarios A–D in `docs/PRD.md` are verified manually before submission, with results recorded in the README.
- **Prior art**: none — greenfield repo. These tests establish the patterns.

## Out of Scope

Drag/zoom timeline, multi-track editing, video cutting; word-level highlighting, speaker diarization, animated captions; mixed-language (code-switching) videos; arbitrary system fonts; pixel-identical preview (JASSUB) unless CSS drift proves unacceptable; preview proxy transcoding (optional only); accounts, collaboration, cloud storage, payments; real-time/streaming captions; model training or fine-tuning; agents, RAG, vector DBs; Docker, remote deployment, distributed job queues; frontend automated tests; non-macOS setup guarantees.

## Further Notes

- Deadline 2027-01-03 23:59. Milestones in `docs/PLAN.md`: M1 transcription end-to-end, M2 translation/style/render, M3 hardening + AI Polish + optional editor features, M4 README/diagram/screenshots/demo/public repo.
- Acceptance: A ≤3 min end-to-end for a 45 s portrait clip; B 30 min transcribed ≤15 min, Cue start after a pause ≤0.5 s off, proportional splits ≤1 s off; C preview vs export visually consistent; D no crashes, retry works.
- Known limitations to report: single main language per Project; ±1 s timing within long segments; near- not pixel-identical rendering; requires school iAI access and `ffmpeg-full`.
- The demo video should be subtitled with SubStudio itself.
