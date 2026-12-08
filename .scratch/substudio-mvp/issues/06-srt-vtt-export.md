# 06: SRT / VTT export (Original)

**What to build:** The user downloads SRT and VTT files of the original Cues with a meaningful filename. Spec stories 68–69, 72.

**Blocked by:** #02

**Status:** ready-for-agent

- [ ] Export endpoint returns SRT and VTT for Display Mode `original`
- [ ] Filename `<project>.<lang>.srt|vtt`
- [ ] Export menu in the top bar
- [ ] Tests: SRT/VTT content matches Cues (numbering, timestamp format, ordering); empty Cue list exports a valid empty file
