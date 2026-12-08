# 03: Long-video Chunking

**What to build:** A 30-minute video transcribes reliably with steadily advancing progress, because audio is split into ≤25 s Chunks cut at silence (ADR-0003). Language is detected on the first speech Chunk and locked. Cue edges snap to real speech onset/offset. Finished Chunks are cached so a retry does not redo them. Spec stories 17, 20–21, 28, 32.

**Blocked by:** #02

**Status:** ready-for-agent

- [x] Silence detection pass stored with the Project
- [x] Chunk planner: ≤ ~25 s, cut at longest silence in the final ~8 s before the limit, else energy minimum; no overlap
- [x] ≤4 concurrent ASR requests; 3 retries with exponential backoff per Chunk
- [x] Per-Chunk response cache; retry skips cached Chunks
- [x] Auto language: detect on first speech Chunk, lock for remaining Chunks, store as Project `sourceLang`
- [x] Segment times offset by Chunk start and merged in order
- [x] Cue start/end snapped to nearest speech onset/offset within ±1.5 s
- [x] Progress = Chunks done / total
- [x] Tests (fake ASR, real ffmpeg): Chunk boundaries fall in silences and never exceed limit; merged times correct across Chunks; language lock sends the detected language to later Chunks; retry after induced failure only re-requests failed Chunks
