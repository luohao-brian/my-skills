"""Compile editorial choices after observation. Compute coordinates and cuts locally."""

import itertools
import math
import re
from pathlib import Path

from inspect_take import read, require, sha
from observations import load_verified, match, norm, save

ROOT = {"project", "title", "premise", "duration", "outro", "scenes"}
SHOT = {
    "id",
    "title",
    "sub",
    "role",
    "anchor",
    "quote",
    "row",
    "ref",
    "spoken",
    "caption",
    "emphasis",
    "camera",
}
ROLES = {
    "view",
    "click",
    "input",
    "submit",
    "action",
    "answer",
    "receipt",
    "table",
    "failure",
}
MOTION = {"click", "action", "submit", "input"}


def validate_intent(data):
    require(
        isinstance(data, dict) and set(data) == ROOT,
        "Editorial fields only. Check intent.schema.json",
    )
    require(
        re.fullmatch(r"[a-zA-Z0-9_-]+", data["project"])
        and type(data["duration"]) is int
        and data["duration"] >= 8,
        "Bad project / duration",
    )
    require(
        type(data["outro"]) in (int, float) and 0 <= data["outro"] < data["duration"],
        "Bad outro",
    )
    require(
        isinstance(data["scenes"], list)
        and 1 <= len(data["scenes"]) <= data["duration"] - data["outro"],
        "Bad scene count",
    )
    ids = {
        "brand",
        "main",
        "captions",
        "root",
        "voice",
        "score",
        "effects",
        "day",
        "noon",
    }
    for s in data["scenes"]:
        require(
            isinstance(s, dict) and set(s) <= SHOT and s.get("role") in ROLES,
            "Unknown role or unsupported editorial field",
        )
        for k in ("id", "title", "spoken", "caption", "anchor"):
            require(isinstance(s.get(k), str) and s[k].strip(), f"Missing {k}")
        require(
            s["id"] not in ids and re.fullmatch("[A-Za-z][A-Za-z0-9_-]*", s["id"]),
            "Invalid or repeated id",
        )
        ids.add(s["id"])
        require(
            s["spoken"].endswith(("。", "？")) and len(s["caption"]) <= 41,
            "One short clause per shot",
        )
        terms = s.get("quote")
        require(
            isinstance(terms, list)
            and 1 <= len(terms) <= 20
            and all(isinstance(t, str) and norm(t) for t in terms)
            and len(set(terms)) == len(terms)
            and s["anchor"] in terms,
            "Missing quoted anchor or repeated evidence",
        )
        if "ref" in s:
            require(
                re.fullmatch("[0-9a-f]{14}", s["ref"]), "Unknown event reference format"
            )
        require(
            s.get("emphasis", "auto") in ("auto", "detail", "plain", "page"),
            "Bad emphasis",
        )
        if "row" in s or s["role"] == "table":
            require(
                s["role"] == "table"
                and isinstance(s.get("row"), list)
                and 2 <= len(s["row"]) <= 10
                and set(s["row"]) <= set(terms),
                "Specify one ordered table row",
            )
        if "camera" in s:
            require(
                s["camera"] in ("window", "follow")
                and s.get("emphasis", "plain") == "plain"
                and not s.get("sub")
                and (s["camera"] == "window" or s["role"] in MOTION),
                "Use a plain single-title window. Follow requires a real action.",
            )
        prose = " ".join(s.get(k, "") for k in ("title", "sub", "caption", "spoken"))
        require(
            not re.search(
                "已成交|已经成交|已谈妥|已下单|已发送|已获批|供应商已同意|已付款|已执行转账",
                prose,
            ),
            "External action needs independent receipt review",
        )
        if s["role"] == "failure":
            require(
                re.search("失败|未|拒绝|无权|不能|无法|取消|超时|不足", prose),
                "Describe the actual failure",
            )


def hits(rows, t):
    return [q for q in rows if match(q["text"], t)]


def same_row(rows, terms):
    for first in hits(rows, terms[0]):
        selected = [first]
        for t in terms[1:]:
            follow = [
                q
                for q in hits(rows, t)
                if q["box"][0] > selected[-1]["box"][0]
                and abs(q["box"][1] - first["box"][1])
                <= 0.75 * max(q["box"][3], first["box"][3])
            ]
            if not follow:
                break
            selected.append(min(follow, key=lambda q: q["box"][0]))
        if len(selected) == len(terms):
            return selected
    return []


def group(s, rows):
    if s["role"] == "table" and not same_row(rows, s["row"]):
        return []
    options = []
    for a in hits(rows, s["anchor"]):
        selected = [a]
        for t in s["quote"]:
            if t == s["anchor"]:
                continue
            possible = hits(rows, t)
            if not possible:
                return []

            def distance(q, ref=a):
                return (
                    abs(q["box"][1] - ref["box"][1])
                    + abs(q["box"][0] - ref["box"][0]) * 0.12
                )

            selected.append(min(possible, key=distance))
        if s["role"] == "table":
            selected += same_row(rows, s["row"])
        if s["role"] == "answer":
            ordered = sorted(selected, key=lambda v: v["box"][1])
            if any(
                b["box"][1] - c["box"][1] > 2.6 * max(b["box"][3], c["box"][3])
                for c, b in itertools.pairwise(ordered)
            ):
                continue
        options.append(selected)
    if len(options) > 1 and s["role"] == "submit" and len(s["quote"]) >= 2:
        # A prompt may be repeated in the window title. Require a distinct
        # spatial cluster of supporting lines rather than choosing by OCR order.
        def span(boxes):
            ys = [q["box"][1] for q in boxes]
            return max(ys) - min(ys)

        options.sort(key=span)
        if span(options[1]) - span(options[0]) > 2 * options[0][0]["box"][3]:
            return options[0]
    return options[0] if len(options) == 1 else []


def pick(s, e):
    role = s["role"]
    pre, *after = e["frames"]
    anchor = s["anchor"]
    old = hits(pre["rows"], anchor)
    if role in {"answer", "input", "action"} and old:
        return
    # Clicking a row can open another window, leaving this window unchanged.
    # Require the visible label on the pressed row. A click alone proves no result.
    if role == "click":
        if len(old) != 1:
            return
        _, y, _, h = old[0]["box"]
        if not y - h <= e["point"][1] <= y + 2 * h:
            return
    if role == "submit" and not old:
        return
    if role == "receipt" and e["kind"] != "receipt":
        return
    if role == "answer" and e["kind"] not in {
        "response_candidate",
        "completion_candidate",
    }:
        return
    good = []
    for f in after:
        if f["blocked"] != (role == "failure"):
            continue
        if f["pending"] and role not in {"submit", "action"}:
            continue
        if role == "submit" and not (
            f["pending"]
            or any(
                match(q["text"], anchor)
                and abs(q["box"][1] - old[0]["box"][1]) > old[0]["box"][3]
                for q in f["rows"]
            )
        ):
            continue
        if role == "receipt" and f["receipt"] != after[-1]["receipt"]:
            continue
        boxes = group(s, f["rows"])
        if not boxes:
            continue
        if role == "click" and abs(boxes[0]["box"][1] - y) > h:
            continue
        if role == "submit":
            boxes += old[:1]
        good.append((f, boxes))
    if not good:
        return
    if role in {"answer", "receipt", "table"} and (
        good[-1][0] != after[-1]
        or len(good) < 2
        or good[-1][0]["pts"] - good[0][0]["pts"] < 400
    ):
        return
    if role in MOTION:
        f, boxes = min(good, key=lambda q: abs(q[0]["pts"] - e["up"] - 900))
    else:
        f, boxes = good[-1]
    return f, boxes, [t["pts"] for t, _ in good]


def geometry(rows, point, size):
    W, H = size
    boxes = [q["box"] for q in rows]
    line = sorted(b[3] for b in boxes)[len(boxes) // 2]
    require(line > 0, "Missing text height")
    if point:
        x, y = point
        boxes.append([x - 1.6 * line, y - 1.6 * line, 3.2 * line, 3.2 * line])

    def bounds(axis, limit, pad):
        a = min(b[axis] for b in boxes) - pad
        b = max(b[axis] + b[axis + 2] for b in boxes) + pad
        a = max(0, math.floor(a / 2) * 2)
        return a, min(limit // 2 * 2, math.ceil(b / 2) * 2) - a

    x, w = bounds(0, W, max(line * 1.6, W * 0.018))
    y, h = bounds(1, H, max(line * 0.85, H * 0.009))
    return [x, y, w, h]


def frame_panel(rows, event, f, size, role):
    """Keep input controls and avoid cutting nearby lines at the frame edge."""
    motion = role in MOTION
    point = event["point"] if motion else None
    w, h = size
    x, y, width, height = geometry(rows, point, size)
    right, bottom = x + width, y + height
    line = sorted(t["box"][3] for t in rows)[len(rows) // 2]
    if motion:
        # A short result can replace a longer label on the action being clicked.
        for q in event["frames"][0]["rows"]:
            a, b, u, v = q["box"]
            if abs(b + v / 2 - point[1]) < line and a - line < point[0] < a + u + line:
                x = min(x, max(0, (a - line) // 2 * 2))
                right = max(right, min(w // 2 * 2, (a + u + line + 1) // 2 * 2))
    if role == "click":
        # Keep the leading icon of a file or command beside the row label.
        x = max(0, (x - 3 * line) // 2 * 2)
    if role in ("input", "submit") and w - right < 0.04 * w:
        right = w // 2 * 2
    if role == "input":
        # Include the control row immediately below the message, not the status bar.
        controls = [
            b + v
            for a, b, u, v in (t["box"] for t in f["rows"])
            if x <= a < right
            and bottom - line < b < bottom + 0.5 * line
            and v <= 1.4 * line
        ]
        if len(controls) >= 2:
            bottom = min(h // 2 * 2, (max(controls) + line) // 2 * 2)
    low = max(r["box"][1] + r["box"][3] for r in rows)
    high = min(r["box"][1] for r in rows)
    if point:
        low, high = max(low, point[1] + line), min(high, point[1] - line)
    for a, b, u, v in (r["box"] for r in f["rows"]):
        if a >= right or a + u <= x:
            continue
        if low + 4 < b < bottom < b + v:
            bottom = (b - 2) // 2 * 2
        if b < y < b + v < high - 4:
            y = (b + v + 3) // 2 * 2
    return [x, y, right - x, bottom - y]


def touches_edge(crop, size):
    x, y, w, h = crop
    return (
        min(x, size[0] - x - w) <= size[0] * 0.04
        or min(y, size[1] - y - h) <= size[1] * 0.04
    )


def trim_bars(image, crop, rows):
    """Keep quoted pixels but exclude solid black window margins in a still."""
    x, y, w, h = crop
    box = image.crop((x, y, x + w, y + h)).convert("RGB").getbbox()
    if not box:
        return crop
    x0, t, r, b = box
    left, top = x + (x0 + 1) // 2 * 2, y + (t + 1) // 2 * 2
    right, bottom = x + r // 2 * 2, y + b // 2 * 2
    for row in rows:
        a, c, width, height = row["box"]
        if a < left or a + width > right or c < top or c + height > bottom:
            return crop
    return [left, top, right - left, bottom - top]


def hold_until_change(s, event, chosen, crop):
    """Keep a verified result on screen if the product scrolls it away."""
    x, y, w, h = crop
    last = chosen["pts"]
    for f in event["frames"]:
        if f["pts"] <= last:
            continue
        inside = [
            r
            for r in f["rows"]
            if x <= r["box"][0]
            and y <= r["box"][1]
            and sum(r["box"][::2]) <= x + w
            and sum(r["box"][1::2]) <= y + h
        ]
        if not group(s, inside) or f["blocked"]:
            if last - event["up"] >= 500:
                return last
            break
        last = f["pts"]
    return None


def page_geometry(image, rows, point=None):
    """Find a high-contrast 16:9 page surrounding the selected evidence."""
    import numpy as np

    a = np.asarray(image.convert("L"), dtype=np.int16)
    h, w = a.shape
    edges = []
    for axis in (1, 0):
        score = np.abs(np.diff(a, axis=axis)).mean(axis=1 - axis)
        # Count a shadow and its parent edge once.
        peaks = []
        for k in np.argsort(score)[::-1]:
            if score[k] < 14 or len(peaks) == 10:
                break
            if all(abs(k - p) > 5 for p in peaks):
                peaks.append(int(k))
        edges.append([(k + 1, score[k]) for k in sorted(peaks)])
    candidates = []
    for (x, a1), (r, a2) in itertools.combinations(edges[0], 2):
        for (y, b1), (b, b2) in itertools.combinations(edges[1], 2):
            if (r - x) * (b - y) < 0.15 * h * w:
                continue
            if abs((r - x) / (b - y) - 16 / 9) > 0.025:
                continue
            if not all(
                x <= u and u + fw <= r and y <= v and v + fh <= b
                for u, v, fw, fh in (t["box"] for t in rows)
            ):
                continue
            candidates.append((min(a1, a2, b1, b2), x, y, r, b))
    candidates.sort(reverse=True)
    require(
        candidates
        and (len(candidates) == 1 or candidates[0][0] > 1.2 * candidates[1][0]),
        "No unambiguous page enclosing the evidence. Check the frame.",
    )
    _, x, y, r, b = candidates[0]
    if point:
        # Preserve the slide navigator only when the user actually clicked it.
        px, py = point
        require(y <= py < b, "Click outside the visible page strip")
        if px < x:
            x = 0
        if px >= r:
            r = w
    x, y = x // 2 * 2, y // 2 * 2
    return [
        x,
        y,
        min((r + 1) // 2 * 2, w // 2 * 2) - x,
        min((b + 1) // 2 * 2, h // 2 * 2) - y,
    ]


def compile_intent(data, obs):
    validate_intent(data)
    cfg = {k: v for k, v in data.items() if k != "scenes"}
    cfg["shots"] = []
    trace = []
    for n, s in enumerate(data["scenes"]):
        choices = []
        for d in obs:
            for e in d["events"]:
                if s.get("ref", e["ref"]) != e["ref"]:
                    continue
                found = pick(s, e)
                if found:
                    choices.append((d, e, *found))
        require(
            len(choices) == 1,
            f"{s['id']}: {len(choices)} eligible events. Check action, anchor, receipt or ref.",
        )
        d, e, f, rows, matched = choices[0]
        role = s["role"]
        motion = role in MOTION
        point = e["point"] if motion else None
        page = s.get("emphasis") == "page"
        if not page:
            crop = frame_panel(rows, e, f, d["size"], role)
        if page or (not motion and "camera" not in s and touches_edge(crop, d["size"])):
            from PIL import Image

            path = (
                Path("clipy") / d["name"] / "evidence" / f"{e['index']}-{f['tag']}.png"
            )
            require(sha(path) == f["hash"], "Stale page snapshot")
            with Image.open(path) as image:
                crop = (
                    page_geometry(image, rows, point)
                    if page
                    else trim_bars(image, crop, rows)
                )
        x, y, w, h = crop
        ax, ay, aw, ah = rows[0]["box"]
        layout = "hero" if n == 0 else "top" if s.get("sub") else "proof"
        shot = {
            "id": s["id"],
            "title": s["title"],
            "layout": layout,
            "lines": [[s["spoken"], s["caption"]]],
            "take": d["name"],
            "crop": crop,
            "index": e["index"],
            "sample": f["tag"],
            "expect": s["quote"],
        }
        if s.get("sub"):
            shot["sub"] = s["sub"]
        if role in {"answer", "input", "action"}:
            shot["new"] = [s["anchor"]]
        if role in {"click", "submit"}:
            shot["before"] = [s["anchor"]]
        if motion:
            hold = hold_until_change(s, e, f, crop)
            if hold is not None:
                shot["holdAfterMs"] = hold
            prev = d["events"][e["index"] - 1]["up"] if e["index"] else 0
            shot.update(
                motion=True,
                fitLead=True,
                lead=min(1.0, max(0, (e["down"] - prev - 140) / 1000)),
            )
        elif w > 4 * h:
            shot["padding"] = [0, 2 * round((w / 4 - h) / 4)]
        px, py = shot.get("padding", (0, 0))
        rect = [
            max(0, ax - x - 6),
            max(0, ay - y - 4),
            min(aw + 12, w - max(0, ax - x - 6)),
            min(ah + 8, h - max(0, ay - y - 4)),
        ]
        if s.get("emphasis") == "detail":
            shot["focus"] = [
                (ax + aw / 2 - x + px) / (w + 2 * px),
                (ay + ah / 2 - y + py) / (h + 2 * py),
                1.62,
            ]
        elif (
            not motion
            and s.get("emphasis") not in ("plain", "page")
            and len(s["quote"]) > 1
        ):
            shot["mark"] = rect
        if "camera" in s:
            from camera import configure

            shot.pop("mark", None)
            shot.pop("padding", None)
            shot.update(configure(s, d, e, f, rows))
            if motion:
                shot["lead"] = min(1.55, max(0, (e["down"] - prev - 140) / 1000))
        trace.append(
            {
                "id": s["id"],
                "ref": e["ref"],
                "video": d["video"],
                "sourcePng": f["hash"],
                "pts": f["pts"],
                "matchedMs": matched,
                "role": role,
                "boxes": [r["box"] for r in rows],
                "mark": rect,
                "crop": shot["crop"],
            }
        )
        cfg["shots"].append(shot)
    return cfg, trace


def write_project(cfg):
    live = Path("project.json")
    stamp = Path("audit/managed.json")
    require(
        not live.is_symlink()
        and (
            not live.exists()
            or (stamp.exists() and read(stamp)["project"] == sha(live))
        ),
        "Preserve edited project.json. Review project.draft.json separately.",
    )
    save(live, cfg)
    save(
        stamp,
        {
            "project": sha(live),
            "intent": sha(Path("intent.json")),
            "observations": sha(Path("audit/observations.json")),
        },
    )


def direct(args):
    cfg, trace = compile_intent(read(Path("intent.json")), load_verified())
    for k in ("voice", "speed", "click", "music", "chime", "logoSound"):
        value = getattr(args, k, None)
        if value is not None:
            cfg[k] = value
    save("project.draft.json", cfg)
    if args.write:
        write_project(cfg)
        save("audit/bindings.json", trace)
    else:
        save("audit/draft-bindings.json", trace)
    print("Compiled", len(trace), "shots")
