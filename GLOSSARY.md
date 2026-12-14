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

**ASR Run**:
A single transcription of a **Project**'s source audio. A later run has its own results and cannot establish what an earlier run produced.

**Visual Evidence**:
Text or visual context observed in a source frame at a known **Source Time**. It can support a **Correction Candidate** but cannot establish what was spoken on its own.

**Project Glossary**:
A **Project**'s collection of preferred spellings, aliases and common misrecognitions used to assess **Correction Candidates** in context.

**Correction Candidate**:
A proposed change to a specific passage of spoken text, with evidence that speech recognition misheard it. Unlike **AI Polish**, it addresses transcription accuracy.

**Semantic Highlight**:
Visual emphasis on a specific occurrence of meaningful text in a **Cue**. It leaves the wording unchanged.

**Resegmentation**:
Redrawing **Cue** boundaries, previewed before applying, without changing any words.
_Avoid_: Re-shaping, re-chunking

**Reading Limits**:
The per-line, per-second and duration bounds that **Resegmentation** aims for. They are targets; exact text and legal timing come first.

**Protected Text**:
One exact occurrence of text inside a **Cue**, bound to its position and content, that corrections and rewrites must leave unchanged. Other occurrences of the same words stay editable. When an edit makes its position ambiguous it is flagged and protects nothing until the user unlocks it.

### Timeline

**Source Time**:
Position in the uncut source video of a **Project**.

**Preview Time**:
Position in the currently previewed edit after cuts.

**Edit Decision List (EDL)**:
The sequence of retained source intervals that determines how **Source Time** maps to **Preview Time**.

**Cut Candidate**:
A proposed interval to remove from the video. Users can adjust or reject it before confirming an edit.

**Retained Pause**:
The total silence left on both sides of a cut that shortens a pause.

**Word Alignment**:
The correspondence between spoken words in a **Cue** and their intervals in **Source Time**.

**Word Effect**:
A named, fixed-catalogue animation (None, Fade, Pop, Color Reveal, Karaoke) on an emphasised span. Color Reveal and Karaoke follow speech and need reliable **Word Alignment**; without it the span keeps static emphasis. Never CSS or ASS supplied by a model or client.

### Workflow

**Project**:
One source video plus everything derived from it (subtitles, translation, style, exports). One video per project.
_Avoid_: Workspace, session, file

**Project Revision**:
An identifiable state of a **Project** after a committed change.

**Imported Revision**:
The first **Project Revision** of a migrated **Project**. Its **Cues** may already include manual edits.

**Edit History**:
The ordered record of committed changes to a **Project**, including manual edits and Agent tasks that users can undo or redo together.

**Agent Task**:
A user's editing request and the related actions the Editing Agent takes to fulfill it. A single task may involve several edits reviewed together.

**Draft Edit Plan**:
A proposed set of related Agent edits based on a specific **Project Revision**. Users can preview and revise it before committing the changes together.

**Base Revision**:
The **Project Revision** whose content a **Draft Edit Plan** or **Job** uses as its starting point.

**Active Draft**:
The **Draft Edit Plan** currently selected for editing in a **Project**. A **Job** may still be running on a different draft.

**Stale Edit Plan**:
A **Draft Edit Plan** based on a **Project Revision** that is no longer current. Some proposed changes may still be valid.

**Job**:
One long-running backend task on a Project (transcribe, translate, polish, render), with status and progress.
_Avoid_: Task, process, worker

**Job Checkpoint**:
A saved point in a **Job** that identifies completed work and where processing can resume after an interruption.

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
The base appearance of a **Project**'s **Cues**, including font, placement, alignment, order, decoration and per-row size and color.
_Avoid_: Theme, format, template

**Preset**:
A named, built-in Subtitle Style the user starts from (Short-form, Lecture, Cinema).
_Avoid_: Template, theme

**Semantic Style**:
Rules for presenting **Semantic Highlights** on top of a **Subtitle Style**. The same emphasis can look different in a lecture and a short video.

**Outline / Box**:
Mutually exclusive text-background treatments: a stroke around glyphs, or an opaque/translucent rectangle behind the text.
_Avoid_: Border, shadow, highlight
