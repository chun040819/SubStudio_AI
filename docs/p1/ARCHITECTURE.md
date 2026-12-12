# P1 architecture, workflow and errors

Retain React, Zustand, FastAPI, FFmpeg, libass and a single Docker image. Publish the host port on 127.0.0.1 by default. Keep /data mounted. Use the existing native macOS workflow for development. No separate database service, queue or second application worker.

## Ownership

| Boundary | Starting point | P1 responsibility |
|---|---|---|
| State | projects.py, store.ts | SQLite repositories, revision checks, draft isolation, persistent history. Browser stores unsaved edits and selections only as transient state |
| Processing | jobs.py, generate.py, asr.py | One global Job, checkpoints, independent ASR Runs, consent-aware batches |
| Providers | gateway.py, config.py | Replaceable capabilities, typed responses, usage, backend secrets, versioned prompts |
| Evidence | media.py, polish.py review pattern | Extract frames locally, deduplicate, retain frame references, propose corrections separately from readability edits |
| Timeline | cues.py, media.py | Source mapping, cut validation, alignment, lossless shaping. No model-generated timestamps |
| Presentation | style.py, ass.py, subtitles.py, render.py | Shared allowlisted render instructions for live preview, ASS, precise preview and MP4 |
| Agent | New backend coordinator | Resolve scope, validate steps and dependencies, invoke domain services, await user approval |
| Interface | Workspace, CueList, CueTimeline, Preview | Shared manual and Agent actions, version-aware review, diagnostics |

## Processing

1. Validate bytes and probe source. Preserve original. Extract audio and silence intervals. Reuse short Chunks and existing Chinese normalization for editable text. Save raw responses separately before clearing transient chunks. For repeat generation stage comparison by time overlap and text similarity.
2. On opt-in sample frames per Q26. Keep timestamps for repeated slides even when the image digest matches. Ask Nkust for observations, then verify references against frame IDs. Record boxes as normalized coordinates and confidence only if available. Missing or unreliable locations must be marked unavailable or supplemented by authorized OCR. Never invent a box.
3. Detect candidates from real low-confidence signals when available, phonetic matches, inconsistent spelling, mixed-language anomalies and glossary variants. Combine Q27 context with accepted evidence. Require a matching original range and plausible spoken wording. Provide evidence links and reasons. Reject additions based on a slide alone. Approved replacements update text and protections atomically.
4. Align confirmed speech when available. Build a topic summary and bounded context windows. Ask for ordered span references, semantic categories, importance, explanation and suggested boundaries. Validate source occurrence, grapheme boundaries, locks, timing and exact reconstruction before preview. Never call the existing hallucination filter on edited text.
5. Resolve Agent requests via [tools](TOOLS.md). Freeze inputs by revision and draft version. A running draft remains locked. Another draft may commit while inference runs. Completion writes only to originating draft and compares against current head. Stage changes in dependency order. Never hold a database transaction during inference.
6. Generate exports from immutable approved settings and revision. Derive subtitle rows, word times, cut video and audio from one EDL. Precise proxy and export use identical fonts, layout, ASS events, cut boundaries and audio fades. Publish only verified outputs.

## Timeline invariants

Use sorted half-open source intervals [a,b). For retained interval i let p be the sum of preceding retained durations. Map source t to p + t − a. Invert preview u to a + u − p. At joins the next interval owns the instant. Treat the final duration as a legal end boundary only. Intersect ranges with each retained interval before inverse mapping so cuts never restore missing content. Removed times have no preview counterpart.

Project Cues, words and timed highlights by intersection. Hide fully removed Cues in the edit and preserve originals. Resolve partial cuts under Q16. Reject ambiguous automatic word deletion. Keep source evidence attached at source time and hide removed occurrences. Merge removals before computing duration. Round only at API or format boundaries and recheck positive ordered intervals.

## Invalidation

Cache keys include relevant source digest, ranges, text hashes, language, provider/model, prompt version, schema, settings and evidence dependencies. Never reuse outputs across Projects without authorization.

| Change | Recheck or regenerate | Reuse |
|---|---|---|
| Text / accepted correction | Local alignment, dependent context, candidates, highlights, stale Translation | Media, silence and OCR |
| Translation | Translated spans, layout | Original alignment and evidence |
| Cue boundaries | Neighbor timing, alignment mapping, evidence windows, Translation linkage | Raw ASR and frames |
| Style or intensity | Layout, preview and export | All semantic results |
| Cut | EDL, projected times, visible evidence, boundary reviews | Valid source analysis |
| Glossary or prompt | Dependent candidates or model outputs | Unrelated analyses |

Every head change invalidates previous approvals. Rebuild the whole plan if dependency scope is unknown. A new draft version invalidates prior previews.

## Jobs and errors

Running Jobs may finish, fail, pause or cancel. Pause stops new batches and saves successful results before entering paused. Cancel suppresses publication and ignores late responses. On startup mark abandoned running Jobs interrupted. Resume paused or interrupted Jobs from verified checkpoints. Retry failed transient steps only. Progress counts completed units, never guessed completion. One logical Job may invoke bounded internal batches. Agent substeps must not enqueue a second Job.

| Condition | Response and recovery |
|---|---|
| Invalid media, timing, range or tool arguments | Reject before writes, identify field and remedy |
| Busy, stale preview, missing permission | Keep draft, show owner or affected scope, revalidate or request consent |
| Timeout, transient network, provider 429/5xx | Shared retry counter across SDK and coordinator, back off, honor retry delay, at most two retries. Never replay non-idempotent edits blindly |
| Missing key, unsupported input, invalid model schema | No automatic credential retry. Report capability, preserve inputs and use Q24 fallback. Never infer success |
| Disk full, missing asset, database failure | Roll back metadata, do not publish incomplete files, identify recoverable checkpoint. Preserve source |
| Cancellation or restart | Distinguish cancelled from interrupted. Never resume or confirm automatically |

Avoid logging content. Diagnostic records contain correlation ID, step, code, provider alias and elapsed time. Keep the user's editing instructions in local history separately from diagnostic logs.
