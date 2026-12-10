# SubStudio AI

Lightweight AI subtitle studio: turn a video's speech into timed, editable, optionally translated and styled subtitles, then export subtitle files or a burned-in video.

## Language

### Subtitles

**Cue**:
One on-screen subtitle entry: stable ID, start time, end time, original text, optional Translation.
_Avoid_: Segment, line, subtitle block, 字幕區段

**Chunk**:
A slice of the Project's audio sent to ASR in one request, cut at a silence point.
_Avoid_: Segment, part, split

### Workflow

**Project**:
One source video plus everything derived from it (subtitles, translation, style, exports). One video per project.
_Avoid_: Workspace, session, file

**Job**:
One long-running backend task on a Project (transcribe, translate, polish, render), with status and progress.
_Avoid_: Task, process, worker

**Interface Language**:
The language of SubStudio AI's controls, prompts, and status messages: Traditional Chinese (Taiwan) or English. It is independent of the source language, the target language of a **Translation**, and the **Display Mode**.

**Display Mode**:
Which text the viewer sees: Original, Translation, or Bilingual. A view choice only; switching it never regenerates text.
_Avoid_: Subtitle mode, language mode

**Translation**:
Target-language text attached to an existing Cue, keeping that Cue's identity and timing.
_Avoid_: Translated subtitle (implies a separate track with its own timing)

**Stale Translation**:
A Translation whose Cue's original text changed after it was produced. Kept, flagged, never silently overwritten.
_Avoid_: Outdated, dirty

**AI Polish**:
User-triggered LLM pass that suggests readability fixes to original text, per Cue, shown as a diff the user accepts or reverts. Never changes timing or Cue count.
_Avoid_: AI correction, auto-fix, proofreading

### Styling

**Subtitle Style**:
The full visual setting for a Project's Cues: shared font/position/alignment/order, an Outline-or-Box choice, and per-row size and color for original and Translation.
_Avoid_: Theme, format, template

**Preset**:
A named, built-in Subtitle Style the user starts from (Short-form, Lecture, Cinema).
_Avoid_: Template, theme

**Outline / Box**:
Mutually exclusive text-background treatments: a stroke around glyphs, or an opaque/translucent rectangle behind the text.
_Avoid_: Border, shadow, highlight
