# 41: Close the Assistant panel gaps left by #34

**What to build:** Finish the selection, concurrency and safety cases the first Assistant panel left out.

**Blocked by:** 34 Ask about the current Project in the Assistant panel

**Status:** needs-triage

**Spec and tests:** Q43 Q46 T9

- [ ] Add multi-Cue, text-range and time-range selection to CueList and send it as the Assistant `scope`. Today the panel only builds `cueIds` from search results.
- [ ] Serialize concurrent sends in one conversation: read the prior target and allocate `ordinal` inside the write transaction. Two simultaneous sends currently hit the `(conversationId, ordinal)` unique constraint and return 500.
- [ ] Let a follow-up pick from every hit of a multi-hit search, not only the first 20 references. Keep an "all" target after a draft or Cue change instead of discarding it.
- [ ] Test OCR-embedded instructions and cross-Project references in conversations (T9). Assert zero unauthorized operations.
- [ ] Confirm `player.video.currentTime` is Source Time while a cut preview plays. Fix the search seek and the sent `playheadUs` if it is not.
- [ ] Show the conversation summary in the chat picker. Today only the title appears.

## Comments

Collected from the code review of #34 (PR #37). Draft-owned Cue context waits until drafts carry Cue edits (#37 Agent composite edits).
