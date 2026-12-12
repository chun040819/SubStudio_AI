# 03: Protect local deployment and media imports

**What to build:** Run locally and receive actionable media validation errors.

**Blocked by:** None (can start immediately)

**Status:** ready-for-agent

**Spec and tests:** Q58 Q63 T12

- [ ] Bind Docker to localhost by default and retain macOS development. Probe actual MP4, MOV and WebM media with audio.
- [ ] Enforce configurable 2,000,000,000 byte and 7,200 second defaults even without declared length.
- [ ] Test boundaries, spoofed types, missing audio, traversal and escaping symlinks. Leave no partial Project.
