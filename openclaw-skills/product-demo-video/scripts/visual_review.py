"""Review the UI separately from authored overlays in proof snapshots and decoded MP4."""

import re
import subprocess as sp
import tempfile
from pathlib import Path

from compose import build, viewport, zone_for
from director import same_row, write_project
from inspect_take import read, require, sha
from observations import blocks, match, norm, save
from PIL import Image
from plan import media, vision

SENSITIVE = re.compile(
    r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}|https?://|(?<!\d)1[3-9]\d{9}(?!\d)|(?:密钥|验证码|访问令牌)\s*[:：]",
    re.IGNORECASE,
)


def limits(shot):
    _, y, _, h = zone_for(shot)
    return y, y + h


def bands(rows, shot):
    minimum, maximum = limits(shot)
    ui = []
    captions = []
    titles = []
    for r in rows:
        x, y, _w, h = r["box"]
        mid = y + h / 2
        if 1940 <= mid:
            captions.append(r)
        elif minimum <= mid < maximum and (shot["layout"] != "side" or x >= 1540):
            ui.append(r)
        elif mid < minimum:
            titles.append(r)
    return ui, captions, titles


def inspect(rows, shot, scene, caption):
    ui, caps, titles = bands(rows, shot)
    missing = [q for q in scene["quote"] if not any(match(r["text"], q) for r in ui)]
    if scene.get("row") and not same_row(ui, scene["row"]):
        missing.append("same_row")
    caption_ok = norm(
        "".join(r["text"] for r in sorted(caps, key=lambda a: a["box"][0]))
    ) == norm(caption)
    bounds = bool(caps) and all(
        640 <= q["box"][0] and sum(q["box"][::2]) <= 3200 for q in caps
    )
    title = match("".join(r["text"] for r in titles), shot["title"].replace("*", ""))
    return {
        "missing": missing,
        "caption": caption_ok,
        "bounds": bounds,
        "title": title,
        "privacy": any(SENSITIVE.search(r["text"]) for r in rows),
    }


def times(plan, timing):
    points = []
    for s, cap in zip(plan, timing["captions"], strict=True):
        start, stop = s["first"], s["stop"]
        if s.get("motion"):
            at = start + round(s["evidence"]["pts"] * 0.03) - s["sourceFirst"]
            if moves := s.get("camera", {}).get("moves"):
                at = max(at, start + moves[1] + 2)
        else:
            at = round(start + (stop - start) * 0.68)
        # A disappearing subtitle is a separate sample from the proof of a click.
        visual = min(stop - 1, max(start, at))
        subtitle = min(cap[1] - 1, max(cap[0], visual))
        points.append((s["id"], visual, subtitle))
    return points


def region_ocr(path, box, scale=1.0):
    """One fixed second view of real pixels. Never pass expected text into OCR."""
    x, y, w, h = box
    with tempfile.TemporaryDirectory(prefix="demo-ocr-") as tmp:
        area = Path(tmp) / "region.png"
        with Image.open(path) as im:
            part = im.crop((x, y, x + w, y + h))
            if scale != 1.0:
                part = part.resize(
                    (round(w * scale), round(h * scale)), Image.Resampling.LANCZOS
                )
            part.save(area)
        sp.run([*vision(), area], check=True)
        result = blocks(read(area.with_suffix(".json")), w, h)
    for q in result:
        q["box"][0] += x
        q["box"][1] += y
    return result


def second_pass(check, frame, another, shot, scene, caption):
    top, _bottom = limits(shot)
    if not check["title"]:
        rows = region_ocr(frame, (116, 0, 3608, top))
        check["title"] = inspect(rows, shot, scene, caption)["title"]
    if check["missing"]:
        rect, _ = viewport(shot)
        rows = region_ocr(frame, rect, 0.8)
        result = inspect(rows, shot, scene, caption)
        check["privacy"] |= result["privacy"]
        if not result["missing"]:
            check["missing"] = []
    if not check["caption"]:
        # A fixed downsample recovers thin Latin strokes missed in mixed CJK captions.
        # Require a complete exact reading at a single scale, never stitch guesses.
        for scale in (1.0, 0.75):
            rows = region_ocr(another, (0, 1936, 3840, 215), scale)
            result = inspect(rows, shot, scene, caption)
            check["privacy"] |= result["privacy"]
            if result["caption"]:
                check["caption"] = True
                check["bounds"] = result["bounds"]
                check["captionScale"] = scale
                break
    return check


def measured(frame, shot, scene, caption, another):
    def read_rows(p):
        with Image.open(p) as im:
            require(im.size == (3840, 2160), "Review 4K builds only")
        return blocks(read(p.with_suffix(".json")), 3840, 2160)

    check = inspect(read_rows(frame), shot, scene, caption)
    if frame != another:
        other = inspect(read_rows(another), shot, scene, caption)
        check.update(
            caption=other["caption"],
            bounds=other["bounds"],
            privacy=check["privacy"] or other["privacy"],
        )
    if check["missing"] or not check["title"] or not check["caption"]:
        original = check.copy()
        check = second_pass(check, frame, another, shot, scene, caption)
        check["initial"] = original
    return dict(id=shot["id"], image=sha(frame), **check)


def verify(frames, files, plan, timing, scenes):
    sp.run([*vision(), *files], check=True)
    photos = dict(zip(frames, files, strict=True))
    checks = []
    for (sid, v, c), s, cap, q in zip(
        times(plan, timing), plan, timing["captions"], scenes, strict=True
    ):
        require(
            sid == q["id"] and cap[2] == q["caption"],
            "Mismatch between intent and edit",
        )
        report = measured(photos[v], s, q, cap[2], photos[c])
        report.update(frame=v, captionFrame=c)
        checks.append(report)
    ok = all(
        not r["missing"]
        and all(r[k] for k in ("caption", "bounds", "title"))
        and not r["privacy"]
        for r in checks
    )
    return {
        "passed": ok,
        "shots": checks,
        "scope": "Sampled text only. Review facts, motion, audio, rights and all privacy-sensitive frames separately.",
    }


def repair(cfg, bindings, report):
    changed = []
    for s, b, r in zip(cfg["shots"], bindings, report["shots"], strict=True):
        require(s["id"] == b["id"] == r["id"], "Evidence order changed")
        if r["missing"] and "focus" in s and not r["privacy"]:
            del s["focus"]
            s["mark"] = b["mark"]
            changed.append(s["id"])
        elif (
            r["missing"]
            and s.get("camera", {}).get("mode") == "follow"
            and not r["privacy"]
        ):
            s["camera"]["mode"] = "window"
            changed.append(s["id"])
    return changed


def verify_visual(cfg, args):
    from demo import compile_project, project

    meta = read(Path("audit/managed.json"))
    require(
        all(
            sha(Path(p)) == meta[k]
            for p, k in [
                ("project.json", "project"),
                ("intent.json", "intent"),
                ("audit/observations.json", "observations"),
            ]
        ),
        "Regenerate the managed draft before review",
    )
    scenes = read(Path("intent.json"))["scenes"]
    bindings = read(Path("audit/bindings.json"))
    require(args.target or args.hf, "Provide an encoded file or --hf for a proof")
    require(
        not args.refine or not args.target, "Refine the proof before the final render"
    )
    stage = "encoded" if args.target else "proof"
    for i in range(2 if args.refine else 1):
        dest = Path(tempfile.mkdtemp(prefix=stage + "-", dir="audit")).resolve()
        if args.target:
            require(args.target.is_file(), "Missing encoded video")
            stamp = read(Path("audit/build.json"))
            require(
                stamp["manifest"] == meta["project"]
                and all(
                    sha(Path(f)) == stamp["project"].get(f)
                    for f in ("audit/timing.json", "audit/plan.json")
                ),
                "Rebuild after changes",
            )
            plan = read(Path("audit/plan.json"))
            timing = read(Path("audit/timing.json"))
        else:
            compile_project(cfg, None, True)
            plan = read(Path("audit/draft-cuts.json"))
            require(
                not any("timingWarning" in s for s in plan),
                "Resolve timingWarning before proof",
            )
            timing = {
                "captions": [[s["first"], s["stop"], s["lines"][0][1]] for s in plan]
            }
        require(
            all(
                b["sourcePng"] == s["evidence"]["sha256"]
                and b["video"] == s["sourceHash"]
                for b, s in zip(bindings, plan, strict=True)
            ),
            "Proof source changed",
        )
        frames = sorted({f for _, v, c in times(plan, timing) for f in (v, c)})
        if args.target:
            expr = "select='" + "+".join(f"eq(n,{f})" for f in frames) + "'"
            sp.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    args.target,
                    "-vf",
                    expr,
                    "-fps_mode",
                    "passthrough",
                    "-start_number",
                    "0",
                    dest / "frame-%05d.png",
                ],
                check=True,
            )
            files = sorted(dest.glob("frame-*.png"))
        else:
            p = project(cfg)
            require(
                not Path("audit/build.json").exists(),
                "Use a fresh proof project before build",
            )
            for s in plan:
                media(s, p / "assets")
            build(p, cfg, plan, timing)
            root = p / "index.html"
            root.write_text(re.sub("<audio [^>]*></audio>", "", root.read_text()))
            hf = str(Path(args.hf).resolve()) if "/" in args.hf else args.hf
            sp.run(
                [
                    hf,
                    "snapshot",
                    "--at",
                    ",".join(f"{n / 30:.6f}" for n in frames),
                    "--output",
                    str(dest),
                ],
                cwd=p,
                check=True,
                stdout=sp.DEVNULL,
            )
            files = []
            for n in frames:
                matches = [
                    f
                    for f in dest.glob("frame-*-at-*s.png")
                    if abs(float(f.stem.split("-at-")[1][:-1]) - n / 30) < 0.01
                ]
                require(len(matches) == 1, f"No unique snapshot at frame {n}")
                files += matches
        report = verify(frames, files, plan, timing, scenes)
        report.update(project=sha(Path("project.json")), directory=dest.name)
        if args.target:
            report["video"] = sha(args.target)
        changed = repair(cfg, bindings, report) if args.refine and i == 0 else []
        report["reframe"] = changed
        save(dest / "report.json", report)
        save("audit/" + stage + "-review.json", report)
        for r in report["shots"]:
            print(
                r["id"],
                r["frame"],
                r["missing"],
                [k for k in ("caption", "bounds", "title") if not r[k]],
                "sensitive" if r["privacy"] else "",
            )
        if not changed:
            break
        write_project(cfg)
        print("Restore context and recheck:", changed)
    require(
        report["passed"],
        f"Review audit/{stage}-review.json. Do not publish unchecked material.",
    )
