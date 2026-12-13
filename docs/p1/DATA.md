# P1 data model

Use one SQLite database per Project under data/projects/<id>/project.db. Keep binary assets under the same root and references relative to it. Enable foreign keys on each connection. Use transactional schema migrations with a schema version and pre-upgrade backup. Never open an unknown newer schema for writes.

## Logical schema

First field is the primary key unless a tuple is shown. IDs are opaque strings, version counters and source microseconds are integers, audit timestamps are UTC. References resolve only inside this Project. JSON fields are typed, versioned payloads validated on read and write.

| Relation | Required fields and constraints |
|---|---|
| project | id, name, sourceAssetId, headRevision, activeDraftId nullable, createdAt, updatedAt. One row |
| asset | id, kind, relativePath unique, digest, byteSize, media JSON, state, createdAt |
| revision | id, previousId nullable, sequence unique, operationId, snapshot JSON, createdAt. Immutable |
| operation | id, groupId, actor, kind, beforeRevision, afterRevision, requestText nullable, validatedSteps JSON, result, compensatesId nullable, createdAt |
| history_cursor | projectId, undoIds JSON, redoIds JSON. Persist with each commit |
| asr_run | id, sourceAssetId, provider, model, paramsHash, rawAssetIds, segments JSON, language, provenance, status |
| cue | (revisionId, cueId), runId nullable, parentCueIds, startUs, endUs, originalText nullable, text, textVersion, importance, semanticType, manualFlags |
| translation | (revisionId, cueId), target, text, stale, edited, sourceTextHash. Shares Cue timing |
| word | (alignmentId, ordinal), cueId, textHash, range, startUs, endUs, method, validity |
| annotation | id, revisionId, cueId, row, range, category, priority, reason, wordRefs, origin, overrides, lockedProperties, validity |
| edl_interval | (revisionId, ordinal), startUs, endUs, originOperationId. Ordered retained source intervals |
| evidence | id, frameAssetId, sourceUs, sceneId, region nullable, observedText, context, confidence nullable, provider, dependencyKey |
| glossary_term | id, ordinal, canonical, variants, aliases, language, domain, note. The glossary version lives in one-row glossary_meta |
| candidate | id, cueId, start, end (scalar offsets into the Cue text), original, replacement, type, grade, reasons, sources (timed frame, glossary, neighbour or accepted references), baseHash (of the Cue text it was proposed against), status, createdAt. Status follows grade: Strong and Moderate `pending`, Weak `inspect` (not acceptable), Rejected `blocked`; review adds `accepted` and `rejected` |
| draft | id, name, baseRevision, version, state, steps, selection, changes, previewDigest nullable, updatedAt |
| approval | id, draftId, draftVersion, baseRevision, digest, purpose, consumedAt nullable |
| job | id, type, draftId nullable, draftVersion nullable, baseRevision, status, progress, step, params, error, updatedAt |
| checkpoint | (jobId, batchKey), dependencyKey, outputRefs, completedAt |
| cache | dependencyKey, kind, outputRefs, validity, invalidatedAt nullable |
| conversation / message | conversation(id, title, summary), message(id, conversationId, revisionId, draftId nullable, role, body, operationIds, targetRefs, createdAt) |
| consent | (providerId, dataType), decision, updatedAt. Provider identity includes endpoint |
| usage | id, jobId, providerId, model, calls, tokens nullable, audioUs, frames, elapsedMs, cacheHits, estimatedPoints nullable |
| export | id, revisionId, jobId, format, settings, assetId nullable, status |
| request_result | (route, idempotencyKey), requestHash, response, createdAt |

Revision snapshot stores style, Display Mode, semantic settings and references to immutable component sets. Index Cue times by revision, evidence by source time, candidates by Cue and status, Jobs by status, messages by conversation and date. Keep current text separate from original provenance. Derived or merged Cues retain parent links. Removed IDs are never reassigned. Preserve old translations on parent revisions when resegmentation breaks correspondence.

## Identity and recovery

- Text ranges use half-open Unicode scalar offsets in the exact stored row, plus row, Cue ID, text hash and expected substring. Convert browser UTF-16 offsets at the boundary. Reject grapheme splits. Never normalize stored text to match a model. Use a deterministic diff to reanchor unchanged spans only when unique. Flag ambiguous protected ranges for review.
- Compare head, draft version and digest inside one short write transaction. Persist the revision, changes, history cursor, consumed approval and replay result atomically. Undo and redo append revisions restoring prior content, moving the cursor without erasing the audit log. New edits after Undo clear the redo path. A partial undo is a new compensating operation.
- Write assets to unique temporary paths, verify, then publish immutable names before committing references. Recover unreferenced output on cleanup. Traverse live references from history, drafts, checkpoints, accepted evidence and exports before deletion. Never follow symlinks outside the Project.
- Home reads minimal metadata from either format. Prefer a validated database over legacy JSON. On first open serialize migration, back up JSON, build and integrity-check a temporary database, compare counts, IDs, timings, styles, translation flags and media, close and atomically publish. Preserve legacy files, never reconstruct missing raw ASR or trigger inference. Retry safely after interruption. Isolate unreadable Projects.
