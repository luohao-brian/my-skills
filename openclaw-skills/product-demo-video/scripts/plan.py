"""Derive shots from AREC samples, matched evidence and timed narration."""

import atexit
import hashlib
import json
import re
import subprocess as sp
import tempfile
from functools import lru_cache
from pathlib import Path

from inspect_take import read, require, sha, validate
from PIL import Image
from sound import compact


@lru_cache(None)
def vision():

    out = tempfile.TemporaryDirectory(prefix="product-demo-vision-")

    atexit.register(out.cleanup)
    tool = Path(out.name) / "vision"
    sp.run(["swiftc", Path(__file__).with_name("vision.swift"), "-o", tool], check=True)
    return [tool]


@lru_cache(None)
def source(folder):
    file, stat, clicks = validate(folder)
    events = read(folder / "events.json")
    require(
        len(clicks) == len(events)
        and all(pos == e["index"] for pos, e in enumerate(events))
        and all(
            [e["down"], e["up"], e["x"], e["y"]]
            == [q["time_ms"], q["up"], q["x"], q["y"]]
            for e, q in zip(events, clicks)
        ),
        "Rerun inspect_take.py",
    )
    return file, stat, events


def find_frame(d, samples, terms, crop):
    x, y, w, h = crop
    for frame in samples:
        file = (d / "evidence" / frame["file"]).resolve()
        require(
            file.parent == (d / "evidence").resolve() and file.is_file(),
            "Missing evidence",
        )
        if frame.get("sha256"):
            require(
                sha(file) == frame["sha256"],
                "Evidence frame changed. Re-run inspect_take.py.",
            )
        if not terms:
            return frame
        require(file.with_suffix(".json").exists(), "Run inspect_take.py --ocr")
        # Re-read only the visible part. Full-line OCR can include clipped claims.
        label = hashlib.sha256((sha(file) + str(crop)).encode()).hexdigest()[:20]
        cropped = file.parent / ("crop-" + label + ".png")
        if not cropped.with_suffix(".json").exists():
            with Image.open(file) as im:
                im.crop((x, y, x + w, y + h)).save(cropped)
            sp.run([*vision(), cropped], check=True)
        words = read(cropped.with_suffix(".json"))
        content = "".join(a["s"] for a in words)
        if all(compact(t) and compact(t) in compact(content) for t in terms):
            return frame


def resolve(row):
    item = row.copy()
    name = item["take"]
    require(re.fullmatch(r"[A-Za-z0-9_-]+", name), "Invalid take")
    d = Path("clipy") / name
    _video, stat, events = source(d)
    x, y, w, h = item["crop"]
    require(
        all(type(a) is int and a >= 0 and a % 2 == 0 for a in item["crop"])
        and w * h > 0
        and x + w <= stat["width"]
        and y + h <= stat["height"],
        "Crop must fit the capture and use even pixels",
    )
    for key in ("expect", "before", "new"):
        if key in item:
            require(
                isinstance(item[key], list)
                and item[key]
                and all(isinstance(t, str) and compact(t) for t in item[key]),
                key + " must contain visible phrases",
            )
    require(
        sum(k in item for k in ("focus", "reveal", "mark")) <= 1,
        "Use one highlight at a time",
    )
    matches = []
    moment = item.get("sample", "match")
    for e in events:
        if "index" in item and item["index"] != e["index"]:
            continue
        frames = e["samples"]
        if moment == "before":
            frames = [e["before"]]
        elif moment == "last":
            frames = frames[-1:]
        elif moment == "stable":
            frames = [e["stableCandidate"]] if e["stableCandidate"] else []
        elif moment != "match":
            frames = [
                q
                for q in frames
                if q["file"] == str(e["index"]) + "-" + str(moment) + ".png"
            ]
        if item.get("motion") and not (x <= e["x"] < x + w and y <= e["y"] < y + h):
            continue
        require(
            item.get("expect") or item.get("verified"),
            "Supply visible OCR terms or a frame review note",
        )
        # A typed request can also appear in the sent message. Distinguish the
        # two clicks by checking whether the request was visible before it.
        if item.get("before") and not find_frame(
            d, [e["before"]], item["before"], item["crop"]
        ):
            continue
        if item.get("new") and find_frame(d, [e["before"]], item["new"], item["crop"]):
            continue
        f = find_frame(d, frames, item.get("expect"), item["crop"])
        if f and item.get("new") and not find_frame(d, [f], item["new"], item["crop"]):
            continue
        if f:
            matches.append((e, f))
    require(
        len(matches) == 1,
        f"{item['id']}: {len(matches)} matches. Check crop, click index, frame and visible text.",
    )
    e, f = matches[0]
    item.update(
        index=e["index"],
        down=e["down"],
        up=e["up"],
        evidence=f,
        sourceHash=stat["videoSHA256"],
    )
    return item


def make_plan(rows, timing, limit):
    k = 0
    plan = []
    for q in rows:
        start = timing["captions"][k][0] if k else 0
        k += len(q["lines"])
        end = timing["captions"][k][0] if k < len(timing["captions"]) else limit
        require(end - start >= 30, "Use at least one second per shot")
        item = dict(q, first=start, stop=end, start=start / 30, end=end / 30, cues=[])
        if q.get("motion"):
            d = Path("clipy") / q["take"]
            _, stat, events = source(d)
            e = events[q["index"]]
            lead = round(q.get("lead", 1.0) * 30)
            if q.get("fitLead"):
                # Leave reading time after an input settles. Never move the actual click.
                after = round(q["evidence"]["pts"] * 0.03) - round(e["down"] * 0.03)
                room = end - start - after
                lead = min(lead, max(10, room - 18))
                require(
                    room - lead >= 12, "Allow more time to see the result: " + q["id"]
                )
                item["actualLeadFrames"] = lead
            cut = round(e["down"] * 0.03) - lead
            last = cut + end - start
            require(
                cut >= 0 and last <= round(stat["duration"] * 0.03) + 2,
                "Insufficient footage: " + q["id"],
            )
            for c in events:
                frame = start + round(c["down"] * 0.03) - cut
                if start <= frame < end:
                    item["cues"].append(
                        {"frame": frame, "sourceMs": c["down"], "index": c["index"]}
                    )
            require(
                len(item["cues"]) == 1 and item["cues"][0]["index"] == q["index"],
                "Cut spans another click. Split take.",
            )
            require(
                cut <= round(q["evidence"]["pts"] * 0.03) < last,
                "Evidence outside motion shot: " + q["id"],
            )
            item["sourceFirst"] = cut
            if q.get("camera"):
                from camera import schedule

                schedule(item, e)
            if "holdAfterMs" in q:
                ms = q["holdAfterMs"]
                require(
                    ms >= max(e["up"] + 500, q["evidence"]["pts"])
                    and any(t["pts"] == ms for t in e["samples"]),
                    "Only hold a real post-click observation",
                )
                hold = round(ms * 0.03)
                if hold + 1 < last:
                    item["holdFrame"] = hold
        plan.append(item)
    return plan


@lru_cache(None)
def cursor(d):
    info = read(d / "cursor.json")
    file = d / "cursor.mp4"
    require(
        info["mode"] == "cursor"
        and info["videoSHA256"] == source(d)[1]["videoSHA256"]
        and sha(file) == info["renderSHA256"],
        "Use an unzoomed, paired pointer export",
    )
    return file


def media(item, assets):
    d = Path("clipy") / item["take"]
    x, y, w, h = item["crop"]
    motion = item.get("motion")
    output = assets / (item["id"] + (".mp4" if motion else ".png"))
    key = (
        hashlib.sha256(
            json.dumps(item, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()
        if motion
        else ""
    )
    marker = d / (item["id"] + ".cache")
    if motion:
        file = cursor(d)
        if (
            marker.is_file()
            and output.exists()
            and marker.read_text() == key + sha(file) + sha(output)
        ):
            return
        count = item["stop"] - item["first"]
        cut = item["sourceFirst"]
        live = min(count, item.get("holdFrame", cut + count - 1) + 1 - cut)
        args = ["-i", file]
        chain = [
            f"trim=start_frame={cut}:end_frame={cut + live}",
            "setpts=PTS-STARTPTS",
        ]
        if live < count:
            chain.append(f"tpad=stop_mode=clone:stop={count - live}")
        tail = [
            "-frames:v",
            str(count),
            "-c:v",
            "libx264",
            "-crf",
            "10",
            "-g",
            "15",
            "-threads",
            "6",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
        ]
    else:
        args = ["-i", d / "evidence" / item["evidence"]["file"]]
        chain = []
        tail = ["-frames:v", "1"]
    chain.append(f"crop={w}:{h}:{x}:{y}")
    for a, b, c, t in item.get("masks", []):
        require(0 <= a < a + c <= w and 0 <= b < b + t <= h, "Mask outside crop")
        chain.append(f"drawbox={int(a)}:{int(b)}:{int(c)}:{int(t)}:white:fill")
    for edge in item.get("isolate", []):
        left, top, width, height = edge["rect"]
        first, stop = edge["frames"]
        require(
            motion
            and 0 <= first < stop
            and all(type(v) is int for v in [first, stop, left, top, width, height])
            and 0 <= left < left + width <= w
            and 0 <= top < top + height <= h,
            "Check isolation",
        )
        for a, b, c, t in [
            (0, 0, left, h),
            (left + width, 0, w - left - width, h),
            (0, 0, w, top),
            (0, top + height, w, h - top - height),
        ]:
            if c * t > 0:
                chain.append(
                    f"drawbox={a}:{b}:{c}:{t}:white:fill:enable='between(n,{first - cut},{stop - 1 - cut})'"
                )
    if item.get("paper"):
        chain.extend(
            [
                "format=rgb24",
                "lutrgb=r='min(val*255/232,255)':g='min(val*255/232,255)':b='min(val*255/232,255)'",
            ]
        )
    if "padding" in item:
        px, py = item["padding"]
        require(
            not motion and all(type(i) is int and i >= 0 for i in (px, py)),
            "Only pad stills",
        )
        chain.append(f"pad=iw+{2 * px}:ih+{2 * py}:{px}:{py}:white")
    sp.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            *args,
            "-vf",
            ",".join(chain),
            "-an",
            *tail,
            output,
        ],
        check=True,
    )
    if motion:
        count_out = int(
            sp.check_output(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-select_streams",
                    "v:0",
                    "-show_entries",
                    "stream=nb_frames",
                    "-of",
                    "csv=p=0",
                    output,
                ]
            )
        )
        require(count == count_out, "Incomplete footage")
        marker.write_text(key + sha(file) + sha(output))
