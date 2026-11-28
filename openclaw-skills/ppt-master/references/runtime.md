# Downstream Runtime Contract

Use the pinned upstream routes, authoring rules, quality checks, and export
commands. This runtime contract owns project directories, font target selection,
dependency discovery, Volcengine image routing, and Ark Agent Plan TTS.

## Mandatory load order

1. Read [`runtime-directory.md`](runtime-directory.md) before project creation or
   any command that resolves a project path.
2. Read [`runtime-fonts.md`](runtime-fonts.md) before typography planning or PPTX export.
3. Read [`runtime-dependencies.md`](runtime-dependencies.md) before invoking
   Python, a browser, image generation/search, TTS, or another runtime tool.

`{baseDir}` always means the absolute directory containing this Skill. An
upstream command beginning with `scripts/` resolves to `{baseDir}/scripts/`; an
upstream reference beginning with `templates/`, `references/`, or `workflows/`
resolves the same way. In upstream script help, `skills/ppt-master/` also refers
to `{baseDir}/`. Never infer the Skill path from CWD.

## Preview and PPTX inspection on Mac

Use the upstream live SVG editor during authoring and `svg_final/` for the
post-export visual preview. Check the PPTX package read-only for slide count,
notes, images, links, and theme font declarations. For a Mac-targeted deck,
open the PPTX in PowerPoint and inspect its slide canvas when native rendering
needs confirmation. Keep this a read-only inspection: PowerPoint's PDF export
to a new project folder triggers a macOS folder-access grant. Do not use that
export as a routine preview step. A CLI-rendered PDF may be useful for layout
inspection, but its font substitution does not establish Mac PowerPoint font
behavior.

## Failure reporting

Report the exact command and exit code, affected page/element when available,
whether the issue is blocking or advisory, artifacts not produced, and the
recovery action. Apply the selected upstream route's required checks and report
any unavailable capability at its affected stage.
