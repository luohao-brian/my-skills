<!-- GENERATED FILE: do not edit. Source: ../../upstream/SKILL.md -->

Source section: `12. Output`

## 12. Output

Always produce a single self-contained `.html` file:

- Embedded CSS (no external except Google Fonts)
- Inline SVG (no external images)
- Static by default; one pinned inline controller for requested motion or connection exploration

Renders correctly in any modern browser. Motion-enabled output must render its complete meaning without JavaScript; under `prefers-reduced-motion: reduce` it shows the complete static frame and hides/disables playback controls.
