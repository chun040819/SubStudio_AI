# Use solid native controls and one navigation level

This replaces [ADR 0005](./0005-use-liquid-glass-for-interface-controls.md). Interface controls are native HTML elements styled with Apple HIG tokens (`frontend/DESIGN.md`), with solid surfaces and no WebGL or background blur. The workspace shows one section at a time (Cues, AI tools, Style, Cutting, Export) beside the preview and timeline. The section is part of the address, so Back, reload and links work. The Assistant opens beside any section.

## Considered options

Keeping Liquid Glass and drawing fewer controls would have left a canvas per control and a beta dependency. shadcn/ui on Radix removes the canvases but still ships code for behaviour that `<dialog>`, `<details>` and `<select>` provide natively.

## Consequences

Measured in headless Chrome with a 4× slower CPU and a Project of 1,200 Cues, opening went from about 5.5 s to 0.5 s and playback from about 3 to 60 frames per second. The old Cue list drew 9,653 canvases.

- The interface follows the system's light or dark setting instead of always being dark.
- Only the chosen Cue shows its editing fields.
- Native menus look different on each operating system.
- Subtitle rendering remains governed by [ADR 0001](./0001-css-overlay-preview-with-ass-export.md).
