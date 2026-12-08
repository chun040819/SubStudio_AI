# Preview with CSS overlay, export with ASS + libass

Live preview renders subtitles as an HTML/CSS overlay on the `<video>` element; export generates ASS and burns it in with FFmpeg/libass. We accept "nearly identical" rather than pixel-identical output in exchange for low integration risk in a 1–2 day MVP.

To keep the two renderers aligned, the style model only contains properties that map exactly to both: font size as a fraction of video height, ASS `PlayResX/PlayResY` set to the source resolution, and the same bundled CJK font loaded by the browser and passed to libass via `fontsdir`.

## Considered Options

- **JASSUB (libass compiled to WASM) for preview**: pixel-identical to export, but adds a WASM worker, font loading, and ASS regeneration on every style tweak. Upgrade path if the CSS overlay drifts too far from export.
