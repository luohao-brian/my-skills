"""Frame the original window first. Move only after a verified pointer event."""

import math
import re
from pathlib import Path

from inspect_take import read, require

URL = re.compile(r"https?\s*[:：]\s*/\s*/", re.IGNORECASE)


def fit(size, rows, limit=2.05):
    """Return a bounded zoom and origin in source pixels, preserving all selected labels."""
    w, h = size
    boxes = [q["box"] for q in rows]
    require(boxes and min(w, h) > 0, "Need a window and evidence")
    x = min(r[0] for r in boxes)
    y = min(r[1] for r in boxes)
    right = max(r[0] + r[2] for r in boxes)
    bottom = max(r[1] + r[3] for r in boxes)
    require(0 <= x < right <= w and 0 <= y < bottom <= h, "Evidence outside window")
    zoom = max(1.0, min(limit, 0.86 * w / (right - x), 0.82 * h / (bottom - y)))
    left = max(0, min((right + x - w / zoom) / 2, w - w / zoom))
    top = max(0, min((bottom + y - h / zoom) / 2, h - h / zoom))
    return [zoom, left, top]


def links(frame, size):
    """Exclude complete link lines in fixed panels. Dynamic fields require separate review."""
    w, h = size
    masks = []
    for row in frame["rows"]:
        if not URL.search(row["text"]):
            continue
        x, y, width, height = row["box"]
        bottom = y + height
        for item in frame["rows"]:
            a, b, u, v = item["box"]
            if (
                abs(a - x) < height
                and 0 <= b - bottom < height
                and re.fullmatch(r"[a-zA-Z0-9/%._?#=&+~-]+", item["text"].strip())
                and "/" in item["text"]
            ):
                bottom = b + v
                width = max(width, a + u - x)
        left, top = max(x - 12, 0), max(y - 5, 0)
        masks.append(
            [left, top, min(w, x + width + 16) - left, min(h, bottom + 5) - top]
        )
    return masks


def configure(scene, source, event, frame, rows):
    size = source["size"]
    require(all(n > 0 and n % 2 == 0 for n in size), "Use an even-pixel window")
    target = rows[:-1] if scene["role"] == "submit" else rows
    camera = {"mode": scene["camera"], "target": fit(size, target)}
    masks = links(frame, size)
    for x, y, w, h in masks:
        for q in rows:
            a, b, c, d = q["box"]
            require(
                x + w <= a or y + h <= b or a + c <= x or b + d <= y,
                "Link mask overlaps key evidence",
            )
        if scene["role"] in ("action", "input", "submit"):
            cx, cy = event["point"]
            require(not (x <= cx < x + w and y <= cy < y + h), "Link mask covers click")
    return {
        "camera": camera,
        "masks": masks,
        "crop": [0, 0, *size],
        "layout": "workspace",
    }


def track(points, event, first, last, size):
    """Use visible pointer samples up to the actual press. Never interpolate long gaps."""
    w, h = size
    keyframes = {}
    for q in points:
        ms = q["timeMs"]
        n = round(ms * 0.03) - first
        if ms > event["down"] or not 0 <= n <= last or not q["cursorVisible"]:
            continue
        x, y = q["cx"] * w, q["cy"] * h
        if 0 <= x < w and 0 <= y < h:
            keyframes[n] = [round(x, 2), round(y, 2)]
    require(
        keyframes.get(last) == [round(event[k], 2) for k in ("x", "y")],
        "Unpaired window click",
    )
    return [[n, *v] for n, v in sorted(keyframes.items())]


def schedule(item, event):
    cue = item["cues"][0]["frame"] - item["first"]
    length = item["stop"] - item["first"]
    camera = item["camera"].copy()
    item["camera"] = camera
    points = read(Path("clipy") / item["take"] / "native.cursor.json")
    camera["path"] = track(points, event, item["sourceFirst"], cue, item["crop"][2:])
    # A click belongs to the establishing view. Short shots stay wide.
    if camera["mode"] == "follow" and length - cue >= 66 and camera["target"][0] > 1.09:
        camera["moves"] = [cue + 6, cue + 27, length - 22, length - 3]
    else:
        camera["moves"] = []


def animate(shot, scale):
    """A blue guide leads into the original Recordly click ripple in the same coordinates."""
    cam = shot["camera"]
    if not shot.get("motion"):
        return "", ""
    guide = '<div class="guide"></div>'
    steps = []
    path = cam["path"]
    prior = None
    for frame, x, y in path:
        ms = frame / 30
        if prior is None or frame - prior > 3:
            if prior is not None:
                steps.append(
                    f'tl.set(q(".guide"),{{opacity:0}},{(prior + 1) / 30:.6f});'
                )
            steps.append(f'tl.set(q(".guide"),{{x:{x},y:{y},opacity:1}},{ms:.6f});')
        else:
            steps.append(
                f'tl.to(q(".guide"),{{x:{x},y:{y},duration:{(frame - prior) / 30:.6f},ease:"none"}},{prior / 30:.6f});'
            )
        prior = frame
    at = path[-1][0] / 30
    steps.append(
        f'tl.to(q(".guide"),{{opacity:0,scale:.55,duration:.16,ease:"power2.in"}},{at:.6f});'
    )
    if cam["moves"]:
        start, end, back, finish = [f / 30 for f in cam["moves"]]
        z, x, y = cam["target"]
        require(
            all(math.isfinite(k) for k in (z, x, y))
            and 1 <= z <= 2.1
            and min(x, y) >= 0,
            "Invalid camera",
        )
        steps.append(
            f"pan({start:.6f},{scale * z},{-x * scale * z},{-y * scale * z},{end - start:.6f});"
        )
        steps.append(f"pan({back:.6f},{scale},0,0,{finish - back:.6f});")
    return guide, "\n".join(steps)
