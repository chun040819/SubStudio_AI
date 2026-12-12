# 07: Pause and recover background Jobs

**What to build:** See progress, pause, resume, cancel or retry long processing.

**Blocked by:** 01 Open and migrate SQLite Projects

**Status:** ready-for-agent

**Spec and tests:** Q4 Q59–60 T3

- [ ] Run one Job globally. Poll about once per second and checkpoint completed batches.
- [ ] On restart show Interrupted with resume and discard. Cancel suppresses late publication.
- [ ] Test delayed responses and restart mid-batch. Completed batches are reused only after user resume.
