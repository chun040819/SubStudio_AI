# 07: Pause and recover background Jobs

**What to build:** See progress, pause, resume, cancel or retry long processing.

**Blocked by:** 01 Open and migrate SQLite Projects

**Status:** done

**Spec and tests:** Q4 Q59–60 T3

- [x] Run one Job globally. Poll about once per second and checkpoint completed batches.
- [x] On restart show Interrupted with resume and discard. Cancel suppresses late publication.
- [x] Test delayed responses and restart mid-batch. Completed batches are reused only after user resume.

## Comments

The Workspace can pause, resume, cancel, discard or retry a Job. Successful inference batches are saved for the same Job. Resume checks the saved Project revision and provider settings before reusing work. Job controls leave existing Draft Edit Plans intact. Binding a Job to a destination draft is tracked in #08.
