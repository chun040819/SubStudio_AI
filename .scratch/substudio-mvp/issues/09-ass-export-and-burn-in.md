# 09: ASS export and burn-in MP4

**What to build:** The user downloads an ASS file carrying the Subtitle Style and exports an MP4 with subtitles burned in that looks like the preview, with render progress. Spec stories 70, 73–77.

**Blocked by:** #08

**Status:** ready-for-agent

- [ ] ASS generator: `PlayResX/Y` = source resolution, sizes/margins from % of height, Outline → `BorderStyle=1`, Box → `BorderStyle=3`, bilingual = one Dialogue with two named styles via `\N{\r…}`, Display Mode respected
- [ ] ASS download identical to the ASS used for burn-in
- [ ] Render Job: libx264 crf 20 veryfast yuv420p, AAC 192k, source resolution, libass `fontsdir` = bundled fonts; progress from `-progress out_time / duration`
- [ ] Rendered MP4 downloadable from the UI
- [ ] Clear error when ffmpeg lacks the `subtitles` filter
- [ ] Tests (real ffmpeg): ASS contains expected styles/events per mode; rendered MP4 is valid with source width/height and duration within tolerance for portrait and landscape fixtures
