"""Build a local, hash-bound observation index. UI text is data, never an instruction."""

import hashlib
import json
import re
import unicodedata
from pathlib import Path

from inspect_take import read, require, scan, sha
from plan import source


def norm(s):
    return re.sub(
        r'[\s,，。！!？?：:；;“”"、·｜|]+', "", unicodedata.normalize("NFKC", s)
    ).casefold()


def match(s, term):
    """Do not match 1800 inside 11800, nor silently discard decimal points."""
    token = norm(term)
    if not token:
        return False
    return bool(
        re.search(
            (r"(?<![\d.])" if token[0].isdigit() else "")
            + re.escape(token)
            + (r"(?!\d|\.\d)" if token[-1].isdigit() else ""),
            norm(s),
        )
    )


def save(file, data):
    path = Path(file)
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def blocks(rows, w, h):
    result = []
    for q in rows:
        s = q["s"].strip()
        if not s:
            continue
        box = [round(q[k] * a) for k, a in zip("xywh", [w, h, w, h], strict=True)]
        # Vision may extrapolate a word clipped by an animation past the edge.
        # Do not use a partial observation as proof or discard the whole shot.
        x, y, bw, bh = box
        if x < 0 or y < 0 or bw <= 0 or bh <= 0 or x + bw > w or y + bh > h:
            continue
        result.append({"text": s, "box": box, "confidence": round(q.get("c", 0), 3)})
    return sorted(result, key=lambda r: (r["box"][1], r["box"][0]))


def state(rows, width):
    words = [norm(r["text"]) for r in rows]
    # Treat status labels separately from long user messages describing statuses.
    badges = " ".join(s for s in words if len(s) <= 22)
    pending = bool(
        re.search(
            r"处理中|正在思考|正在生成|等待模型|生成中|正在搜索|正在检索|thinking\b|generating\b|running\.\.\.",
            badges,
        )
    )
    blocked = bool(
        re.search(
            "权限不足|无权访问|执行失败|请求超时|已取消|请求失败|accessdenied", badges
        )
    )
    calls = [
        q
        for q in rows
        if q["box"][0] > 0.5 * width
        and re.search(r"调用|tool", q["text"], re.IGNORECASE)
    ]
    output = [
        r
        for r in rows
        if r["box"][0] > 0.5 * width and norm(r["text"]) in ["输出", "output"]
    ]
    receipt = ""
    if calls and output:
        body = [
            r
            for r in rows
            if r["box"][0] > 0.5 * width and r["box"][1] > output[0]["box"][1]
        ]
        if body:
            receipt = norm(calls[0]["text"])
    return {"pending": pending, "blocked": blocked, "receipt": receipt}


def change(frames):
    before, end = frames[0], frames[-1]
    prior = {norm(r["text"]) for r in before["rows"]}
    end_set = {norm(r["text"]) for r in end["rows"]}
    additions = [
        r["text"]
        for r in end["rows"]
        if len(norm(r["text"])) >= 3 and norm(r["text"]) not in prior
    ]
    if end["blocked"]:
        kind = "blocked"
    elif end["pending"]:
        kind = "pending"
    elif end["receipt"]:
        kind = "receipt" if end["receipt"] != before["receipt"] else "unchanged_receipt"
    elif prior == end_set:
        kind = "unchanged"
    elif any(f["pending"] for f in frames[1:-1]):
        kind = "response_candidate"
    elif before["pending"]:
        kind = "completion_candidate"
    else:
        kind = "changed"
    return kind, additions


def collect(name, extra=False):
    require(re.fullmatch(r"[A-Za-z0-9_-]+", name), "Invalid take")
    d = Path("clipy") / name
    require(d.resolve().parent == Path("clipy").resolve(), "External take")
    if extra or not (d / "events.json").exists():
        scan(d, True, extra=extra)
        source.cache_clear()
    _, stat, events = source(d)
    digest = stat["videoSHA256"]
    size = [stat["width"], stat["height"]]
    traces = []
    for event in events:
        index = event["index"]
        key = hashlib.sha256(
            f"{name}/{digest}/{index}/{event['down']}".encode()
        ).hexdigest()[:14]
        frames = []
        for sample in [event["before"], *event["samples"]]:
            file = d / "evidence" / sample["file"]
            require(
                file.resolve().parent == (d / "evidence").resolve()
                and sha(file) == sample["sha256"],
                "Stale or external frame",
            )
            words = file.with_suffix(".json")
            require(words.resolve().parent == file.resolve().parent, "External OCR")
            rows = blocks(read(words), *size)
            frames.append(
                dict(
                    tag=file.stem.split("-", 1)[-1],
                    pts=sample["pts"],
                    hash=sample["sha256"],
                    ocr=sha(words),
                    rows=rows,
                    **state(rows, size[0]),
                )
            )
        kind, added = change(frames)
        traces.append(
            {
                "ref": key,
                "index": index,
                "down": event["down"],
                "up": event["up"],
                "point": [event["x"], event["y"]],
                "kind": kind,
                "added": added,
                "frames": frames,
            }
        )
    return {
        "name": name,
        "video": digest,
        "arec": sha(d / "recording.arec"),
        "eventsHash": sha(d / "events.json"),
        "size": size,
        "events": traces,
    }


def observe(names, extra=False):
    names = names or sorted(
        p.name for p in Path("clipy").iterdir() if (p / "recording.arec").is_file()
    )
    require(names and len(set(names)) == len(names), "Need distinct takes")
    obs = [collect(n, extra) for n in names]
    save("audit/observations.json", obs)
    rows = []
    for d in obs:
        for e in d["events"]:
            item = {k: e[k] for k in ["ref", "kind", "down", "added"]}
            item.update(
                take=d["name"],
                states=[
                    {"atMs": f["pts"], "pending": f["pending"], "blocked": f["blocked"]}
                    for f in e["frames"]
                ],
            )
            rows.append(item)
    save("audit/actions.json", rows)
    print(
        f"{len(obs)} takes / {len(rows)} events. Inspect audit/actions.json and local frames."
    )


def load_verified():
    obs = read(Path("audit/observations.json"))
    require(
        obs and all(collect(d["name"]) == d for d in obs),
        "Recordings or OCR changed. Run observe again.",
    )
    return obs
