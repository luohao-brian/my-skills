import fs from "node:fs";
import path from "node:path";

import { execFileSync } from "node:child_process";
import { pathToFileURL } from "node:url";
import { createHash } from "node:crypto";
const [file, sidecar, out] = process.argv.slice(2).map((i) => path.resolve(i));
if (!out || fs.existsSync(out))
  throw Error(
    "Usage: node convert.mjs source.mp4 source.mp4.cursor.json NEW_FOLDER",
  );
if (!process.env.CLIPY_ROOT)
  throw Error("Set CLIPY_ROOT to a trusted, built Clipy Local checkout");
const root = path.resolve(process.env.CLIPY_ROOT),
  cli = root + "/cli";
if (
  !/\.mp4$/i.test(file) ||
  ![file + ".cursor.json", file.slice(0, -4) + ".cursor.json"].includes(sidecar)
)
  throw Error("Expected native sidecar paired with the same take name");
fs.mkdirSync(path.dirname(out), { recursive: true });
const parse = (p) => JSON.parse(fs.readFileSync(p, "utf8"));
const version = parse(cli + "/package.json").version;
if (
  !version.includes("local.") ||
  execFileSync("clipy", ["--version"], { encoding: "utf8" }).trim() !== version
)
  throw Error("Check local edition and version");
const tmp = fs.mkdtempSync(path.join(path.dirname(out), ".clipy-"));
let processRecording;
try {
  execFileSync(root + "/desktop/node_modules/.bin/esbuild", [
    cli + "/src/local/pipeline.ts",
    "--bundle",
    "--platform=node",
    "--format=esm",
    "--target=node22",
    "--log-level=error",
    "--outfile=" + tmp + "/pipeline.mjs",
  ]);
  ({ processRecording } = await import(
    pathToFileURL(tmp + "/pipeline.mjs").href
  ));
} finally {
  fs.rmSync(tmp, { recursive: true });
}
const md = JSON.parse(
  execFileSync(
    "ffprobe",
    [
      "-v",
      "error",
      "-of",
      "json",
      "-show_entries",
      "stream=codec_type,width,height:format=duration",
      file,
    ],
    { encoding: "utf8" },
  ),
);
if (md.streams.length !== 1 || md.streams[0].codec_type !== "video")
  throw Error("Only a silent window capture expected");
const { width, height } = md.streams[0],
  duration = Math.round(1000 * Number(md.format.duration));
const geometry = {
  x: 0,
  y: 0,
  width,
  height,
  output_width: width,
  output_height: height,
};
const raw = parse(sidecar);
let last = -1,
  held = false,
  anchors = [],
  skipped = 0;
const events = [];
for (const q of raw) {
  const { timeMs: time_ms, interactionType: action, cx, cy } = q;
  if (
    ![time_ms, cx, cy].every(Number.isFinite) ||
    time_ms < last ||
    time_ms < 0 ||
    time_ms > duration + 100
  )
    throw Error("invalid recording clock");
  last = time_ms;
  if (!q.cursorVisible && action === "move") {
    skipped++;
    continue;
  }
  if (!(cx >= 0 && cx <= 1 && cy >= 0 && cy <= 1) || !q.cursorVisible)
    throw Error("bad location");
  const kind = { click: "down", mouseup: "up", move: "move" }[action];
  if (!kind) throw Error("unsupported event " + action);
  const e = { kind, time_ms, x: cx * width, y: cy * height };
  if (kind !== "move") {
    e.button = 0;
    if ((kind === "down") === held) throw Error("missing paired edge");
    held = kind === "down";
    if (held) anchors.push({ down: time_ms, x: e.x, y: e.y });
    else anchors.at(-1).up = time_ms;
  }
  events.push(e);
}
if (held || anchors.length === 0)
  throw Error("Incomplete or absent pointer events");
const result = await processRecording({
  dir: out,
  videoPath: file,
  storageMode: "full",
  interactions: events,
  geometry,
  config: { model: null, transcription: { kind: "none" } },
  deps: {
    transcribe() {
      throw Error("No audio intended");
    },
  },
  compiler: "Clipy Local " + version + " · Recordly window adapter 1.0",
  origin: { kind: "import", fileName: path.basename(file) },
  title: "Recordly · " + path.basename(out),
  recordingKind: "Recordly foreground window · separate cursor",
  ffmpegPath: execFileSync("/usr/bin/which", ["ffmpeg"], {
    encoding: "utf8",
  }).trim(),
});
const hash = (file) =>
  createHash("sha256").update(fs.readFileSync(file)).digest("hex");
const back = parse(out + "/recording.cursor.json").events;
const eq =
  back.length === events.length &&
  events.every((e, j) => Object.entries(e).every(([k, v]) => back[j][k] === v));
const cliRead = JSON.parse(
  execFileSync(
    "clipy",
    ["context", "read", out + "/recording.arec", "--json"],
    { encoding: "utf8", maxBuffer: 20e6 },
  ),
);
if (
  !result.videoRetained ||
  !eq ||
  hash(out + "/recording.mp4") !== hash(file) ||
  result.warnings.length ||
  cliRead.ok === false
)
  throw Error("check conversion");
fs.copyFileSync(
  sidecar,
  out + "/native.cursor.json",
  fs.constants.COPYFILE_EXCL,
);
const stats = {
  version,
  videoSHA256: hash(file),
  sourceCursorSHA256: hash(sidecar),
  mapping: "x = cx * W, y = cy * H, ms unchanged, click/mouseup to down/up",
  width,
  height,
  duration,
  raw: raw.length,
  invisibleMoves: skipped,
  converted: back.length,
  anchors,
  exactEventRoundtrip: eq,
  videoMatch: true,
  planner: result.planner,
  frames: result.frames,
  ok: cliRead.ok,
  videoRetained: result.videoRetained,
  modelFallback: result.modelFallback,
  warnings: result.warnings,
};
fs.writeFileSync(out + "/conversion.json", JSON.stringify(stats, null, 2));
console.log(JSON.stringify(stats));
