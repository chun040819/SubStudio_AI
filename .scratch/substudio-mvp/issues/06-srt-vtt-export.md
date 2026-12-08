# 06: SRT / VTT export (Original)

**What to build:** The user downloads SRT and VTT files of the original Cues with a meaningful filename. Spec stories 68–69, 72.

**Blocked by:** #02

**Status:** resolved

- [x] Export endpoint returns SRT and VTT for Display Mode `original`
- [x] Filename `<project>.<lang>.srt|vtt`
- [x] Export menu in the top bar
- [x] Tests: SRT/VTT content matches Cues (numbering, timestamp format, ordering); empty Cue list exports a valid empty file

## Comments

- Implemented on integration/mvp-04-06 (commits 5f8cf8c, 39d4825, c5a3a01, review fixes dcdf672)
