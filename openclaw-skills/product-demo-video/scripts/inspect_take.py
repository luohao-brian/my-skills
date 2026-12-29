"""Validate a Clipy local import and find the first stable post-click evidence."""

import argparse
import hashlib
import itertools
import json
import re
import subprocess
from bisect import bisect_left
from pathlib import Path

from PIL import Image, ImageChops, ImageStat


def require(value, reason):
    if not value:
        raise ValueError(reason)


def read(file):
    return json.loads(file.read_text(encoding="utf-8"))


def sha(file):
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def validate(folder):
    d = Path(folder).resolve()
    text = (d / "recording.arec").read_text()
    require(
        "Status: Complete" in text and "spec_version: 1.4" in text,
        "Expected complete AREC 1.4",
    )

    def resource(rel):
        p = (d / rel).resolve()
        require(
            p.is_relative_to(d) and p.is_file(), "Missing or external AREC resource"
        )
        return p

    def block(key):
        m = re.search(r"## " + key + r"\n.*?```json\s+(.*?)\s*```", text, re.DOTALL)
        require(m, "Missing " + key)
        return json.loads(m[1])

    video = resource(re.search(r"Video: .*?\]\((.*?)\)", text)[1])
    events = read(resource(re.search(r"Interaction sidecar: .*?\]\((.*?)\)", text)[1]))[
        "events"
    ]
    clicks = block("Interactions")
    for x in block("Key moments"):
        resource(x["frame_url"])
    stat = read(d / "conversion.json")
    require(
        stat["ok"] and stat["videoRetained"] and sha(video) == stat["videoSHA256"],
        "Video changed or incomplete",
    )
    native = resource("native.cursor.json")
    require(sha(native) == stat["sourceCursorSHA256"], "Telemetry changed")
    visible = [q for q in read(native) if q["cursorVisible"]]
    require(len(visible) == len(events), "Event count mismatch")
    edges = []
    for q, e in zip(visible, events):
        require(
            (
                q["timeMs"],
                q["cx"] * stat["width"],
                q["cy"] * stat["height"],
                {"move": "move", "click": "down", "mouseup": "up"}[
                    q["interactionType"]
                ],
            )
            == (e["time_ms"], e["x"], e["y"], e["kind"]),
            "Sidecar mismatch",
        )
        if e["kind"] != "move":
            edges.append(e)
    require(len(edges) == 2 * len(clicks) > 0, "Click count mismatch")
    for item, a, b in zip(clicks, edges[::2], edges[1::2]):
        require(
            a["kind"] == "down"
            and b["kind"] == "up"
            and b["time_ms"] >= a["time_ms"]
            and all(a[k] == v for k, v in item.items()),
            "AREC and native edges disagree",
        )
        item["up"] = b["time_ms"]
    return video, stat, clicks


def grab(video, ms, path):
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            str(ms / 1000),
            "-i",
            video,
            "-frames:v",
            "1",
            "-y",
            path,
        ],
        check=True,
    )
    require(path.is_file(), "No decoded frame")


def scan(folder, ocr=False, *, extra=False):
    d = Path(folder)
    video, _stat, clicks = validate(d)
    pts = [
        round(1000 * float(s.split(",")[0]), 4)
        for s in subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "frame=best_effort_timestamp_time",
                "-of",
                "csv=p=0",
                video,
            ],
            text=True,
        ).splitlines()
        if re.match(r"^\d", s)
    ]
    require(pts and pts == sorted(pts), "Bad PTS")
    frames = d / "evidence"
    frames.mkdir(exist_ok=True)
    result = []

    def sample(i, tag, t):
        ms = pts[min(bisect_left(pts, t), len(pts) - 1)]
        file = frames / f"{i}-{tag}.png"
        grab(video, int(ms), file)
        return {"pts": ms, "file": file.name, "sha256": sha(file)}

    def diff(a, b):
        with Image.open(frames / a["file"]) as x, Image.open(frames / b["file"]) as y:
            z = ImageChops.difference(x.convert("L"), y.convert("L"))
            return round(ImageStat.Stat(z).rms[0], 3)

    for i, c in enumerate(clicks):
        end = clicks[i + 1]["time_ms"] - 100 if i + 1 < len(clicks) else pts[-1]
        before = sample(i, "before", max(c["time_ms"] - 180, 0))
        after = [
            sample(i, t, c["up"] + t)
            for t in (300, 900, 1600, 2600, 4200)
            if c["up"] + t < end
        ]
        if extra and end > c["up"] + 5500:
            # Fill silent waits without making "last" synonymous with success.
            step = max(3500, round((end - c["up"]) / 14))
            offsets = list(range(4200 + step, int(end - c["up"]) - 1100, step))
            offsets.append(int(end - c["up"] - 850))
            after.extend(sample(i, t, c["up"] + t) for t in offsets)
        if end > c["up"] + 160:
            after.append(sample(i, "last", end))
        changed = None
        for a, b in itertools.pairwise(after):
            if diff(before, a) > 1 and diff(a, b) < 1.1 and b["pts"] - a["pts"] >= 200:
                changed = a
                break
        result.append(
            {
                "index": i,
                "down": c["time_ms"],
                "up": c["up"],
                "x": c["x"],
                "y": c["y"],
                "before": before,
                "samples": after,
                "stableCandidate": changed,
            }
        )
    if ocr:
        files = [
            frames / f["file"]
            for item in result
            for f in [item["before"], *item["samples"]]
        ]
        subprocess.run(
            ["swift", Path(__file__).with_name("vision.swift"), *files], check=True
        )
        for file in files:
            require(file.with_suffix(".json").exists(), "OCR failed")
    (d / "events.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(
        d.name,
        [
            (x["index"], x["down"], (x["stableCandidate"] or {}).get("pts"))
            for x in result
        ],
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("takes", nargs="+", type=Path)
    p.add_argument("--ocr", action="store_true")
    args = p.parse_args()
    for d in args.takes:
        scan(d, args.ocr)
