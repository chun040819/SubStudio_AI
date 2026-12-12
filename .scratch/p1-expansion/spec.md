# SubStudio AI P1 — functional specification and acceptance criteria

Interview complete. Q1–Q65 record confirmed product behavior. See the [P1 handoff](../../docs/p1/README.md) for engineering contracts and delivery order. This document describes the target release.

## Scope and baseline

- P1-01 (F-01–08). Semantic Highlights and lossless Cue resegmentation. Reuse Cue shaping, Subtitle Style, CSS preview and ASS export. ADR 0002 documents segment timing only. Estimated boundaries cannot justify timed word effects.
- P1-02 (F-09–20). Project-scoped editing through validated tools. CueList already splits and merges Cues. The editor supports translation, timing edits and Cue undo. Video cuts, plan confirmation and grouped rollback need new capabilities.
- P1-03 (F-21–30). Evidence-based Correction Candidates. Preserve ASR Runs for user review and undo.
- Q32 confirmed. F-31 is out of scope. No research experiments, annotated evaluation corpus, model benchmarks or CER/WER reports. Keep functional acceptance and regression tests, including correction of a spoken term and rejection of an unrelated slide term.
- Exclude smart positioning, automatic highlights reels and audio emotion detection.

## Confirmed acceptance criteria — Q1 (F-18, F-30)

- Accept a correction, edit a Cue manually, change a Semantic Highlight, then commit an Agent task combining a cut and Translation. Verify each commit has a distinct Project Revision.
- Close the browser, restart Docker and reopen the Project. One grouped undo restores pre-task timing and Translation while preserving the earlier three edits. Undo those edits individually in reverse order.
- Restart again and redo all changes. Verify timing, text, Translation and highlights match the saved result. Verify the source video and original ASR remain unchanged throughout.

## Confirmed acceptance criteria — Q2 (C, F-11, F-13–14, F-18)

Per [ADR 0007](../../docs/adr/0007-stage-composite-agent-edits.md), stage all composite Agent edits. Standalone first generation may save Cues before optional Translation. Repeat generation follows Q12.

- Fail Translation after preparing a cut. Show the failure reason, leave dependent steps pending and verify no change to the committed Project or Edit History.
- Retry Translation without repeating valid completed analysis. Alternatively, let the user remove the failed step, revalidate dependencies and preview the revised plan. Discarding the plan commits nothing.
- Confirm the exact preview against its Project Revision. Commit all edits as one new revision with one grouped undo. Inject a commit failure and verify no partial changes persist.
- Change the Project Revision before commit. Reject the old approval, revalidate and require fresh confirmation.

## Confirmed acceptance criteria — Q3 (B, F-07, F-13, F-30)

Apply [ADR 0008](../../docs/adr/0008-share-dependency-invalidation.md) across all three P1 features.

- Manually edit one Cue while a plan awaits approval. Preserve that edit, flag its Translation as stale, and reassess dependent correction candidates, alignment and semantic annotations including affected context. Recompute only invalid results as needed.
- Verify no new ASR, OCR, VLM or silence detection calls for this text edit. Revalidate cut boundaries and affected Cue mappings. Reject old approval even when all cuts remain valid.
- Change only a style color. Refresh preview and rendering without repeating content analysis.
- If dependency scope cannot be established, rebuild the full plan. In either case show a fresh preview and require confirmation against the current revision.

## Confirmed acceptance criteria — Q4 (B, F-11, F-14, F-20)

Per [ADR 0009](../../docs/adr/0009-recover-drafts-and-job-checkpoints.md), persist drafts and long-running Job Checkpoints across restarts.

- Exclude 5 of 30 cut candidates, save a completed Translation batch and interrupt the backend during the next batch. Reopen the Project and verify all 30 candidates, the 5 exclusions and the last saved progress are restored. Show Interrupted with resume and discard actions. Do not automatically resume or commit.
- Revalidate the Project Revision and dependencies before reuse. On user-requested resume, continue after the last valid saved batch and reuse valid analysis. Apply Q3 if stale.
- Discard the interrupted draft and reopen. Verify it stays discarded and the committed Project and Edit History are unchanged.

## Confirmed acceptance criteria — Q5 (B, F-13–14, F-18–20)

Per [ADR 0010](../../docs/adr/0010-keep-alternative-drafts-with-linear-history.md), a Project may retain multiple independent drafts with at most one Active Draft. Keep the existing application-wide single running Job limit.

- Name draft A, duplicate it as B, change retained pause duration in B and switch between previews. Verify distinct settings and cut intervals survive reopening. Reuse valid analysis across drafts.
- Delete a duplicate. Verify the source draft and its evidence remain usable. Switching, copying and deleting drafts do not advance committed Edit History.
- Commit B. Verify one linear revision is added and A requires Q3 revalidation before commit.

## Confirmed acceptance criteria — Q6 (C, F-10, F-14, F-20)

- Start a Job on A and switch to B. Allow preview and manual edits to B, including saving the draft. Reject manual edits to A and a second Job anywhere in the app.
- Show global progress and allow cancellation. On completion notify the user and route results only to A using the original Project, draft ID and base revision. Verify B's edits survive reopening and A never receives B's edits.
- Preserve the option to add a queue later. No queue is required in P1.

## Confirmed acceptance criteria — Q7 (B, F-10–13, F-18)

- Start A on revision 10. Before it reads its final Cue, commit B changing that Cue to create revision 11. Verify A continues reading revision 10 and B commits without waiting for A.
- Interleave A's checkpoint and completion writes with B's commit. Verify B's revision and history survive reopening, A's results belong only to A and no second Job starts.
- On completion compare A with the latest revision. Apply Q3, preserve B's changes and require a new preview and confirmation. If another commit occurs before approval is applied, reject the stale approval again.

## Confirmed acceptance criteria — Q8 (B, shared storage)

Per [ADR 0011](../../docs/adr/0011-use-sqlite-and-local-files.md), SQLite owns Project state, revisions, Cues, Translations, drafts, Edit History, timeline mappings, semantic annotations, correction candidates, OCR text, glossary entries, Jobs, checkpoints and cache indexes. Keep source media, audio, raw ASR responses, frames, proxies, large cached artifacts and exports on disk.

- Reopen after a container restart with the same data volume. Verify committed and draft state, checkpoints and referenced assets without an external database service.
- Hold inference open on A and commit B as in Q7. Verify inference does not hold a write transaction. Inject failure between revision and history writes and verify both roll back.
- Interrupt an asset write. Verify no incomplete file is presented as a valid result and previously committed assets remain usable.

## Confirmed acceptance criteria — Q9 (B, storage layout)

- Create two Projects. Verify each has its own data/projects/<id>/project.db and local assets. Both appear on Home without requiring a global database.
- With the app stopped, copy one complete Project directory to a clean data root. Verify its media, Cues, drafts and history reopen independently. An unreadable database in another Project must not block access to the healthy Project.

## Confirmed acceptance criteria — Q10 (B, legacy migration)

- List two legacy Projects on Home without migrating either. Open one, validate JSON and media, back up JSON and import into a temporary SQLite database. Check Cue IDs, timing, text, Translations, styles and available analysis against the source before activating project.db. Leave the other Project untouched.
- Verify one Imported Revision with no invented prior history. Preserve evidence provenance and mark unavailable original ASR explicitly. Migration makes no external calls.
- Interrupt before activation. Verify the source remains intact and retry succeeds. Reopen after activation with the JSON backup present and verify no duplicate listing, import or revision.

## Confirmed acceptance criteria — Q11 (B, F-24–30)

- Open an Imported Revision with edited Cues and no verifiable original ASR. Allow reviewable Correction Candidates based on current text, neighboring Cues, glossary and available OCR/VLM evidence. Preserve possible manual edits until explicitly accepted. Semantic Highlights and Agent editing remain available.
- Label imported text as such. Show no unsupported ASR confidence. A surviving generate-state.json may contain processed segments and shaped Cues, which do not by themselves establish raw response provenance.
- Only on request, create a separate ASR Run for comparison. Verify completion leaves current Cues, Translations and Edit History intact. Keep the original ASR marked unavailable.

## Confirmed acceptance criteria — Q12 (B, F-07, F-30)

- Reopen after two independent ASR Runs. Compare text, timing and segmentation using time overlap and text similarity despite fresh Cue IDs. Cover one-to-one, one-to-many and many-to-one matches.
- Preserve manual edits and accepted corrections by default. Route uncertain matches to review. Support individual acceptance, batch acceptance and explicitly confirmed full replacement.
- Apply selected changes as one revision, revalidate Translations, semantic annotations and alignment under Q3, then undo as a group. Verify both ASR Runs remain available. See [ADR 0012](../../docs/adr/0012-preserve-asr-runs.md).

## Confirmed acceptance criteria — Q13–18 (F-02, F-08, F-15–17)

- Q13 B. Remove source seconds 10–15 from a 60 s video. Derive a 55 s edit and map a Cue, word and highlight at source 20 s to preview 15 s. Undo restores original timing. Source media and evidence timestamps stay intact.
- Q14 B. In that edit, a command targeting 30–40 s resolves to source 35–45 s. Explicit source 30–40 s resolves to preview 25–35 s. Program logic computes mappings.
- Q15 B. Retain iAI ASR. Use optional forced alignment for timed highlights, resegmentation and precise filler cuts. Simulate missing or unreliable alignment and verify static highlighting and no automatic fine cuts based on estimated timing.
- Q16 B. Cut through a Cue with reliable word boundaries. Keep only surviving speech text, splitting as needed. Require human review if word retention is ambiguous.
- Q17 A. Verify Translation follows Cue timing after a cut. Resegmentation flags affected Translations as stale without silently replacing them.
- Q18 C. Use mapped playback during editing and generate a proxy on demand for precise review. Check the same retained intervals, order and Cue timing in both previews and FFmpeg export. Routine edits must not trigger full renders.

## Confirmed acceptance criteria — Q19–24 (F-08, F-12, F-21–28)

Confirmed mapping (user): the school's iAI model ID `Nkust` serves Inkling 2 Mini. The account's model listing confirms the ID. The [model card](https://thinkingmachines.ai/model-card/inkling-2-mini/) documents image and text input. Image requests, OCR quality, structured output and native tool calling through the school gateway remain untested.

See [ADR 0015](../../docs/adr/0015-route-ai-by-capability-and-consent.md). Verify with synthetic fixtures and provider doubles before live integration.

- Q19. Default to iAI Asr for transcription, Furen-std for Translation and Nkust for visual correction, semantics and Agent planning. Verify one provider can be replaced without changing timeline logic.
- Q20. Route frames and text to Nkust. Keep forced alignment independently configurable. Missing alignment must trigger Q15. No specific alignment vendor selected.
- Q21. Remember consent separately for each Project, provider and data type (audio, subtitle text, OCR text, images). Test denied image access, new provider and new Project. No unapproved payload may leave the backend.
- Q22. Prefer Nkust for visual text and context. Support dedicated OCR on demand. Test an image with a known term and an unrelated spoken sentence. Retain source evidence without inserting the term into speech.
- Q23. Prefer native tool calling, with structured JSON requests for unsupported native calling. Test identical allowlists, schema validation, Project scope and confirmation checks on both paths. Reject malformed or unauthorized requests without edits.
- Q24. Bound retries for transient failures. Never switch providers without consent. Preserve ASR progress, Agent drafts and existing translations on failure. Use available OCR or text context if vision fails, and ordinary captions if semantics fail. Report actual failures.

## Confirmed acceptance criteria — Q25–31 (F-21–30)

- Q25 C. Offer correction during generation and later for all or selected Cues. Skipping correction leaves normal generation available. Running it creates suggestions only.
- Q26 C. Start with configurable 5 s sampling, extra frames at scene changes and supplemental sampling within 2 s before and after suspicious Cues. Verify duplicate slides reuse analysis while preserving each occurrence's source time.
- Q27 C. Default to 3 neighboring Cues on each side, same-scene evidence within ±15 s, a topic summary, Project Glossary and relevant accepted corrections. Downweight cross-scene information. An unrelated earlier slide must not drive a replacement.
- Q28 C. Edit terms, aliases, common recognition errors, language and domain per Project. Round-trip CSV and JSON into another Project. Editing the imported copy must not change the source dictionary.
- Q29 C. Validate Strong (plausible pronunciation plus independent corroboration), Moderate (partial contextual support), Weak (insufficient or conflicting, inspect only) and Rejected (violates speech fidelity, block). OCR and VLM from one frame count as one source. Never treat model self-ratings as probabilities.
- Q30 B. Require human approval even for Strong. Preview and accept individually or in batches filtered by evidence grade, term type or interval. Verify excluded Cues remain unchanged.
- Q31 C. Protect manual and accepted text ranges while allowing corrections elsewhere in the same Cue. Suppress identical rejected suggestions unless new evidence is shown with an explanation. Support manual unlocking and individual undo.

## Confirmed acceptance criteria — Q33–41 (F-01–08)

- Q33 C. Offer analysis during generation and on demand for selected Cues or the full Project. Cache annotations. Switching styles or intensity makes zero ASR or LLM calls. On analysis failure keep ordinary captions usable.
- Q34 C. Preview proposed boundaries before applying. Validate timing in the Timeline Engine, prefer reliable word alignment, protect manual boundaries and keep glossary terms intact. Concatenated source text must match exactly, including repeated words and mixed scripts.
- Q35 B. Allow Project and style overrides. Default to 16 Chinese characters or 42 English characters per line, at most two lines per language, 1–7 s and reading targets of 10 Chinese or 20 English characters/s. Allow shorter durations when necessary. Preserve text and valid nonoverlapping timing over readability targets.
- Q36 C. Combine Short-form, Lecture or Cinema with Minimal (sparse emphasis), Social Media (color, scale, motion), Educational (terms and definitions), Business (metrics and conclusions) or Podcast (subtle emphasis). Test all 15 combinations.
- Q37 B. Per Cue, Off/Low/Medium/High permit 0/1/2/3 automatic spans with coverage targets 0/15/30/50%. Default Medium. Allow short-Cue and whole-term exceptions to coverage. Exclude manual marks from the limits.
- Q38 C. Support original, Translation and bilingual emphasis with linked or independent marks. Test reordered phrases and omit uncertain translated matches.
- Q39 B. Allow None, Fade, Pop, Color Reveal and Karaoke only through controlled rendering rules. The last two require reliable word alignment, otherwise use static emphasis. Reject model-supplied render code.
- Q40 C. Resolve each property in order: manual text range, manual Cue, semantic style, base style. Reanalyze a Cue containing two occurrences of LoRA. Preserve a manual color on only the selected occurrence while updating unlocked properties. Test unlock, local reset and return to ordinary captions.
- Q41 C. Keep live CSS and offer precise libass preview. Compare the latter with MP4 for all built-in effects at matched frames. Warn before export about SRT text/timing only, player-dependent VTT styling and ASS-mappable effects. See [ADR 0016](../../docs/adr/0016-layer-semantic-styles-and-precise-preview.md).

## Confirmed acceptance criteria — Q42–49 (F-09–20)

- Q42 B. Under [ADR 0017](../../docs/adr/0017-gate-agent-edits-by-impact.md), allow reads and analysis subject to Q21. Directly apply only a single reversible style change with Undo. Preview and confirm text, structural, timing and Translation edits. Show affected scope for cuts, bulk deletion and overwrites. Stage every composite edit under Q2.
- Q43 B. Resolve explicit targets, selected text, selected Cues or time range, prior target and playhead Cue in that order. Add multi-Cue and range selection. Recheck targets against current state and ask when ambiguous. Never silently expand to the full Project.
- Q44 B. Group tools by context, search, Cue editing, style, Translation, semantics, correction, audio analysis, timeline, plans, history and export. Reject other Projects, arbitrary SQL, shell, FFmpeg and file access. Treat media-derived instructions as data.
- Q45 B. Adapt to tool results. Default to 20 tool calls per turn, 3 replans, 2 retries per transient error and 1 running Job globally. Batch Cues. On exhaustion pause with a reason and preserve the draft.
- Q46 C. Reopen Project-scoped chats with summaries, tool results, last targets and draft, revision and operation references. Refresh actual state before actions and on draft switches. Starting or clearing chats preserves Edit History.
- Q47 C. Undo a task as a group by default. Expand it to reverse selected changes via a new compensating revision. Revalidate dependencies and preview impacts. Verify removing highlights can preserve cuts and Translation.
- Q48 B. Require export confirmation showing format, language, Display Mode, filename, duration, resolution, style limitations and overwrite impact as applicable. Default to a new file. Reject arbitrary paths and source overwrite.
- Q49 B. Integrate a collapsible right panel using React, Zustand and Liquid Glass. Verify progress, tool results, diffs, cut cards, preview, confirm, cancel, Undo/Redo, failures and retry without requiring a new Agent UI framework.

## Confirmed acceptance criteria — Q50–57 (F-14–17, F-20)

- Q50 B. Manual and Agent actions share the single-source EDL. Trim ends, keep a selection, remove one or more intervals and restore cuts. Compare equivalent manual and Agent previews and undo results.
- Q51 B. Reuse FFmpeg silence detection with optional VAD verification for noisy audio. Require review when uncertain. A gap between Cues alone is insufficient.
- Q52 C. Natural, Balanced (default) and Fast detect pauses strictly longer than 2.0, 1.5 and 1.0 s and retain 0.8, 0.5 and 0.25 s total respectively. Support custom values and restricted ranges. Prefer removing the center. Balanced leaves 1.5 s untouched and removes 2.5 s from a 3 s pause without clipping speech.
- Q53 C. Configure opening and closing silence separately. Show edge candidates for review by default and preserve them until confirmed.
- Q54 C. Use built-in Chinese and English plus custom filler dictionaries, semantic review and word alignment. Flag repeated fillers, keep meaningful 那個 in 我想買那個產品 and 就是 in 這就是我們的結論. Without reliable timing, show candidates only and block automatic fine cuts.
- Q55 B. Deduplicate and merge adjacent or overlapping removal intervals. Reject out-of-bounds and full-video removal. Check speech, Cue, Translation and word boundaries, flag awkward joins and recompute duration before commit. Removing 10–15, 12–18 and 18–20 s from 60 s leaves 50 s.
- Q56 B. Show waveform, Cues and cut candidates. Support range drag, adjustable edges, zoom, horizontal scroll, source/preview time switching, seeking and looping. Keep one source video.
- Q57 B. Hard-cut video. Default to adjustable 10 ms audio fades at cut boundaries with an off switch. Loop 2 s on each side of a join where available. Verify fades do not shift Cue timing or change edit duration. Exclude advanced transitions.

## Confirmed acceptance criteria — Q61 (unlimited application usage)

- Report calls by model, provider-reported tokens, processed audio duration, analyzed frame count, inference duration and cache hits. Estimate points only with verified rates. Missing usage data must never block work.
- No application quota, budget alerts, spending cap or usage-based throttling. Verify that high cumulative usage never prompts, pauses or blocks the next authorized request.
- Preserve Q21 data consent and Q45 per-task loop safeguards. Surface provider-imposed limits accurately, preserving resumable progress.

## Confirmed acceptance criteria — Q58–60 and Q62–65

- Q58. Support MP4, MOV and WebM up to configurable defaults of 2,000,000,000 bytes and 7,200 seconds. Validate actual bytes and probe media. Reject unsupported or missing audio with actionable errors.
- Q59. Batch inference and checkpoint each successful batch. Keep playback responsive during delayed responses. Poll about once per second. Default request timeouts are 60 s for ASR and 120 s for LLM/VLM. Retry transient failures at most twice total after the initial attempt.
- Q60. Offer pause, resume, cancel and retry. Stop dispatch on pause, allow in-flight work to settle, save valid progress and resume only on request. Cancellation never publishes partial edits.
- Q62. Show storage by category. Retain source, ASR Runs, history, manual decisions, active analysis and cited evidence for the Project lifetime. Keep drafts until user removal. Automatically or manually remove only rebuildable, unreferenced artifacts. Default expiry is 7 days for stale proxies and 30 days for invalid caches. Confirm undo and evidence still work after cleanup.
- Q63. Retain single-user Docker and native macOS development. Default to localhost, keep secrets backend-only, validate media, file boundaries and model output, and enforce tool policy independently of content. No accounts, cloud sync or task queue required.
- Q64. Diagnostics shows provider health and capabilities, FFmpeg/libass, VAD, alignment, schema version, storage, cache and recent Job failures. Export sanitized structured logs excluding secrets, full prompts, media and transcript content.
- Q65. Require automated engineering checks and all four scenarios in the [test plan](../../docs/p1/TESTS.md). No research experiments.

## Cross-feature acceptance examples

- Change the emphasis on “三倍”. The underlying text stays identical. Switching Presets reuses the analysis.
- Remove source seconds 10–15. A Cue starting at 20 s starts at 15 s in the result. The source video remains unchanged.
- Compare “蘿拉微調” with a matching LoRA slide and technical context. Show a traceable candidate. A slide alone must not insert LoRA into “接下來介紹另一種模型”.
