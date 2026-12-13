<!-- GENERATED FILE: do not edit. Source: ../../upstream/SKILL.md -->

Source section: `Exporting to PNG / SVG / PDF`

### Exporting to PNG / SVG / PDF

When the user asks to export, save, rasterize, or convert a generated diagram to `.png`, `.svg`, or `.pdf`, load [`references/export.md`](../../upstream/references/export.md) and follow the procedure there. Run the packaged helpers `scripts/export_svg.py`, `scripts/export_png.py`, and `scripts/export_pdf.py`; the reference owns their arguments and availability checks. All three formats deliver the diagram only (the `<svg>` node) by default — editorial wrappers like cards and headers are dropped unless `--full-page` is requested for PDF. Export is **manual** — never produce export files unprompted. The scratch preview from the render-and-look step (§10) is not an export: it stays in a temporary folder.

For an imported diagram, pixel dimensions come from the `viewBox` × scale factor, so its size decision belongs to §11, not to export. For any diagram that needs an exact frame (an OG card or a slide image), see [`export.md` § Sizing the export](../../upstream/references/export.md).

---
