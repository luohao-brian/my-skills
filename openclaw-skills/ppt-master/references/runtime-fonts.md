# Font Target

Choose the PPTX delivery target before typography planning. An explicit user or
template target takes priority: set `PPT_MASTER_FONT_TARGET=mac` or `windows` in
the export process. When unset or `auto`, macOS selects `mac`; Windows and Linux
select `windows`. Linux's default keeps the upstream Windows PowerPoint target.

For a Chinese sans-serif deck without a supplied typeface, use `Arial` for Latin
text and `PingFang SC` for Chinese on Mac, or `Arial` and `Microsoft YaHei` on
Windows. User and template typography still takes priority. Confirm that named
faces are available on the selected target; the source machine's fonts only
establish availability when it is also the delivery machine.

The exporter maps common platform Chinese faces to the target equivalent:
`PingFang SC` / `Microsoft YaHei`, `Heiti SC` / `SimHei`, and `Songti SC` /
`SimSun`. Other named faces remain as authored. The SVG's CSS tail helps
browser preview; PPTX stores one
concrete face per script and does not switch fonts when opened on another OS.

To deliver both versions from the same authored SVGs, export twice with explicit
output paths and targets:

```bash
PPT_MASTER_FONT_TARGET=mac python3 {baseDir}/scripts/svg_to_pptx.py <absolute-project> -o <mac-output.pptx>
PPT_MASTER_FONT_TARGET=windows python3 {baseDir}/scripts/svg_to_pptx.py <absolute-project> -o <windows-output.pptx>
```

Run the selected route's required export checks for each file. Inspect both
PPTX font declarations and rendered layout on each available target.
