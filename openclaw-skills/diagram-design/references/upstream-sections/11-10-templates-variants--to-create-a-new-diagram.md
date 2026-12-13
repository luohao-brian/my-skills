<!-- GENERATED FILE: do not edit. Source: ../../upstream/SKILL.md -->

Source section: `To create a new diagram`

### To create a new diagram

1. Copy the variant closest to what you want (`assets/template.html` for minimal, `assets/template-full.html` for cards, `assets/template-motion.html` only when motion is requested, or `assets/template-explore.html` for an interactive document).
2. If behavior is load-bearing, choose a semantic pattern; then load the matching type reference linked in the visual-type guide.
3. Replace the eyebrow, h1, and SVG body. Replace `[diagram-slug]` with the file slug and fill `<title>` / `<desc>`.
4. If motion is requested, load `animation.md`; for exploration copy only the exploration controller; ordinary static diagrams use no script.
5. Check, then fix from the messages. From this skill's directory, run `python3 scripts/self_check.py <file>` and `python3 scripts/verify_geometry.py <file>`. Each finding names the parts by their labels, gives the measured overlap or distance in px, and says what to move where, for example `'API' (line 41) and 'Cache' overlap by 12x64px - move 'Cache' right 36px (to x=284)`. Apply each fix as written (move the box's text and its connectors with it), then run both again until they report nothing. You do not need the picture for this step.
6. Render and look. From this skill's directory, run `python3 scripts/export_png.py <file> <scratch-dir>/preview.png 1` into a temporary folder (scale `1`, so the preview is judged at real size), not beside the deliverable: this preview is not an export. Open the PNG and look for these defects: clipped or overlapping text; a label that sits away from its own connector; a connector crossing a box it does not attach to, or ending in empty space; stacked or converging connectors; uneven gaps between peers; a dense cluster beside an empty band; content cut at the viewBox edge; text too small to read at 100%. Name at least one defect, or say for each item why it does not apply; anything you would have to explain apologetically is a defect. Fix by restructuring before nudging coordinates: change the flow direction, regroup, shorten labels, merge parallel edges. Re-render after fixes, at most twice; when the image is ambiguous about geometry, trust `scripts/verify_geometry.py` over your eyes. If Playwright or its browser is missing, skip the step and write "automated checks passed; not visually reviewed" in your report.
7. Run the §9 taste gate.

---
