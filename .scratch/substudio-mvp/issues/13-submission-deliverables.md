# 13: Submission deliverables

**What to build:** The project is ready to hand in: measured against acceptance scenarios, documented in English, demoed, and public on GitHub.

**Blocked by:** #09, #10

**Status:** resolved

- [x] 30-min real video run: total time measured, 5-point timing spot-check, Chunk/snap parameters tuned (scenario B)
- [x] Scenarios A and C verified manually with real videos; results recorded
- [x] English README following https://github.com/dr-chenglung/term-project-guide: setup (`uv`, `npm`, `ffmpeg-full`), architecture diagram, ≥3 screenshots, models/tools/references, test results, known limitations
- [x] ≤3 min English demo video, subtitled with SubStudio itself
- [x] Dependency lists, `.env.example`, `.gitignore` verified; no secrets committed
- [x] Public GitHub repo created and pushed after confirmation

## Comments

See [acceptance evidence](../../../docs/ACCEPTANCE.md). Scenario B met the speed target and exported SRT. Four of five timing checks passed under both tried configurations. The current default missed one proportional split by 9 ms against the published reference.

The [public repository](https://github.com/chun040819/SubStudio_AI) was published after confirmation. The demo is available as an MP4 download from the README.

Closed with scenario B accepted as-is: the 30-minute run met the ≤15 min target (25.3 s) and exported SRT, and four of five spot checks passed. The one miss, a proportional split at 916.14 s, was 1.009 s off against a 1.0 s limit. No further Chunk/snap tuning is planned for the MVP; the 8 s cut window and 1.5 s snap defaults stay.
