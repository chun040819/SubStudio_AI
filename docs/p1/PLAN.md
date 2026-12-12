# P1 implementation sequence

Use the [acceptance ledger](../../.scratch/p1-expansion/spec.md) throughout. Each phase ends in a runnable vertical slice. Keep migrations, API models, editor types and fixtures in the same change as the behavior they support. Existing MVP commands are in [release verification](TESTS.md).

| Phase | Dependencies and work | Exit gate |
|---|---|---|
| 1A Project persistence | Capture legacy fixtures first. Extend projects.py, main.py and frontend API types. Implement schema, first-open migration, immutable ASR Runs, persistent history, revisions and draft transactions. Replace browser-only Undo authority | T1–T2. Open, edit, restart, undo and redo without external calls |
| 1B Jobs and providers | After 1A, evolve jobs.py and gateway.py with immutable inputs, safe cancellation, consent, usage and sanitized diagnostics. Probe Nkust using authorized synthetic samples. Record native versus fallback results | T3, T5. Demonstrate concurrent draft B commit and interrupted A recovery |
| 1C Timing foundation | After 1A, implement pure interval algebra, Cue lineage and Unicode anchors. Integrate optional alignment after 1B. Preserve segment-only fallback | T4 and span cases from T7 |
| 2 Correction | After phase 1, add frame extraction, deduplication, evidence, glossary import, candidates, review UI and invalidation. Keep AI Polish independent | T6 and demos 1, 4 |
| 3 Semantic captions | Use reviewed Cues, structured annotations, boundary validation, style layering, ASS mapping and precise previews | T7–T8 and demo 2 |
| 4A Editing | Integrate EDL with player, waveform, audio analysis, trim controls, proxies, FFmpeg export and subtitle projection | T10–T11, including an actual decoded output |
| 4B Assistant | Bind verified domain actions to the registry, chat state, bounded planner, risk gates, plan review and confirmation. Exercise both calling modes with doubles | T9 and demo 3 |
| 5 Release | Run regression, recovery, security, cleanup and Docker checks. Update user-facing README and record actual evidence separately from prior MVP results | All [release checks](TESTS.md) with no unexplained skips |

## Integration checkpoints

- Before selecting concrete alignment, VAD or OCR adapters, verify supported input formats, Traditional Chinese and mixed-script behavior, target-machine compatibility and permission requirements. Record unverified services as unavailable. No implicit paid provider switch.
- Confirm the school route can receive images, return grounded observations and support at least one validated Agent invocation mode. If image input is unavailable, keep text features usable and flag the visual demo as blocked until an authorized adapter passes.
- During migration preserve the old reader for unopened Projects. After successful activation use SQLite as the only write authority. Never dual-write.
- Do not add research evaluation, a new server process, a budget cap or a multitrack editor. Document capability gaps and engineering deviations in release notes.
