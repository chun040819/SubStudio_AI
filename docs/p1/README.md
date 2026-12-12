# SubStudio AI P1 — product requirements and engineering handoff

A creator working on one local video can check a suspected transcription error against a slide, emphasize the corrected term, then use a natural-language request to shorten pauses and prepare bilingual output. The creator can inspect every consequential change and recover the prior edit after restarting.

## Reading order

1. [Confirmed behaviors Q1–Q65](../../.scratch/p1-expansion/spec.md) and [vocabulary](../../GLOSSARY.md)
2. [Architecture, processing and errors](ARCHITECTURE.md) and [data model](DATA.md)
3. [HTTP contract](API.md), [Agent tools](TOOLS.md) and [editor UX](UI.md)
4. [Implementation sequence](PLAN.md) and [release tests](TESTS.md)

The interview settles behavior. ADRs 0006–0017 in [the decision log](../adr/) explain structural choices. Schema names, routes, wire formats, tool identifiers, transaction mechanics and test fixtures below are engineering defaults selected for handoff. They describe future work. The [MVP architecture](../ARCHITECTURE.md) documents the starting point. P1 takes precedence on changed behavior.

## User outcomes and traceability

| Scope | Required outcome | Decisions | Release tests |
|---|---|---|---|
| Shared Project | Recover manual work, drafts and evidence across restarts | Q1–14 | T1–T4 |
| P1-03 F-21–F-25 | Capture time-linked evidence and use a portable glossary | Q19–28 | T5, T6 |
| P1-03 F-26–F-30 | Review, protect, compare and undo corrections | Q11–12, Q29–31 | T2, T6 |
| P1-01 F-01–F-04 | Identify concepts, rank phrases, segment losslessly and render allowed styles | Q33–36 | T7 |
| P1-01 F-05–F-08 | Restyle bilingual text, control density and preserve manual spans | Q15, Q37–41 | T7, T8 |
| P1-02 F-09–F-14 | Resolve requests, show plans, validate tools and require approval | Q2–7, Q23, Q42–45 | T3, T9 |
| P1-02 F-15–F-17 | Preview and apply single-source edits with synchronized captions | Q13–18, Q50–57 | T4, T10 |
| P1-02 F-18–F-20 | Recover conversations, undo tasks and confirm exports | Q1, Q46–49 | T1, T9, T11 |
| Operations | Local deployment, responsive Jobs, privacy and durability | Q58–65 | T5, T11, T12 |

Q32 explicitly removes F-31 and research deliverables. Preserve MVP translation, AI Polish, display modes, languages and exports. Keep P2/P3, multitrack editing and cloud collaboration outside the release. No app-level AI usage budget or threshold alerts. Task safety limits remain independent of consumption.

## Integration risks

The school alias Nkust is user-confirmed. Gateway image transport, native tools, structured output and usable OCR coordinates require verification. No alignment vendor, VAD implementation or secondary OCR service has been selected. Do not send user data during capability discovery. Track unsupported and unverified features separately. A fallback demonstration cannot certify a missing required capability.
