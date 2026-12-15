# Layer semantic styles over existing Presets and offer precise preview

Keep semantic annotations independent of presentation so users can switch emphasis and combine any base Preset with any Semantic Style without another inference. Preserve manual overrides per property and text range. Extend [ADR 0001](0001-css-overlay-preview-with-ass-export.md) with on-demand libass preview using the export inputs, retaining CSS for responsive editing because animated spans may render differently.

The workspace renders a source clip of up to six seconds around the playhead on demand. The clip and the MP4 job use the same ASS events, bundled fonts and FFmpeg filter. Seeking happens after the subtitle filter so animation uses source time even when the clip begins inside a Cue.

Live CSS follows the same span selection and timing. Browser line breaking, boxes, glyph spacing and animation can differ. CSS uses a gradient for Color Reveal, while ASS transitions the span's foreground color. Karaoke uses aligned source words. A translation without its own verified timings keeps static emphasis for speech-driven effects.
