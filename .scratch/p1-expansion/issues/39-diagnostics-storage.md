# 39: Inspect diagnostics and reclaim storage

**What to build:** Inspect component health, recent Job failures, usage and reclaimable storage without exposing sensitive content.

**Blocked by:** 08 Isolate background work by draft; 09 Control AI disclosures and inspect usage; 13 Reuse valid analysis after local edits; 17 Browse time-linked key frames

**Status:** ready-for-agent

**Spec and tests:** Q61–64 T5 T12

- [ ] Report provider capabilities, FFmpeg, libass, VAD, alignment, schema version and storage. Redact credentials, prompts, transcript and media from log exports.
- [ ] Offer cleanup preview, manual cleanup and automatic expiry for unreferenced stale proxies after 7 days and invalid caches after 30 days.
- [ ] Test age boundaries and protected references from history, drafts, ASR Runs, evidence and checkpoints. Reopen and verify recovery after cleanup.
