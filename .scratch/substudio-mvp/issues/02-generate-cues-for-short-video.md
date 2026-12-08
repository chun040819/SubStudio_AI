# 02: Generate Cues for a short video (first tracer bullet)

**What to build:** From the workspace the user clicks Generate, picks a source language (Auto/zh/en/ja/ko), and watches a step label and progress bar while a Job runs. When it finishes, Cues appear in the left list (read-only for now) and play as a CSS overlay on the video with a default style. Chinese output is always Taiwan Traditional. Whole audio is sent as a single Chunk here; long-video Chunking comes in ticket 03. Spec stories 16, 19, 22–24.

**Blocked by:** #01

**Status:** ready-for-agent

- [ ] Job runner: in-process thread, one Job at a time, ordered named steps, status/step/progress/message/error persisted with the Project
- [ ] Job polling endpoint; frontend polls every 1 s, shows step + progress over the preview; video still playable; Cue list locked during a Job
- [ ] Generate step chain: extract audio (16 kHz mono mp3 32 kbps) → transcribe → shape → save Cues
- [ ] AI gateway client calls iAI `/audio/transcriptions` with `verbose_json`; language passed when chosen
- [ ] Basic Cue shaping: segments → Cues with stable IDs, OpenCC `s2twp` for zh
- [ ] Cue list shows start/end/text; CSS overlay shows the active Cue
- [ ] Generate disabled with reason when the Project has no audio track
- [ ] Tests (fake ASR): Simplified input becomes Traditional; Cues have increasing times and unique IDs; Job reaches `done` with progress 1
