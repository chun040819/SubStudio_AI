# 35: Run validated single-step Agent edits

**What to build:** Ask for a scoped style change or preview a Cue edit through the same controlled tools.

**Blocked by:** 06 Preview and commit a draft atomically; 34 Ask about the current Project in the Assistant panel

**Status:** ready-for-agent

**Spec and tests:** Q23 Q42–45 T9

- [ ] Validate both native calls and JSON fallback against one registry. Resolve explicit scope, selection, prior target then playhead and ask on ambiguity.
- [ ] Allow reads subject to consent and one reversible style edit with Undo. Require confirmation for consequential edits. Keep approval authority in the UI.
- [ ] Test malformed calls, injected instructions, cross-Project access and arbitrary commands. Report actual failures and never replay edits through fallback.
