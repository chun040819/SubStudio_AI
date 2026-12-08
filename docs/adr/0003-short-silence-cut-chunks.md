# Chunk audio into ≤25 s pieces cut at silence

Audio is split client-side into Chunks of at most ~25 s, cut at the longest silence near the limit, and each Chunk is a separate ASR request (≤4 concurrent). Cue boundaries are then snapped to speech onset/offset from the same `silencedetect` pass. This looks wasteful (~80–100 requests for 30 min), but probing showed the iAI `Asr` model internally works in 30 s windows: on whole 5–30 min files, segment starts snap to 30 s multiples, long stretches collapse into one segment, text is dropped or truncated, and the last segment ends past the audio duration. Within a single ≤30 s request, timestamps were accurate to within ~1 s. Requests are fast (~0.5 s each; 30 min of audio in one request took 25 s), so many small requests cost little.

## Considered Options

- **Whole file / 5-minute Chunks**: fewest requests, but inherits the server's broken 30 s-window stitching.
- **One request per VAD utterance**: most precise boundaries, but hundreds of requests and less linguistic context per request.
