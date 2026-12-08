---
status: accepted
---

# Use the school iAI ASR API instead of local Whisper

Transcription calls the school's OpenAI-compatible endpoint (`POST /aihub/v1/audio/transcriptions`, model `Asr`) rather than running Whisper locally, even though the dev Mac (M2 Pro) could run `mlx-whisper`. Chosen to keep the app light and use course-provided infrastructure. Verified 2026-12-08: `verbose_json` returns segment-level timestamps, which is sufficient; no local fallback engine is built.

## Consequences

- No word timestamps (`words: null`, `timestamp_granularities` ignored) — Cue splitting inside a segment is char-proportional.
- Only `text` / `json` / `verbose_json` formats; no server-side SRT/VTT.
- Output may be Simplified or Traditional Chinese — always normalise with OpenCC.
- The server's own long-form handling is unreliable (see ADR-0003), so the client must Chunk audio itself.
