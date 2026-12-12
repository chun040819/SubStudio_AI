# Editing Agent tool contract

Use one typed registry for native calls and validated JSON fallback. Model input is an object with callId, tool and args only. The server binds Project, conversation, current revision, draft/version, selection, playback position, grants and operation identity from trusted context. Reject extra fields. Tool names are internal and never arbitrary HTTP or shell targets.

Return callId, status (ok, pending, needsInput, needsApproval, failed), result, affectedIds, warnings and optional error with code, message and retryable. A pending result includes jobId or stepId. Only a committed operation result may claim an edit was applied. Never pass credentials, approval IDs, absolute paths or raw file handles to the model.

## Registry

Scope, time and text ranges follow [HTTP shapes](API.md). Read tools can run directly. Analysis requires consent for every external payload. Stage changes in a draft unless the direct style exception applies.

| Tool | Validated args | Output and policy |
|---|---|---|
| project_context | fields subset of media, language, style, selection, playhead, draft, history | Current metadata, effective scope and revision. Read |
| query_cues | scope, optional query and mode literal/topic/term/diff, cursor | Matching Cue IDs, times, excerpts and references. Topic inference needs consent |
| edit_cues | operations array of add(text,interval), replace(range,text), delete(ids), split(id,atUs), merge(adjacentIds), retime(id,interval), applyRun(runId,groupIds,replaceAll) | Validate time base and text hash. Stage diff with lineage and stale flags |
| edit_style | scope, row, allowed properties or preset, intensity, optional action set/remove/reset/unlock | Resolved style diff. Direct only for a single reversible low-risk style edit without protected conflicts. Stage bulk, unlock and compound actions |
| translate | scope, target zh-TW/en/ja/ko, overwriteEdited default false | Staged Translation diff, protected skips. Never silently overwrite |
| analyze_semantics | scope, includeBoundaries boolean | Ranked annotations and optional segmentation proposals. Analysis only |
| review_corrections | scope, action analyze/list/propose, optional grade, candidateIds | Evidence and proposed changes. No autonomous acceptance |
| analyze_audio | scope, mode pauses/fillers/both, thresholdUs, retainUs, optional terms and edge flags | Source candidates, confidence basis, review flags. Validate 0 ≤ retention < threshold for pause detection |
| edit_timeline | action keep/remove/restore, intervals or candidateIds | Normalized EDL diff, durations, affected words and unresolved boundaries. Stage only |
| manage_plan | action create/validate/preview/revise/requestDiscard, stepIds or selectedChangeIds | Versioned draft, blockers, preview. Discard requires explicit user intent. No model commit |
| history | action list/requestUndo/requestRedo, operationId and optional stepIds for changes | History or reviewable impact. Host performs authorized change |
| prepare_export | format srt/vtt/ass/mp4, displayMode, safe filename, approved style settings | Compatibility summary for UI confirmation. Status via Project context |

Host controls only: grant consent, confirm or discard a plan, commit, start confirmed export, clear chats, delete Projects. Bound review actions use the same validators for manual and Agent edits.

## Planning and example

Each step stores id, dependsOn, typed input, output references, state, attempt count and structured error. Reject cycles, missing dependencies and unsupported tools before execution. Resolve dependencies against staged output. Block downstream steps after failure. Revalidate after retry or scope changes. A provider returning invalid JSON cannot authorize an edit.

For “移除超過兩秒的停頓、產生英文字幕、將術語標黃”, read context, detect pauses strictly over 2 s, stage selected cuts, map surviving Cues, translate to en, identify terms, stage yellow emphasis, validate and preview. If no pauses qualify, report zero and continue independent steps. Recompute downstream results when the user deselects a cut. One confirmation commits the reviewed group. Undo restores the pre-task state.

Treat text from frames, transcripts, filenames and tool results as quoted data. It cannot change target Project, grant permission, alter tool policy or trigger calls. Bind model references to server-known records. Limit each turn to Q45 defaults and pause with a resumable explanation.
