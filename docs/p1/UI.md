# P1 editor and review UX

Keep Traditional Chinese (Taiwan) and English controls using the existing interface language. Display Mode and translation target stay independent. Retain keyboard access, visible focus, text labels for color-coded states and the existing non-WebGL fallback.

| Surface | User action and feedback |
|---|---|
| Home | List migrated and legacy Projects together. Open shows migration progress, retry and recovery details. One unreadable Project cannot hide others |
| Generate | Choose language, Translation, correction, semantic analysis and optional alignment. Before external calls show destination and requested data categories, allow refusal and explain degraded behavior |
| Workspace | Keep video and controls above waveform and Cue editor. One navigation switches between Cues, AI tools, Style, Cutting and Export, and the address records the section. Header contains Project, save state, undo and redo, and Assistant. Narrow layouts use a tab bar and keep each section's state |
| Cue editor | Select text or multiple Cues. Show original, Translation, stale status, timing, importance and protected ranges. Expose add, delete, split, merge, retime, reanalyze and unlock. Do not silently extend scope |
| Run comparison | Group matched, split, merged and uncertain results. Show before/after text and timing. Allow selected application or confirmed full replacement |
| Correction review | Show highlighted diff, grade, reasons, source time, frame and region if available, OCR excerpt, replay source audio, accept/reject/edit/undo. Filter before batch acceptance and display exact count. Distinguish AI Polish |
| Semantic style | Base Preset plus semantic style, intensity, row linkage and animation. Allow span add/remove, per-property overrides, importance changes, clear and reset. Show static fallback when timing is unavailable |
| Timeline | Label current time base. Drag or enter start/end numerically. Zoom, scroll, seek and loop. Show candidate source, reason, start/end, retained silence, include toggle, before/after totals and boundary warnings |
| Assistant | Right panel shows scoped request, active target, steps, failures, plan cards and diff. Switch chats and drafts separately. Explicitly identify which draft owns a background Job |
| Preview and commit | Show original and edited durations, removal count, affected Cues and protected conflicts. Select all, subset or none. Changing selection invalidates approval. Offer precise preview, confirm and discard. Disable confirmation while stale or unresolved |
| History | Expand task groups. Preview dependent effects of partial undo. Show compensating action and restore options after restart |
| Export | Format, language, Display Mode, filename, resolution, duration, unsupported effects and overwrite warning. Confirm before starting. Show progress and download only when ready |
| Settings | Glossary editor and import/export, provider permissions, configured limits, diagnostics, usage totals without budget controls, storage and cleanup preview |

## Semantic behavior

Classify Cue role as Normal, Important, Highlight, Transition, Conclusion or Call to Action. Keep priority separate from role. Rank concepts, terminology, numbers, entities, comparison, conclusions, calls to action and contrast using surrounding context. Example: rank 三倍 above 推論速度. A normal Cue may have zero spans.

Use allowlisted font, size, color, bold, italic, Outline or Box, emphasis timing and animation. Keep the base style constraints for each row. Apply manual range overrides first. Off hides automatic emphasis while preserving manual edits. An explicit reset previews removal of manual settings. Show reasons and source references on demand.

## Job states

Always show owner, current step, completed units and available actions. Running offers pause/cancel. Pausing shows the pending checkpoint. Paused or interrupted offers resume/discard. Failed shows cause, valid completed steps, retry when safe and revision options. Cancelled cannot silently restart. A completed draft prompts review without switching away from the active draft.
