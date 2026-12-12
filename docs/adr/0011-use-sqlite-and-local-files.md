# Store P1 structured state in SQLite and large assets on disk

Use SQLite for revision checks, atomic commits, history, drafts, Job Checkpoints and analysis records. Keep media, raw ASR responses, large analysis artifacts and exports on the existing local data volume. This gives the single-user application transactional updates without adding a database service to the deployment in [ADR 0004](0004-run-in-one-docker-image.md).

## One database per Project

Keep each Project's project.db and media assets together in its existing directory. This isolates database damage and allows independent backup and transfer. A shared database would simplify listing and schema upgrades, but a separate global catalog would add another source of state to reconcile.

## Migrate legacy Projects on first open

Keep JSON Projects visible on Home and migrate only the Project opened. Back up the JSON, validate a temporary database before activation and preserve the original on failure. This isolates migration failures and avoids startup work for unopened Projects. The imported state starts the history because prior edits cannot be reconstructed reliably.

## Consequences

Keep model inference and rendering outside short write transactions. A SQLite rollback cannot undo file writes, so recovery must account for incomplete assets and unreferenced files.

## Considered options

Extending JSON would require coordinating concurrent read-modify-write operations and crash recovery ourselves. PostgreSQL adds a service that the current single-user workflow does not require.
