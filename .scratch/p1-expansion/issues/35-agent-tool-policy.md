# 35: Run validated single-step Agent edits

**What to build:** Ask for a scoped style change or preview a Cue edit through the same controlled tools.

**Blocked by:** 06 Preview and commit a draft atomically; 34 Ask about the current Project in the Assistant panel

**Status:** done

**Spec and tests:** Q23 Q42–45 T9

- [x] Validate both native calls and JSON fallback against one registry. Resolve explicit scope, selection, prior target then playhead and ask on ambiguity.
- [x] Allow reads subject to consent and one reversible style edit with Undo. Require confirmation for consequential edits. Keep approval authority in the UI.
- [x] Test malformed calls, injected instructions, cross-Project access and arbitrary commands. Report actual failures and never replay edits through fallback.

## Comments

`backend/app/agent.py` holds the registry. `POST /conversations/{id}/tool-calls` takes a native `call` or JSON-fallback `raw`; both become one `{callId, tool, args}` object checked by the same schemas, so they cannot disagree. Implemented: `project_context`, `query_cues`, `edit_style`, `edit_cues` (`replace`). Targets resolve through the #34 Q43 order and ask instead of widening.

Policy per ADR 0017: reads run (topic search checks the `subtitleText` grant first); one `set` of one style property on one Cue applies as a single Undo step; every other edit returns `needsApproval` with its change and a revision-bound digest and writes nothing. Approval and commit stay UI-only; staging into a draft waits for #37, so `edit_cues` has no way to apply yet. A `callId` runs once, so a failed or replayed call is never re-executed through the fallback.

Left for later: the model-driven loop and its Q45 limits (20 calls, 3 replans, retries), the other registry tools, the frontend, and `row` on `edit_style` (the Cue-level style has no per-row form).
