# Add optional forced alignment alongside iAI ASR

Keep the segment-level provider from [ADR 0002](0002-iai-asr-api-over-local-whisper.md) and add an optional aligner for word timing. The extra inference cost buys timed emphasis and precise edits without replacing transcription. When alignment is missing or unreliable, use static emphasis, disable fine filler cuts and require review for ambiguous Cue boundaries.
