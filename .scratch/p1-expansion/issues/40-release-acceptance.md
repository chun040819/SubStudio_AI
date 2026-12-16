# 40: Verify and document the P1 release

**What to build:** Reproduce the full bilingual workflow on local macOS and Docker and publish accurate setup and verification instructions in the project README.

**Blocked by:** 03 Protect local deployment and media imports; 10 Compare and apply independent ASR Runs; 38 Reverse selected edits and confirm Agent exports; 39 Inspect diagnostics and reclaim storage

**Status:** done

**Spec and tests:** Q32 Q65 T1–12

- [x] Run backend tests and type checks, frontend build, lint and browser flows, Docker regression, recovery, security and decoded render checks. Record actual evidence, versions and failures.
- [x] Demonstrate LoRA correction, semantic emphasis, confirmed compound editing with export and Undo, and a slide-only term that must never be inserted.
- [x] Distinguish fixtures from live school API evidence. Document unsupported capabilities and unresolved skips. Exclude research experiments and model benchmarks.

## Comments

Recorded in docs/RELEASE.md. Browser E2E, live school API, and the T8 decoded-frame demo remain documented as not run.
