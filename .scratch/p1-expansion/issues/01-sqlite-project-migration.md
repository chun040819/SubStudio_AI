# 01: Open and migrate SQLite Projects

**What to build:** Create and reopen independent Projects from Home.

**Blocked by:** None (can start immediately)

**Status:** done

**Spec and tests:** Q8–11 T1

- [x] List legacy Projects without migrating them. Back up JSON and validate a temporary database on first open.
- [x] Preserve media, IDs, flags and styles without inventing history or making external calls.
- [x] Interrupt migration and retry twice. Verify one Imported Revision and isolation of damaged Projects.

## Comments

Implemented: `projectdb.py` (schema v1: project, asset, revision, operation, history_cursor, cue, translation), `migration.py` (first-open import), `POST /api/projects/{id}/open`. New Projects are created directly as `project.db`. Until #04, legacy PUT edits rewrite the head revision in place; revision commits are not yet implemented.
