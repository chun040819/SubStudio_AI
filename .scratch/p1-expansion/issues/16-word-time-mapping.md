# 16: Project aligned words across cuts

**What to build:** Keep words synchronized when cuts split Cues.

**Blocked by:** 14 Align verified speech to words; 15 Synchronize Cues and Translations after cuts

**Status:** ready-for-agent

**Spec and tests:** Q13 Q16 T4

- [ ] Map retained word intervals through the EDL and preserve source anchors for timed emphasis.
- [ ] Split reliable aligned text once. Escalate partial words and uncertain matches for review.
- [ ] Test exact joins, repeated cuts and Undo. No lost or duplicated retained speech.
