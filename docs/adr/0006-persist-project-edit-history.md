# Persist Project edit history across restarts

P1 keeps one durable history of committed manual and Agent edits per Project so users can undo and redo changes after reopening the editor or restarting Docker. Each committed change gets a distinct Project revision, and a composite Agent task can be undone as a group. Keep the source video and original ASR intact throughout the Project's lifetime.

## Considered Options

Saving only the latest state loses recovery across sessions. A branching version tree adds navigation and storage complexity beyond the requested sequential recovery.
