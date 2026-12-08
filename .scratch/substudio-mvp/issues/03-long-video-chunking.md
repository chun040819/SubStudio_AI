# 03: Long-video Chunking

**What to build:** A 30-minute video transcribes reliably with steadily advancing progress, because audio is split into ≤25 s Chunks cut at silence (ADR-0003). Language is detected on the first speech Chunk and locked. Cue edges snap to real speech onset/offset. Finished Chunks are cached so a retry does not redo them. Spec stories 17, 20–21, 28, 32.

**Blocked by:** #02

**Status:** ready-for-agent

- [ ] Silence detection pass stored with the Project
- [ ] Chunk planner: ≤ ~25 s, cut at longest silence in the final ~8 s before the limit, else energy minimum; no overlap
- [ ] ≤4 concurrent ASR requests; 3 retries with exponential backoff per Chunk
- [ ] Per-Chunk response cache; retry skips cached Chunks
- [ ] Auto language: detect on first speech Chunk, lock for remaining Chunks, store as Project `sourceLang`
- [ ] Segment times offset by Chunk start and merged in order
- [ ] Cue start/end snapped to nearest speech onset/offset within ±1.5 s
- [ ] Progress = Chunks done / total
- [ ] Tests (fake ASR, real ffmpeg): Chunk boundaries fall in silences and never exceed limit; merged times correct across Chunks; language lock sends the detected language to later Chunks; retry after induced failure only re-requests failed Chunks
