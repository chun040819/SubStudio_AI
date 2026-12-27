# Use Liquid Glass UI for shared controls

**Superseded by [ADR 0018](./0018-solid-native-controls-with-section-navigation.md).**

We vendor the official Liquid Glass UI v3.2 controls from its [shadcn registry](https://liquidglass.onemorethink.dev/docs/installation) for the dark interface. Keeping the upstream WebGL2 renderer intact gives us its shared glass material, interaction behavior, and CSS fallback. The dialog, menu, and segmented control use the version of UI SDK pinned by the registry (`0.1.0-beta.13`).

## Considered options

Applying translucent CSS to the old controls would avoid a beta dependency. We chose upstream components to use the library's actual refraction and interaction behavior, with native inputs for Cue editing, subtitle style, and video playback where continuity matters.

## Consequences

Update vendored files as a set and customize through the public props and classes. App lint excludes upstream source. Check keyboard interactions, reduced motion, and operation without WebGL2 when upgrading. Subtitle rendering remains governed by [ADR 0001](./0001-css-overlay-preview-with-ass-export.md).
