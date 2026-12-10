# 10: Failure handling sweep (scenario D)

**What to build:** Every expected failure produces an understandable message and no crash, and failed Jobs resume from the failed step. Spec stories 3–5, 10, 30–32.

**Blocked by:** #03

**Status:** resolved

- [x] Upload > 2 GB or > 2 h refused with stated limits; upload progress shown
- [x] No-audio video: Generate disabled with reason; manual Cues still possible
- [x] Silent video: Job completes with 0 Cues and "No speech detected"
- [x] Wrong API key, network failure, gateway 5xx: Job fails with a human-readable error naming the cause
- [x] Retry resumes from failed step (cached Chunks skipped, finished steps not re-run)
- [x] Tests (fake gateway + fixtures) for each case above

The browser checks size and readable duration before uploading; ffprobe enforces the duration limit for every upload accepted by the server. Retry (`POST /api/jobs/{jobId}/retry`) keeps the same Job ID and original parameters. Verified upload progress, no-audio manual Cue editing, silent completion, and Retry in Chromium against a local backend with a fake gateway.

The full backend suite passed in Docker with `docker compose --profile test run --rm --build test`. All 134 tests passed in 47.25 seconds with zero skips, including the five render tests that require libass.
