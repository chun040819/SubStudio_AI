# P1 release verification

Recorded 2026-12-15 on top of commit `6691820` (#39), including the test fix in the same change. Every result below was observed in this run unless marked otherwise.

## Environment

| Item | Version |
| --- | --- |
| Host | macOS 27.3 (Darwin, arm64) |
| Docker / Compose | 29.9.2 / 5.8.0 |
| Docker image | Python 3.12 (trixie), ffmpeg 7.1.6 with libass, espeak-ng |
| Local tools | uv 0.13.15, Node 26.15.0, TypeScript 7.0.2, Vite 8.4.2 |

## Results

| Check | Command | Result |
| --- | --- | --- |
| Backend tests, Docker | `docker compose --profile test run --rm --build test` | First run: 591 passed, 3 failed (a test read the nonexistent `client.app.state.store`; fixed). Re-run on 2026-12-16 after the gap fixes below: **600 passed, 0 failed**, including the real-FFmpeg render tests. |
| Backend tests, macOS | `cd backend && uv run --locked pytest` | 566 passed, 33 skipped (2026-12-16). The skips are real-FFmpeg render tests that need a libass build, which the host ffmpeg lacks. Docker runs them. |
| Type check | `cd backend && uv run --locked pyright` | **0 errors, 0 warnings.** The 21 errors found on 2026-12-15 (Optional narrowing, dict/list typing, `Target`/`DisplayMode` literals) were fixed with no behavior change. |
| Frontend build | `cd frontend && npm ci && npm run build` | Passes. Vite warns that one chunk exceeds 500 kB. |
| Frontend lint | `npm run lint` | 0 errors, 9 warnings (`react/set-state-in-effect` in `CorrectionReview`, `ASRReview`, `TimelineEditor` and others). |
| Liquid Glass UI smoke check | headless Chrome (Playwright, ad hoc script, not committed) against the Docker image, 2026-12-16 | Home, editor, Generate dialog (glass select opens inside the dialog), style panel (tabs, sliders, checkbox) render with no page errors at 1440×900 and 1500×1200. Backend suite re-run after the UI change: 600 passed. |
| Browser flows | none | **Not run as a suite.** No browser E2E command exists yet (test plan calls it a future deliverable). Stateful UI flows, keyboard navigation, both interface languages and multi-select have no automated browser coverage. |
| Live school API | none | **Not run.** No credentials were used. Every provider response in the suites is a fixture or gateway double. They prove our request and response handling, not school API support. |
| 45 s and 30 min timings | none | Not repeated. The figures in [ACCEPTANCE.md](ACCEPTANCE.md) are from the MVP and used the live gateway. |

## Four demonstrations (fixtures, not live)

Each runs against generated media and a fake gateway. The misrecognition is an injected, labeled fixture.

1. **Correction (LoRA).** `tests/test_corrections.py`: slide evidence supports replacing 蘿拉 with LoRA, a batch is one revision, undo restores every Cue, and the original ASR Run stays retrievable (`tests/test_asr_runs.py`).
2. **Semantics.** `tests/test_semantics.py`, `tests/test_semantic_styles.py`, `tests/test_effects.py`: number outranks term, restyling and effect switching make zero provider calls, and Resegmentation leaves Cue text unchanged. Decoded-frame comparison with the precise preview (T8) was not run as a demonstration.
3. **Agent compound edit.** `tests/test_agent_plan.py::test_a_compound_plan_is_staged_reviewed_then_committed_and_undone_once` and `tests/test_agent_reversal.py` cover staging, candidate deselection, one commit, export confirmation, and undo. `tests/test_agent_reversal.py::test_a_compound_edit_spans_three_tool_families_and_is_undone_after_a_restart` now reopens the app, undoes the whole task in one step and redoes it, and asserts the plan spans three tool families (`find_pauses`, `translate_cues`, `highlight_terms`).
4. **Negative evidence.** `tests/test_corrections.py::test_unrelated_transformer_slide_cannot_justify_correcting_laura` and `test_an_unrelated_slide_cannot_justify_a_replacement`: an unrelated slide term is never inserted.

## Unsupported or unresolved

- Frontend lint still reports 9 `react/set-state-in-effect` and `only-export-components` warnings. They are not refactored without browser coverage, which could change behavior unseen.
- The full bilingual workflow was not reproduced on macOS or Docker, and recovery, security and operations suites (T1, T12) have no separate evidence beyond the unit tests in the passing suite.
- No browser automation (no E2E command); no live-API evidence for P1 features. Decoded-frame comparison of the precise preview with burn-in (T8) is not a recorded demonstration.
- 33 tests skip on hosts without libass; run the Docker suite for full coverage.
- Out of scope per spec Q32 (no research experiments): research experiments, model benchmarks, CER/WER reports.
