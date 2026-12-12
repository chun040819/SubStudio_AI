# P1 test plan and release checklist

These are required future checks. Use temporary Project roots, controlled time, fake provider responses and generated media for automated tests. Keep live capability checks separate and consented. Record test command, environment, pass/fail, skipped dependencies and output artifacts. Never treat a mock as proof of school API support.

## Automated suites

| Suite | Fixture and assertions |
|---|---|
| T1 Persistence | Import two Projects, interrupt one migration and reopen twice. Compare IDs, text, flags and assets. Undo and redo a compound edit through two restarts. Fail between history and revision writes and verify complete rollback |
| T2 ASR provenance | Missing raw responses, repeated ASR with changed boundaries, protected edits and ambiguous matches. Verify no external migration request, no invented confidence, no silent replacement and exact grouped undo |
| T3 Concurrency | Hold A on r10 while B commits r11. Interrupt after a saved batch. Resume, compare input digest and exclusions. Reject stale confirmation and replay duplicate commit keys without a second operation |
| T4 Timing | For generated sorted intervals verify inverse mapping on retained times, no destination for removed times and total duration conservation. Include empty cuts, adjacent ranges, exact joins, invalid full removal, partial words and translated Cues |
| T5 Providers | Reject unauthorized image transfer before network access. Test malformed model responses, timeout, 429, 5xx, credential errors, no automatic failover, two total retries maximum and no publication after cancellation. Large usage counters and missing point rates must not block a valid call |
| T6 Correction | Duplicate slides, changing scenes, glossary CSV/JSON round trips, LoRA versus Laura, wrong OCR and absent visual context. Verify source links, no double counting, reject memory, batch filter, protected ranges and candidate-level undo |
| T7 Semantics | Mixed Traditional Chinese, English, emoji, combining marks and repeated terms. Compare exact text before/after segmentation. Exercise six roles, four densities, bilingual reordering and property locks. Spy on gateway to prove zero model calls for restyling |
| T8 Rendering | Exercise 15 Preset/style combinations, five animation choices and missing alignment. Compare decoded frames around emphasis start, peak and end against precise preview with the same fonts. Verify timing to within one output frame, line placement, color and no clipping. Document CSS differences |
| T9 Agent | Selected range then “改成紅色” then Undo. Switch drafts and clear chat. Validate scope, ambiguity prompt, loop limits, failed tool status, partial compensation and policy parity for native/JSON. Attempt instructions embedded in OCR and cross-Project references. Assert zero unauthorized operations |
| T10 Cuts | Test thresholds just below, equal and above each preset. Include noisy audio, protected edges, repeated fillers, meaningful 那個 and absent alignment. Compare manual and Agent EDL, validate 10 ms fades, loop near ends and verify no accumulated drift across multiple cuts |
| T11 Exports | Verify confirmation digest, stale rejection, output naming, source protection, SRT/VTT/ASS warnings and MP4 duration, audio, resolution and synchronization. Confirm a failed render does not replace a prior completed export |
| T12 Operations | Probe media at and above configured limits, missing audio, invalid paths, symlinks, disk full and unreadable database. Age caches around 7/30-day boundaries. Check cleanup dry run and recovery. Inspect sanitized logs. Confirm playback and editing remain usable while inference stalls |

Add API integration tests to backend/tests using existing gateway doubles. Add browser automation for stateful UI flows, keyboard navigation, both interface languages, multi-select, stale banners, disabled actions, playback and export. A browser E2E command is a future deliverable. Keep the current MVP suite passing or document replacements for explicitly changed behavior such as restart status and commit preconditions.

## Four end-to-end demonstrations

Use one short authorized bilingual lecture containing a LoRA slide, a spoken term, an important number, a pause over two seconds and a slide-only term. For deterministic regression inject the misrecognition as a labeled fixture. Live demos must identify any fixture used.

1. **Correction**. Start with 蘿拉微調, inspect the matching frame and replay audio. Accept LoRA, undo and reapply. Original ASR remains retrievable.
2. **Semantics**. Compare plain and Educational views. Verify LoRA, the key number and conclusion. Switch intensity and styling without inference, then compare precise preview with export.
3. **Agent**. Request removal of pauses over two seconds, English Translation and yellow term emphasis. Verify three or more tool families, deselect one candidate, compare duration and Cue times, confirm, export and undo after restart.
4. **Negative evidence**. Display Transformer Architecture during 接下來介紹另一種模型. Verify the phrase is unchanged and no automatic insertion appears in the export.

## Verification commands from repository root

```bash
(cd backend && uv run --locked pytest)
(cd backend && uv run --locked pyright)
(cd frontend && npm ci && npm run build && npm run lint)
docker compose --profile test run --rm --build test
```

Run on local macOS and in the supported Docker environment as applicable. Recheck the existing 45 s bilingual and 30 min lecture workflows from [MVP acceptance](../ACCEPTANCE.md). Report observed timings separately for optional P1 processing. No accuracy study or labeled research dataset required.
