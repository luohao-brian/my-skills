<!-- GENERATED FILE: do not edit. Source: ../../upstream/SKILL.md -->

Source section: `10. Templates & Variants`

## 10. Templates & Variants

Every diagram ships in three variants (see `assets/`):

| Variant | File pattern | When to use |
|---|---|---|
| **Minimal light** (default) | `assets/template.html`, `example-<type>.html` | Screenshot-ready. Diagram + title. Warm paper. |
| **Minimal dark** | `assets/template-dark.html`, `example-<type>-dark.html` | Dark mode sites, slides, high-contrast posts. |
| **Full editorial** | `assets/template-full.html`, `example-<type>-full.html` | Long-form posts where the diagram is the hero. |
| **Consultant special** (quadrant only) | `example-quadrant-consultant.html` | BCG/McKinsey-style 2×2 scenario matrix. See [type-quadrant.md](../../upstream/references/type-quadrant.md#consultant-special-22-scenario-matrix). |

**Sketchy variant** (optional, applied to any of the above): a hand-drawn stroke filter for essays, not technical docs. See [primitive-sketchy.md](../../upstream/references/primitive-sketchy.md).

**Terminal variant** (optional, replaces any of the above): CLI-window chrome for dev-tool posts. Start from `assets/template-terminal.html` and follow [primitive-terminal.md](../../upstream/references/primitive-terminal.md); examples are named `example-<type>-terminal.html`. Not brand-tokenized, so skip it for onboarded output.

**Interactive document** (Architecture or Data flow, on request). For “interactive topology” or “explore connections”, start with [the exploration template](../../upstream/assets/template-explore.html). It is a complete single-file example. Keep its controller verbatim. Preserve the template’s light/dark theme switch and readable print palette when applying a project skin. Size each node for its longest rendered label plus icon and side padding. Use its rounded shape for keyboard focus and check narrow screens with the longest real names. Map role icons to component functions and match each filter’s color and line pattern to its connectors. Group runtime boundaries only when the source supports them. Use one `data-explore-root` containing one graph. Give each service group a unique `data-node` key; wrap each arrow and its label in one group with `data-from`, `data-to`, and `data-kind`. The endpoints must match node keys and every kind must have a labeled filter. Copy the template's filter, status, reset, and service-detail markup and adapt their labels to the reader's language. Keep details visible in the document and use only relationships established by the source. When generating from a project folder, derive nodes and links from the supplied code and documentation and omit secrets and environment files. Check hover, keyboard focus, pinning, following a neighbor, clearing the selection, and filtering. With JavaScript disabled or in print, verify that the complete graph and details remain readable.

**Animation** (optional presentation layer) — see [animation.md](../../upstream/references/animation.md). Modes are `none` (default), `reveal`, `step`, and `loop`; motion never changes the static meaning or raises the complexity budget.
