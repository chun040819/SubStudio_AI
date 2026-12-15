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
| Backend tests, Docker | `docker compose --profile test run --rm --build test` | First run: 591 passed, **3 failed**. All three were `test_render_job_exports_the_edit_with_captions_at_the_proxy_intervals` reading the nonexistent `client.app.state.store`. Fixed in the test; `tests/test_cut_render.py` then passed (20 passed). |
| Backend tests, macOS | `cd backend && uv run --locked pytest` | 561 passed, 33 skipped. The skips are real-FFmpeg render tests that need a libass build, which the host ffmpeg lacks. Docker runs them. |
| Type check | `cd backend && uv run --locked pyright` | **Fails: 21 errors, 0 warnings.** 16 are in `app/` (`evidence.py`, `corrections.py`, `agent_reversal.py`, `generate.py`, `glossary.py`, `main.py`, `translate.py`) and 5 in `tests/`. Unresolved. The earlier README claim that Pyright passed no longer holds. |
| Frontend build | `cd frontend && npm ci && npm run build` | Passes. Vite warns that one chunk exceeds 500 kB. |
| Frontend lint | `npm run lint` | 0 errors, 9 warnings (`react/set-state-in-effect` in `CorrectionReview`, `ASRReview`, `TimelineEditor` and others). |
| Browser flows | none | **Not run.** No browser E2E command exists yet (test plan calls it a future deliverable). Stateful UI flows, keyboard navigation, both interface languages and multi-select have no automated browser coverage. |
| Live school API | none | **Not run.** No credentials were used. Every provider response in the suites is a fixture or gateway double. They prove our request and response handling, not school API support. |
| 45 s and 30 min timings | none | Not repeated. The figures in [ACCEPTANCE.md](ACCEPTANCE.md) are from the MVP and used the live gateway. |

## Four demonstrations (fixtures, not live)

Each runs against generated media and a fake gateway. The misrecognition is an injected, labeled fixture.

1. **Correction (LoRA).** `tests/test_corrections.py`: slide evidence supports replacing 蘿拉 with LoRA, a batch is one revision, undo restores every Cue, and the original ASR Run stays retrievable (`tests/test_asr_runs.py`).
2. **Semantics.** `tests/test_semantics.py`, `tests/test_semantic_styles.py`, `tests/test_effects.py`: number outranks term, restyling and effect switching make zero provider calls, and Resegmentation leaves Cue text unchanged. Decoded-frame comparison with the precise preview (T8) was not run as a demonstration.
3. **Agent compound edit.** `tests/test_agent_plan.py::test_a_compound_plan_is_staged_reviewed_then_committed_and_undone_once` and `tests/test_agent_reversal.py` cover staging, candidate deselection, one commit, export confirmation, and undo. Undo after an app restart was **not** demonstrated here; no test in these files reopens the Project. Persistence across restarts (T1) is not cited as evidence. The "three or more tool families" check is also not evidenced.
4. **Negative evidence.** `tests/test_corrections.py::test_unrelated_transformer_slide_cannot_justify_correcting_laura` and `test_an_unrelated_slide_cannot_justify_a_replacement`: an unrelated slide term is never inserted.

## Unsupported or unresolved

- Pyright errors above.
- The full bilingual workflow was not reproduced on macOS or Docker, and recovery, security and operations suites (T1, T12) have no separate evidence beyond the unit tests in the passing suite.
- No browser automation; no live-API evidence for P1 features.
- 33 tests skip on hosts without libass; run the Docker suite for full coverage.
- Out of scope per spec Q32 (no research experiments): research experiments, model benchmarks, CER/WER reports.
