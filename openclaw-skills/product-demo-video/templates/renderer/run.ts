import { ModernVideoExporter } from "@/lib/exporter/modernVideoExporter";
import {
  normalizeCursorTelemetry,
  buildInteractionZoomSuggestions,
} from "@/components/video-editor/timeline/zoomSuggestionUtils";
import { resolveSupportedMp4EncoderPath } from "@/lib/exporter/mp4Support";
window.realExport = async ({ project, points, width, height, options }) => {
  const e = project.editor,
    size = {
      width,
      height,
      frameRate: 30,
      bitrate: Math.round(width * width * 4.2),
    },
    path = await resolveSupportedMp4EncoderPath(size);
  console.log("encoder", JSON.stringify(path));
  const totalMs = e.clipRegions[0].endMs;
  const c = normalizeCursorTelemetry(points, totalMs);
  const z = buildInteractionZoomSuggestions({
    cursorTelemetry: c,
    clipRegions: e.clipRegions,
    totalMs,
  });
  console.log("auto", JSON.stringify(z));
  const zm = z.suggestions.map(({ start, end, focus }, j) => ({
    id: "zoom-" + (j + 1),
    startMs: start,
    endMs: end,
    depth: 2,
    focus,
    focusSpace: "source",
    mode: "auto",
  }));
  if (options.useZoom && !zm.length) throw new Error("no zoom targets found");
  let opts = {
    ...e,
    cropRegion: { x: 0, y: 0, width: 1, height: 1 },
    videoUrl: new URL("/take.mp4", location.origin).href,
    ...size,
    backendPreference: "webcodecs",
    preferredEncoderPath: path,
    encodingMode: "quality",
    previewWidth: width / 2,
    previewHeight: height / 2,
    zoomRegions: options.useZoom ? zm : [],
    showShadow: false,
    cursorTelemetry: c,
    ...options,
    onProgress: (x) => {
      if (x.currentFrame % 60 === 3)
        console.log("frame", x.currentFrame, "of", x.totalFrames);
    },
    onStage: (s) => console.log(s),
  };
  const result = await new ModernVideoExporter(opts).export();
  if (!result.success || !result.blob)
    throw new Error(result.error || "Missing video");
  let b = new Uint8Array(await result.blob.arrayBuffer());
  for (let i = 0; i < b.length; i += 3 * 65536) {
    let s = "";
    for (let j = i; j < Math.min(b.length, i + 3 * 65536); j += 8192)
      s += String.fromCharCode(...b.subarray(j, j + 8192));
    await window.writePart(btoa(s));
  }
  return {
    metrics: result.metrics,
    bytes: b.length,
    nt: c.length,
    nc: c.filter((x) => x.interactionType === "click").length,
    auto: z,
    regions: opts.zoomRegions,
    clips: opts.clipRegions,
  };
};
