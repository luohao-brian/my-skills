import fs from "node:fs";
import path from "node:path";
import http from "node:http";
import os from "node:os";
import { fileURLToPath, pathToFileURL } from "node:url";
import { createHash } from "node:crypto";
const [take, sourceDir, dest, mode = "cursor"] = process.argv.slice(2);
if (!process.env.RECORDLY_ROOT || !dest || !["cursor", "auto"].includes(mode))
  throw Error(
    "Set RECORDLY_ROOT and pass take.json, AREC directory, NEW_PREFIX and cursor|auto",
  );
if ([".mp4", ".json"].some((x) => fs.existsSync(dest + x)))
  throw Error("Output exists");
const repo = path.resolve(process.env.RECORDLY_ROOT);
const root = fileURLToPath(new URL("../templates/renderer/", import.meta.url));
const get = (p) => JSON.parse(fs.readFileSync(p, "utf8"));
const capture = get(take),
  dirIn = path.resolve(sourceDir);
const project = get(
  path.join(
    path.dirname(capture.videoPath),
    "Projects",
    path.basename(capture.name),
  ),
);
const { width, height, videoSHA256, anchors } = get(dirIn + "/conversion.json");
const points = get(dirIn + "/native.cursor.json");
const hash = (p) =>
  createHash("sha256").update(fs.readFileSync(p)).digest("hex");
if (
  project.videoPath !== capture.videoPath ||
  JSON.stringify(points) !==
    JSON.stringify(get(capture.videoPath + ".cursor.json")) ||
  [capture.videoPath, dirIn + "/recording.mp4"].some(
    (p) => hash(p) !== videoSHA256,
  ) ||
  project.editor.clipRegions.length !== 1 ||
  project.editor.clipRegions[0].startMs !== 0 ||
  Math.abs(project.editor.clipRegions[0].endMs - capture.durationMs) > 100
)
  throw Error("Requires matching untrimmed Recordly project");
const options = {
  ...get(new URL("../templates/pointer.json", import.meta.url)),
  useZoom: mode === "auto",
};
const { build } = await import(
  pathToFileURL(repo + "/node_modules/vite/dist/node/index.js").href
);
const { chromium } = await import(
  pathToFileURL(repo + "/node_modules/playwright/index.mjs").href
);
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "demo-renderer-")),
  dir = tmp + "/bundle";
try {
  await build({
    root,
    configFile: false,
    cacheDir: tmp + "/cache",
    publicDir: false,
    logLevel: "error",
    resolve: { alias: { "@": repo + "/src" } },
    esbuild: { jsx: "automatic" },
    build: {
      outDir: dir,
      emptyOutDir: true,
      assetsInlineLimit: 16000,
      minify: false,
      target: "esnext",
    },
  });
  fs.cpSync(repo + "/public/wasm", dir + "/wasm", { recursive: true });
  fs.copyFileSync(dirIn + "/recording.mp4", dir + "/take.mp4");
  const serve = http.createServer((req, res) => {
    let p = new URL(req.url, "http://127.0.0.1").pathname;
    if (p === "/") p = "/index.html";
    let f = path.resolve(dir, "." + p);
    if (
      !f.startsWith(dir + "/") ||
      !fs.existsSync(f) ||
      !fs.statSync(f).isFile()
    ) {
      res.writeHead(404);
      res.end();
      return;
    }
    let n = fs.statSync(f).size,
      r = req.headers.range?.match(/bytes=(\d+)-(\d*)/),
      a = +(r?.[1] || 0),
      b = r?.[2] ? Math.min(n - 1, +r[2]) : n - 1;
    res.setHeader(
      "Content-type",
      {
        js: "text/javascript",
        wasm: "application/wasm",
        html: "text/html",
        mp4: "video/mp4",
        css: "text/css",
        svg: "image/svg+xml",
        png: "image/png",
      }[p.split(".").at(-1)] || "application/octet-stream",
    );
    res.setHeader("Accept-Ranges", "bytes");
    res.setHeader("Content-Length", b - a + 1);
    if (r) res.setHeader("Content-Range", `bytes ${a}-${b}/${n}`);
    res.writeHead(r ? 206 : 200);
    fs.createReadStream(f, { start: a, end: b }).pipe(res);
  });
  await new Promise((r) => serve.listen(0, "127.0.0.1", r));
  const url = `http://127.0.0.1:${serve.address().port}/`;
  let browser;
  try {
    browser = await chromium.launch({
      executablePath: process.env.HYPERFRAMES_BROWSER_PATH || undefined,
      headless: true,
      args: [
        "--disable-background-timer-throttling",
        "--disable-renderer-backgrounding",
      ],
    });
    let page = await browser.newPage();
    page.on("console", (m) => {
      if (!m.text().includes("READ-PIXELS"))
        console.log(m.text().slice(0, 270));
    });
    page.on("pageerror", (e) => console.log("error", String(e).slice(0, 350)));
    page.on("response", (r) => {
      if (r.status() > 399)
        console.log("status", r.status(), r.url().slice(0, 180));
    });
    let data = [];
    await page.exposeFunction("writePart", (s) =>
      data.push(Buffer.from(s, "base64")),
    );
    await page.goto(url);
    await page.waitForFunction(
      () => window.realExport !== undefined,
      {},
      { timeout: 6000 },
    );
    let out = await page.evaluate((v) => window.realExport(v), {
      project,
      points,
      width,
      height,
      options,
    });
    if (out.nc !== anchors.length) throw Error("Recordly changed click count");
    fs.writeFileSync(dest + ".mp4", Buffer.concat(data), { flag: "wx" });
    fs.writeFileSync(
      dest + ".json",
      JSON.stringify(
        { ...out, videoSHA256, mode, renderSHA256: hash(dest + ".mp4") },
        null,
        2,
      ),
      { flag: "wx" },
    );
    console.log(out.bytes, out.nc);
  } finally {
    await browser?.close();
    serve.close();
  }
} finally {
  fs.rmSync(tmp, { recursive: true, force: true });
}
