# Keep alternative drafts with linear Project history

Users can compare independent Draft Edit Plans within one Project while editing at most one at a time. This preserves alternatives without branching committed history or requiring concurrent Jobs. Committing one draft makes the others stale and subject to dependency checks before reuse.

## Draft isolation during background work

A running draft Job stays bound to its original Project, draft and base Project Revision even when the user switches drafts. Lock only that draft against manual edits so users can edit another draft without waiting. Keep the single running Job limit and route results only to the originating draft.

Another draft may commit while the Job runs. Keep the Job's inputs fixed at its base revision so one run cannot mix revisions. On completion, validate results against the latest committed revision under [ADR 0008](0008-share-dependency-invalidation.md) and require a fresh preview and confirmation if the revision changed.
