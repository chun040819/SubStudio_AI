# P1 HTTP contract

Base /api. P means /api/projects/{projectId}. Use camelCase JSON. Keep existing health, styles, Project CRUD, video range streaming, polish review and Job routes. Extend FastAPI models and frontend/src/api.ts together. Existing Cue start/end and durationSec remain seconds. New times explicitly use integer microseconds and timeBase source or preview. Ranges are half-open. Unknown write fields are rejected.

## Shared shapes

- Project reads add revisionId, activeDraftId, schemaVersion and capabilities. Return ETag for the revision. Scope all IDs to the route Project. A draft read includes id, name, version, baseRevision, status, steps, changes and staleReasons.
- Scope is exactly one of all, cueIds, textRange or interval. TextRange follows [DATA](DATA.md). Interval includes startUs, endUs and timeBase. Flush pending edits before capturing scope.
- Require If-Match with current revision on committed Project edits, including legacy PUT and polish review. Draft patches use expectedDraftVersion. A stale draft can still receive its own Job outputs. Commit requires both current head and reviewed draft version. Send Idempotency-Key on mutation and Job start. Replay identical requests without duplicate work, reject key reuse with a changed body.
- Reads return 200, creates 201, async work 202 with jobId and deletes 204. Lists return items and nextCursor. Errors include code, message, retryable, requestId and optional field, currentRevision, affectedIds. Keep legacy detail text for existing callers.

## Routes relative to P unless absolute

| Method and route | Request | Result |
|---|---|---|
| GET /api/health and GET /api/styles | Existing | Add capability status and semantic presets respectively. Styles also lists `semanticStyles` (minimal, social, educational, business, podcast) and `intensities` (off, low, medium, high: 0/1/2/3 spans, 0/15/30/50% coverage) |
| GET P/semantic-style | Query `preset`, `semanticStyle`, `intensity` (default lecture, minimal, medium), `highlight` (`original`, `translation`, `bilingual`; default the saved Display Mode) and `linked` (default true) | Per analysed Cue the emphasised `spans`, with the resolved `emphasis`. Reads cached annotations, no model call. Manual marks stay and sit outside the limits. With `highlight` other than `original`, each item adds `translationSpans` and `translationValidity` (`valid`, `stale`, `unlinked`, `none`); `translation` drops the original `spans`. Linked marks are the equivalents of the original marks chosen; independent ones are picked within the limits on the Translation's own text. Uncertain and stale matches are never shown. Each span carries resolved `properties` (`color`, `scale`, `bold`, `motion`) and the `sources` they came from: `manualRange`, `manualCue`, `semanticStyle` or `baseStyle` |
| GET P/effects | Query as semantic-style plus `effect` (none, fade, pop, colorReveal, karaoke; default none), `animate` (default true) and optional `at` (Source Time seconds). Any `css`, `ass`, `keyframes` or similar parameter, or an unknown effect, is 422 | The semantic-style spans with the `effect` each can run. colorReveal and karaoke need reliable forced alignment under the whole span, else the span is `none` with `fallback` and `reason`. Speech-driven spans carry `timing` (`start`, `end`, `words`) and, with `at`, a stateless `progress`. `requested` echoes the asked effect and `animated` the `animate` flag. `animate=false` makes every span `none`; text and ranges never change. Only named effects and timing leave the server, never render code |
| GET P/cues/{cueId}/highlights | None | Review of the Cue's manual choices: `items` (`id`, `kind`, `range`, `text`, `importance`, locked `properties`, `flagged`), `cueProperties`, `plainCaption`, `manualCount` |
| POST P/cues/{cueId}/highlights | `If-Match` revision; UTF-16 `start`/`end` and the Cue `text` the user saw; `kind` `span` (default) or `plain`; optional `importance` 1-100 (stored and shown as the span's `priority`; manual spans always stay outside the intensity limits) and `properties`. `plain` removes automatic emphasis from that occurrence | Updated Project. Locks the given properties on that one occurrence; the rest keep following the Semantic Style. Only `color` (#RRGGBB), `scale` (0.5-2), `bold` and `motion` (`none`, `pop`, `fade`) are accepted, anything else is 422. An overlapping manual highlight is 422 |
| PATCH P/cues/{cueId}/highlights/{id} | `If-Match` revision; `importance` and/or `properties` (null unlocks a property) | Updated Project. Unlock leaves the span in place |
| DELETE P/cues/{cueId}/highlights/{id} | `If-Match` revision | Local reset: the manual highlight goes and the automatic emphasis there returns |
| PATCH P/cues/{cueId}/highlight-style | `If-Match` revision; `properties` (null unlocks) | Updated Project. Properties locked for the whole Cue; a range lock still wins |
| POST P/cues/{cueId}/plain-caption | `If-Match` revision; `confirmCount` equal to the review's `manualCount` | Updated Project. The Cue shows no highlight; its manual choices, including the Cue-level lock, are dropped. A wrong count is 409. DELETE the same route to show automatic emphasis again |
| GET /diagnostics | Optional sanitized export flag | Component states, schema, storage totals, recent failures |
| GET /usage and GET /consents | Optional provider filter | Usage totals or grants |
| PUT /consents | providerId, dataType, allowed | Updated decision. UI only |
| POST /jobs | type, params, baseRevision, optional draftId and expectedDraftVersion | Job accepted. Extend existing generate, translate, polish, render with analyzeVisual (params `startUs`, `endUs`, `samplingIntervalUs`, `supplementalWindowUs`, `cueIds`, and opt-in `observe` to have Nkust read each distinct slide), correct, align, semantics, detectCuts, proxy and agent |
| GET /api/jobs/{jobId} | Existing polling | id, type, status, step, progress, message, error, checkpoint, resultRefs and owner |
| POST /api/jobs/{jobId}/{action} | pause, resume, cancel or retry | 202, existing retry semantics extended for resumable work |
| GET /runs and GET /runs/{id}/diff | For diff supply revisionId | Runs or matched groups with text, timing and boundary changes |
| POST /drafts | name, baseRevision, optional copyFrom | Independent draft |
| GET /drafts and GET /drafts/{id} | Optional cursor | List or detail |
| PATCH /drafts/{id} | expectedDraftVersion and name, active flag, selected change IDs or typed steps | Updated draft. Selecting another draft leaves a running Job attached to its owner |
| DELETE /drafts/{id} | Expected draft version | Discard unlocked draft only |
| POST /drafts/{id}/preview | expectedDraftVersion, baseRevision, selectedChangeIds | Preview object below or stale reasons |
| POST /drafts/{id}/revalidate | expectedDraftVersion, currentRevision | Updated dependencies or 202 for recomputation |
| POST /drafts/{id}/commit | Preview identity and UI approval | revisionId, operationId, affectedIds |
| GET /timeline | Current Project revision | Source and Preview durations, retained segment pairs and source cuts |
| POST /timeline/map | ranges with startUs/endUs and optional timeBase (defaults to preview) | Retained intersections in both time bases, bound to a revision |
| GET /timeline/cues | Current Project revision | Per Cue: `status` (`kept`, `trimmed`, `split`, `removed`, `review`), `parts`, `hidden`, `reasons`, Source and Preview times, surviving `text`, attached `translation`, `translationStale`, shifted `protectedRanges` |
| GET /timeline/waveform | `buckets` (1–8000, default 1000) | `hasAudio`, `sourceDurationSec` and `peaks`: the loudest sample (0–1) in each equal slice of the source audio, on the video clock |
| POST /timeline/impact | `action`, `ranges` and optional `timeBase` as in a draft `timelineEdit` | Dry run that never writes: `sourceRangesUs`, `beforeDurationUs`, `afterDurationUs`, resulting `cutIntervals`, changed Cue entries as in `cueSync`, and boundary `warnings` |
| POST /pauses | `pacing` (`natural`, `balanced` default, `fast`, `custom` with `thresholdSec` and `retainSec`), optional `ranges` (Source Time), `opening` and `closing` (`thresholdSec`, `retainSec`, `confirmed`), `verify` | Read-only Cut Candidates from FFmpeg silence evidence, never from Cue gaps. Each has `kind` (`pause`, `opening`, `closing`), the silence `startUs`/`endUs`, the part to remove `removeStartUs`/`removeEndUs`, `uncertain` and `reasons` (`NOISY`), `needsConfirmation` and `selected`. Also `selectedRangesUs` (stage as a source `remove` edit), `beforeDurationUs`, `afterDurationUs`, `warnings` and `cues` for the selection |
| POST /fillers | Optional `terms` (up to 50 custom terms), plus `selectedIds` and `revisionId` to preview a selection | Read-only candidate review. Each candidate has `cueId`, `cueText`, `term`, scalar text offsets `from` and `to`, `repeated`, and either a Source Time `range` (`startUs`, `endUs`) or a blocking `reason`. Selected candidates return merged ranges and the normal timeline `impact`. Rejected selections return 422 and stale revisions return 409 |
| POST /fillers/draft | `name`, `revisionId`, non-empty `selectedIds`, optional `terms`, and `Idempotency-Key` | Rechecks the selected fillers and creates a separate active draft with the validated Source Time cuts. Committed cuts change only after draft preview and approval |
| GET /history and GET /revisions/{id} | Optional cursor | Grouped history or immutable snapshot |
| POST /history/{action} | undo or redo, operationId, optional stepIds | New revision for whole action, preview draft for partial compensation |
| GET /frames and GET /frames/{id}/image | Optional `startUs` and `endUs` (Source Time, half-open) | Frames with `sourceUs`, `reasons` (`sample`, `scene`, `suspect`), `cueIds`, `slideId`, `imageUrl` and a `playback` link (`url`, `startUs`, `fragment`), plus `slides` listing every occurrence of each deduplicated slide, or the JPEG |
| GET /evidence/{id} | Project-scoped; `id` is a slide's `evidenceId` from GET /frames | `status` (`observed`, `fallback`, `failed`), `source` (`vision`, `ocr`), `model`, verbatim `texts` (`region` as normalized x/y/width/height and `confidence`, each null with `regionStatus` `unavailable` unless genuinely reported), separate `context`, `error`, `visionImages` capability status, every `occurrence` time with playback link, `imageUrl` |
| GET /candidates | Optional `grade` (`Strong`, `Moderate`, `Weak`, `Rejected`), `type`, `status` (`pending`, `inspect`, `blocked`, `accepted`, `rejected`, `undone`) and `startUs`/`endUs` overlapping the Cue | `items` in Cue order: `cueId`, `range` (`start`/`end` scalar offsets into the Cue text), `original`, `replacement`, `proposedText` (null when `stale`), `type`, `grade`, `reasons`, timed `sources` (frame with `playback`, `region`, `sameScene`; glossary; neighbour; accepted), `status`, `stale`. Weak candidates are `inspect` and Rejected are `blocked`; neither can be accepted. Suggestions never edit Cues |
| POST /segmentation/preview | Optional `cueIds` (default all) and `limits` (`cjkPerLine` 16, `latinPerLine` 42, `lines` 2, `minSeconds` 1, `maxSeconds` 7, `cjkPerSecond` 10, `latinPerSecond` 20; left out, the Project's saved limits) | `revisionId`, `digest`, `limits`, `changes` (`changeId`, `kind` `split`/`merge`/`retime`, `before`, `after` with `timing` `aligned`/`estimated`/`kept` and `warnings`, `translationStale`) and `warnings` for Cues left outside the limits. Changes nothing, calls no model |
| POST /segmentation/apply | `If-Match` revision (no Idempotency-Key: a replay is refused by the revision check); the preview's `digest`, `changeIds` (empty only to save `limits`), and the same `cueIds` and `limits` | Updated Project, one revision (one Undo). Recomputes and answers 409 when the proposal differs. Given `limits` are saved as the Project's defaults. Text is never rewritten; split pieces and merges keep `parentCueIds` and flag Translations stale. Boundaries of hand-made or hand-edited Cues are never removed; protected text, Glossary terms and annotated spans are never cut |
| POST /candidates/review | `If-Match` revision; `action` accept/reject, `candidateIds`, `confirmCount` (accept only: must equal the number of ids), optional `edits` (candidateId to replacement text, accept only) | Updated Project. All-or-nothing: Weak (`inspect`) and Rejected (`blocked`) are 422, a Cue changed since the proposal or an already-decided candidate is 409, protected text is 409. Accepting rewrites every chosen Cue in one revision (one Undo) and marks Translations stale; the status change commits in the same transaction as the Cue edit; an edited replacement must still sound like the recognised text (422). Rejected candidates are not re-proposed for the same Cue text unless a rerun grades them stronger |
| POST /candidates/{id}/undo | `If-Match` revision | Updated Project. Puts the original words back for one `accepted` candidate (one Undo step) and marks it `undone`; later edits stay. Accepting also protects the corrected words (`source: correction`, `candidateId`) and carries the Cue's other open candidates onto the new text, so a second correction beside a locked term can be reviewed next. Unlocking the range is allowed; undo then needs the corrected words to occur once in the Cue. Edited or ambiguous words are 409 |
| GET /glossary and PUT /glossary | GET takes optional `format=csv`. PUT sends exactly one of `entries` or `csv` (columns `canonical,aliases,variants,language,domain,note`, one list item per line) and optional `expectedVersion` | `{version, items}`, each item with a server-minted `id`, or 422 with `errors` (`path`, `message`) per field |
| GET /conversations and POST /conversations | Optional title on create | List or new conversation |
| GET /conversations/{id}/messages and POST /conversations/{id}/messages | GET takes `after` and `limit`. POST sends `text`, `revisionId` (412 when not the head), optional `draftId`, explicit `target`, selected `scope`, `playheadUs` (Source Time) and `search` (`query`, `mode` literal or term). Without `search` the target resolves as explicit target, selected text, selected Cues or interval, prior target, playhead Cue; otherwise the turn is `needsInput` with a `reason`. Prior targets are rechecked against current Cue text and dropped on a draft switch | `user` and `assistant` messages (`kind` search, target or needsInput, `data`, `targetRefs` with excerpt, Source Time and text hash) plus `context`. No model call, no revision |
| DELETE /conversations/{id} | UI confirmation | 204. Removes the chat only; revisions and Edit History stay |
| POST /exports/preview | revisionId, format, displayMode, filename, settings | Bound export summary, warnings and digest |
| POST /exports | Confirmed export preview identity | 202 with jobId and exportId |
| GET /exports/{id} | Completed export ID | Authorized download or pending conflict |
| POST /storage/cleanup | dryRun and eligible categories | Eligible or removed counts and bytes |

First open migrates legacy Projects. Existing render and export handlers must enforce the same export policy for Agent requests. Never expose a direct bypass to the model.

## Job and review payloads

Use existing language and render schemas plus scope and typed parameters in [TOOLS](TOOLS.md). Job progress remains a fraction from 0 to 1. States are running, pausing, paused, interrupted, cancelled, failed and done. Only done with valid resultRefs indicates published results. Use jobId to poll. Keep the owning Project identity on every Job lookup including after restart.

| Type | Params | Successful resultRefs |
|---|---|---|
| generate | Existing language and optional target, correct and semantics toggles | runId and revisionId on first save or comparison reference on repeat |
| translate / polish | Existing inputs, optional scope | Translation revision or staged proposal, polish suggestions respectively |
| analyzeVisual | scope, samplingIntervalUs, supplementalWindowUs | evidenceIds |
| correct | `cueIds` (default every Cue with text), `neighbourCues` (3), `windowUs` (15 s) | Candidates, read through GET /candidates |
| semantics | `cueIds` (default every Cue with text), `force`. Cues with a valid cached result are skipped | Annotations, read through GET /annotations: per Cue `role`, `priority`, ranked `annotations` (range, text, category, priority, reason, rank) and `validity`. Generate also accepts `semantics: true` |
| linkHighlights | `cueIds` (default every Cue with a Translation and marks), `force`. Cues whose cached links are still valid are skipped | Per marked term, its verified place in the Translation (exact text, `confidence` high only). Links are tied to the Cue text and Translation; editing either makes them stale without touching the original marks |
| align | scope, row | alignmentId |
| detectCuts | analyze_audio args with scope | candidate IDs and source intervals |
| proxy / render | draft digest or approved export identity, settings, optional preview interval for proxy | proxy asset reference or exportId |
| agent | conversationId, messageId, captured scope and playheadUs | messageId, step results, optional draftId or committed operationId |

Review steps carry stepId, kind, dependsOn, validated args, status and resultRefs. A preview change carries changeId, stepId, targetIds, type, before, after, selected, warnings and optional evidenceIds. Reject missing references and stale row hashes. Return normalized affected intervals in both time bases. Use the draft step endpoint for manual timeline and semantic edits too. The server derives risk and approval needs from the actual change set.

## Confirmation example

For a manual timeline edit, set `timelineEdit` on the draft PATCH with an action (`trim`, `keep`, `remove` or `restore`), `ranges` of integer `startUs` and `endUs`, and optional `timeBase` (default `preview`). Review the change ID `timeline` using the existing draft preview and commit routes. The draft resolves and stores the ranges in Source Time so revalidation preserves the intended edit. A preview-time restore selects collapsed joins crossed by the range, including joins at selected video edges. A source-time restore can restore part of a cut.

For saved source-time cuts, use `cut-0`, `cut-1` and so on in the order of the versioned draft's `cutIntervals`. Each change specifies its source interval in microseconds. The `beforeCutIntervals` and merged `cutIntervals` fields reuse the draft playback shape in seconds. Preview returns overlapping Cue IDs in `affectedIds` and `duration` with `beforeUs`, `afterUs` and `timeBase: "preview"`. Ineligible selections return a validation error. Revalidation preserves valid source-time cuts and returns the updated draft list.

Preview returns the following identity plus changes, before/after durations, normalized cuts, impacted Cues, warnings and eligibility. The UI sends only this identity in the commit body after explicit confirmation, with If-Match and Idempotency-Key headers.

```json
{"draftId":"d7","draftVersion":3,"baseRevision":"r11","digest":"sha256:example","approvalId":"a2"}
```

The server binds a single-use approval to Project, purpose, exact normalized changes and version. The Agent cannot issue or consume it. Export uses exportPreviewId, revisionId, settings digest and approvalId. Reject altered, stale or replayed approvals except exact idempotent transport replay.

| HTTP | Codes |
|---|---|
| 403 / 404 | CONSENT_REQUIRED, FORBIDDEN / resource absent or outside Project |
| 409 / 412 / 428 | JOB_BUSY, DRAFT_LOCKED, STALE_PLAN, KEY_CONFLICT / REVISION_CHANGED / PRECONDITION_REQUIRED |
| 413 / 415 / 422 | MEDIA_LIMIT / MEDIA_TYPE / INVALID_RANGE, INVALID_SCHEMA, REVIEW_REQUIRED |
| 429 / 502 / 503 / 504 / 507 | PROVIDER_LIMIT / INVALID_RESPONSE / UNAVAILABLE / TIMEOUT / STORAGE_FULL |

For accepted asynchronous requests report the error code on the Job resource. HTTP 200 on polling indicates a successful read only.

Draft previews of a timeline change include `cueSync`, the entries that differ from the current edit, and the warning `CUE_REVIEW_REQUIRED` when text is ambiguous. Cues stay in Source Time and are never rewritten by a cut. Word times come from the Cue's forced alignment while its text, audio and time range are unchanged; configuring another alignment model afterwards does not move the speech, so projection keeps using them. A Cue that was never aligned uses any word times stored with it. Without them a partly cut Cue is `review` (`AMBIGUOUS_TEXT`); partial words (`PARTIAL_WORD`) and cut protected text (`PROTECTED_TEXT_CUT`) also need review. Words removed from the middle make the Cue `split`. `parts` lists each continuous stretch of retained text with `text`, Source and Preview times and `words` (`text`, `from`/`to` offsets within the part, Source and Preview times), the anchors for timed emphasis; it is empty for `removed` and `review`. Committing marks a Translation stale only when its Cue's surviving text changed; Undo restores the flag. `GET /timeline/cues` reports the stored `translationStale`; a draft preview also sets it on entries whose commit would flag them.
