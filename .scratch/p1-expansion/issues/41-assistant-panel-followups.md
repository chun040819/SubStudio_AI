# 41: Close the Assistant panel gaps left by #34

**What to build:** Finish the selection, concurrency and safety cases the first Assistant panel left out.

**Blocked by:** 34 Ask about the current Project in the Assistant panel

**Status:** done

**Spec and tests:** Q43 Q46 T9

- [x] Add multi-Cue, text-range and time-range selection to CueList and send it as the Assistant `scope`. Today the panel only builds `cueIds` from search results.
- [x] Serialize concurrent sends in one conversation: read the prior target and allocate `ordinal` inside the write transaction. Two simultaneous sends currently hit the `(conversationId, ordinal)` unique constraint and return 500.
- [x] Let a follow-up pick from every hit of a multi-hit search, not only the first 20 references. Keep an "all" target after a draft or Cue change instead of discarding it.
- [x] Test OCR-embedded instructions and cross-Project references in conversations (T9). Assert zero unauthorized operations.
- [x] Confirm `player.video.currentTime` is Source Time while a cut preview plays. Fix the search seek and the sent `playheadUs` if it is not.
- [x] Show the conversation summary in the chat picker. Today only the title appears.

## Comments

Collected from the code review of #34 (PR #37). Draft-owned Cue context waits until drafts carry Cue edits (#37 Agent composite edits).

### Implementation notes (#41)

- Multi-Cue (checkbox), text-range and time-range selection already reached the `scope` through the CueList and Timeline; this ticket added "Select all Cues" (`{all: true}`). Selection is covered by the existing target-order test.
- `send_message` now reads the prior target, the previous draft and the next `ordinal` inside one `begin immediate` transaction. The Glossary is read before it because it shares the database file. A real `(conversationId, ordinal)` collision did not reproduce in the Docker suite; the unsafe part was the target read outside the write lock, which let a second send build on a stale target.
- `GET /conversations/{id}/target?after=&limit=` pages through every Cue of the stored target (search hits keep their excerpts). Ambiguous replies carry `candidateTotal`; the panel shows "Show more matches".
- A whole-Project (`all`) target is no longer dropped by a draft switch or Cue edits; it is re-resolved against the current Cues.
- `player.video` plays the original file and jumps over cuts by seeking, so its `currentTime` already is Source Time. `lib/player.ts` now names that (`sourceUs`, `seekSourceUs`); no behaviour fix was needed.
- The chat picker shows each conversation's summary after its title.
- T9: `test_ocr_text_and_foreign_references_in_a_conversation_authorize_nothing` drives a planner that obeys OCR-embedded instructions and Cue IDs of another Project; the Project, history and messages stay free of operations.
