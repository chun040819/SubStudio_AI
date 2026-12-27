# Use shadcn/ui for interface controls

**Superseded by [ADR 0019](./0019-solid-native-controls-with-section-navigation.md).**

Supersedes [ADR 0005](./0005-use-liquid-glass-for-interface-controls.md).

Every control comes from shadcn/ui (Radix primitives copied into `frontend/src/components/ui`), used directly at call sites rather than through app-specific button or dialog wrappers. Liquid Glass re-rasterized the page into WebGL each time a select, menu or dialog animated, which made common actions feel slow.

The interface follows the system light or dark scheme, with an override in the Settings menu. Colors are theme tokens in `src/index.css` (including `success`, `warning`, `info` and `stage`); components never use raw hues.

## Consequences

- Add controls with `npx shadcn@latest add <name>` and customize the copied file.
- Playback-driven UI subscribes to one shared frame clock (`lib/player.ts`) that runs only while the video plays.
- Long lists use the `defer-row` utility (`content-visibility: auto`) so off-screen rows skip layout.
