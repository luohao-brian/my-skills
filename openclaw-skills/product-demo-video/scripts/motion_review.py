"""Check the encoded edit against the captured operation. A separate candidate is optional."""

import itertools
import math
import re
import shutil
import subprocess as sp
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from inspect_take import read, require, sha
from motion_model import classify, identity, prompt, validate
from observations import save

AUDIT = Path("audit")
READ_FRAMES = 24


def arguments(cmd):
    p = cmd.add_parser(
        "review-motion",
        help="Check actual motion, click feedback, zoom and audio in the encoded 4K movie",
    )
    p.add_argument("target", type=Path)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument(
        "--vision",
        type=Path,
        help="Trusted ark-vision adapter. Requires --share-clips.",
    )
    mode.add_argument(
        "--answers",
        type=Path,
        help="Local visual decisions bound to the review requests",
    )
    p.add_argument(
        "--share-clips",
        action="store_true",
        help="Allow silent action excerpts and timing metrics to be sent to the selected provider",
    )
    redo = p.add_mutually_exclusive_group()
    redo.add_argument(
        "--restore-audio",
        type=Path,
        help="Restore the verified master to a new output only after consistent whole-track lag",
    )
    redo.add_argument(
        "--refine",
        type=Path,
        help="Build and verify exactly one isolated candidate in a new directory",
    )
    p.add_argument(
        "--hf", type=Path, help="Workspace HyperFrames launcher for rebuilding"
    )


def verified(cfg, target):
    from demo import probe, project
    from motion_metrics import trajectory
    from plan import cursor

    p = project(cfg)
    info = probe(target)
    (v,) = [r for r in info["streams"] if r["codec_type"] == "video"]
    (a,) = [r for r in info["streams"] if r["codec_type"] == "audio"]
    require(
        (
            v["width"],
            v["height"],
            v["avg_frame_rate"],
            v["r_frame_rate"],
            int(v["nb_frames"]),
            int(a["sample_rate"]),
        )
        == (3840, 2160, "30/1", "30/1", cfg["duration"] * 30, 48000),
        "Review a 4K, 30 fps, 48 kHz master",
    )
    build = read(AUDIT / "build.json")
    meta = read(AUDIT / "managed.json")
    result = read(AUDIT / "encoded-review.json")
    video = sha(target)
    require(
        result["passed"]
        and result["video"] == video
        and result["project"]
        == build["manifest"]
        == meta["project"]
        == sha(Path("project.json")),
        "Run verify-visual on this exact managed build first",
    )
    require(
        meta["intent"] == sha(Path("intent.json"))
        and meta["observations"] == sha(AUDIT / "observations.json"),
        "Refresh intent and evidence",
    )
    files = build["project"]
    for f in [
        AUDIT / "master.wav",
        AUDIT / "plan.json",
        AUDIT / "timing.json",
        *(p / "assets" / f for f in ["voice.wav", "effects.wav", "score.wav"]),
    ]:
        require(str(f) in files, "Missing build input")
    require(
        all(
            Path(f).resolve().is_relative_to(Path.cwd()) and sha(Path(f)) == value
            for f, value in files.items()
        ),
        "Build inputs changed",
    )
    plan = read(AUDIT / "plan.json")
    timing = read(AUDIT / "timing.json")
    last = 0
    for shot, s, check, cap in zip(
        cfg["shots"], plan, result["shots"], timing["captions"], strict=True
    ):
        require(
            shot["id"] == s["id"] == check["id"]
            and re.fullmatch("[A-Za-z][A-Za-z0-9_-]*", s["id"])
            and re.fullmatch("[A-Za-z0-9_-]+", s["take"]),
            "Invalid shot binding",
        )
        require(
            last == s["first"] <= cap[0] < cap[1] <= s["stop"]
            and cap[2] == shot["lines"][0][1],
            "Bad timeline",
        )
        last = s["stop"]
        if s.get("motion"):
            cursor(Path("clipy") / s["take"])
            trajectory(s)
    require(
        last == round((cfg["duration"] - cfg.get("outro", 0)) * 30), "Incomplete edit"
    )
    require(any(s.get("motion") for s in plan), "No captured operations to review")
    return p, plan, timing, video, info


def timing_issues(facts, has_effect):
    issues = []
    audio = facts["audio"]
    for name, minimum in (("mix", 0.55), ("voice", 0.38), ("effect", 0.10)):
        if name == "effect" and not has_effect:
            continue
        sample = audio.get(name)
        if not sample or sample["correlation"] < minimum:
            issues.append(name + "-unresolved")
        elif abs(sample["ms"]) > 1000 / 30:
            issues.append(name + "-lag")
    onset = audio.get("effectOnsetMs")
    if has_effect and (onset is None or abs(onset) > 33.34):
        issues.append("effect-onset")
    c = facts["caption"]
    if (
        not c["observed"]
        or c["missing"] > 1
        or max(abs(x - y) for x, y in zip(c["expected"], c["observed"], strict=True))
        > 1
    ):
        issues.append("caption-timing")
    return issues


def assess(s, facts, decision, has_effect):
    issues = timing_issues(facts, has_effect and bool(s.get("motion")))
    actions = []
    conflicts = []
    read_frames = None
    if s.get("motion"):
        cursor = facts["cursor"]
        cue = facts["clickFrame"]
        if cursor["consecutive"] >= 2:
            issues.append("detached-guide")
            actions.append("native-pointer")
        ring = [n for n, score in cursor["ringTrace"] if score > 0.68]
        if not ring or min(abs(n - cue) for n in ring) > 2:
            issues.append("click-unconfirmed")
        if any(
            math.hypot(x, y) > 23 and conf > 0.75
            for n, x, y, conf, _ in cursor["tipTrace"]
            if n == cue
        ):
            issues.append("off-target")
        if cursor.get("movement", {}).get("outliers"):
            issues.append("cursor-jump")
        moves = s.get("camera", {}).get("moves")
        if moves:
            settle = max(
                moves[1], round(s["evidence"]["pts"] * 0.03) - s["sourceFirst"]
            )
            read_frames = moves[2] - settle
            if read_frames < READ_FRAMES:
                issues.append("brief-result")
                actions.append("more-reading")
            for z in facts["zoom"]:
                if z["tracked"] < (z["span"][1] - z["span"][0]) * 0.60:
                    issues.append("zoom-unresolved")
                elif (
                    z["reverse"] >= 2
                    or z["ratio"] is None
                    or (z["span"][0] == moves[0] and z["ratio"] < 1.06)
                    or (z["span"][0] == moves[2] and z["ratio"] > 0.96)
                ):
                    issues.append("zoom-direction")
                elif z["peak"] > 0.12:
                    issues.append("fast-zoom")
                    actions.append("gentler-zoom")
        if not decision:
            issues.append("vision-pending")
        else:
            for key in ("pointer", "click", "zoom", "sync"):
                val = decision[key]
                if val == "ok":
                    continue
                if key == "pointer" and val == "split":
                    if cursor["consecutive"] >= 2:
                        continue
                    # A normal click ripple is not a second pointer. Keep the dissent in the audit.
                    lead = [t for t in cursor["tipTrace"] if t[0] < cue - 2]
                    if (
                        len(lead) >= 8
                        and len(lead) >= 0.70 * facts["samples"]
                        and all(t[4] < 0.50 for t in lead)
                        and ring
                        and abs(min(ring) - cue) <= 1
                        and decision["frame"] >= cue
                    ):
                        conflicts.append("normal-post-click-ripple")
                        continue
                issues.append(key + "-" + val)
                if key == "zoom" and moves and val in ("rushed", "lost_context"):
                    actions.append(
                        "stay-wide" if val == "lost_context" else "gentler-zoom"
                    )
    return {
        "conflicts": conflicts,
        "issues": sorted(set(issues)),
        "edits": sorted(set(actions)),
        "readFrames": read_frames,
    }


def revised(shot, s, review):
    """Edit only known controls. No text, external commands or coordinates from a model."""
    edits = review["edits"]
    cam = shot.get("camera")
    if not cam:
        return
    if "stay-wide" in edits:
        cam["mode"] = "window"
        return
    if "gentler-zoom" in edits:
        cam["gentle"] = True
    if "more-reading" in edits:
        path = s["camera"]["path"]
        first = path[0]
        # Trim only idle time. Preserve all movement and at least six frames of context.
        n = next((n for n, x, y in path if math.dist((x, y), first[1:]) > 4), 0)
        lead = s["cues"][0]["frame"] - s["first"]
        trim = READ_FRAMES - review["readFrames"]
        if (
            first[0] <= 1
            and trim <= min(n - 6, lead - 27)
            and all(b[0] - a[0] <= 3 for a, b in itertools.pairwise(path) if a[0] <= n)
        ):
            shot["lead"] = (lead - trim) / 30
        else:
            cam["mode"] = "window"


def candidate(cfg, plan, report, destination):
    from contextlib import chdir
    from copy import deepcopy

    from demo import project
    from director import write_project

    dest = destination.resolve()
    require(not dest.exists(), "Use a fresh candidate directory")
    p = project(cfg)
    out = deepcopy(cfg)
    for s, shot, r in zip(plan, out["shots"], report["shots"], strict=True):
        require(s["id"] == shot["id"] == r["id"], "Review order changed")
        revised(shot, s, r)
    for key in ("music", "click", "chime", "logoSound"):
        if out.get(key):
            out[key] = str(Path(out[key]).resolve(strict=True))
    paths = [p, Path("voice"), *(Path("clipy") / s["take"] for s in plan)]
    require(
        not any(dest.is_relative_to(q.resolve()) for q in paths),
        "Choose a directory outside the input assets",
    )
    dest.mkdir(parents=True)
    (dest / "audit").mkdir()
    for file in [
        Path("intent.json"),
        AUDIT / "bindings.json",
        AUDIT / "observations.json",
    ]:
        shutil.copy2(file, dest / file)
    for path in set(paths):
        require(
            not path.is_symlink() and not any(q.is_symlink() for q in path.rglob("*")),
            "Use local regular files",
        )
        shutil.copytree(path, dest / path)
    with chdir(dest):
        write_project(out)
    save(
        dest / "audit/motion-parent.json",
        {
            "video": report["video"],
            "adjustments": [
                {"id": s["id"], "edits": s["edits"]}
                for s in report["shots"]
                if s["edits"]
            ],
        },
    )
    return dest


def uniform_delay(shots):
    delays = []
    for row in shots:
        values = row["measured"]["audio"]
        for k in ("mix", "voice"):
            v = values[k]
            if not v or v["correlation"] < 0.75:
                return None
            delays.append(v["ms"])
    if (
        len(delays) < 4
        or max(delays) - min(delays) > 8
        or min(abs(t) for t in delays) <= 1000 / 30
    ):
        return None
    return round(sum(delays) / len(delays), 2)


def restore(cfg, args, report):
    """Remux in isolation. Do not apply a uniform shift to a drift or a local defect."""
    from demo import probe
    from motion_metrics import sound_check

    delay = uniform_delay(report["shots"])
    require(delay is not None, "No consistent whole-track lag. Keep the original.")
    dest = args.restore_audio.resolve()
    require(not dest.exists() and dest.suffix == ".mp4", "Choose a new MP4 path")
    dest.parent.mkdir(parents=True, exist_ok=True)
    sp.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-n",
            "-i",
            args.target,
            "-i",
            AUDIT / "master.wav",
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "256k",
            "-movflags",
            "+faststart",
            dest,
        ],
        check=True,
    )
    audio = sound_check(
        dest,
        Path(cfg["project"]) / "assets",
        read(AUDIT / "plan.json"),
        read(AUDIT / "timing.json"),
        probe(dest),
    )
    remaining = {}
    for row in report["shots"]:
        name = row["id"]
        refs = audio[name]
        values = timing_issues(
            {"audio": refs, "caption": row["measured"]["caption"]},
            "effect" in refs and bool(cfg.get("click")),
        )
        if values:
            remaining[name] = values
    save(
        AUDIT / "motion-audio.json",
        {
            "original": report["video"],
            "restored": sha(dest),
            "delayMs": delay,
            "audio": audio,
            "remaining": remaining,
        },
    )
    require(not remaining, "Check output timing. Inspect audit/motion-audio.json")
    print(
        "Restored master. Run verify-visual and review-motion for final acceptance:",
        dest,
    )


def measure(cfg, args):
    from motion_metrics import scan_movie, sound_check

    p, plan, timing, video, info = verified(cfg, args.target)
    folder = AUDIT / "motion" / video[:16]
    folder.mkdir(parents=True, exist_ok=True)
    # Never send arbitrary user-supplied media. Only fresh excerpts from this checked render.
    sounds = sound_check(args.target, p / "assets", plan, timing, info)
    pixels = scan_movie(args.target, plan, timing, folder)
    save(folder / "signals.json", sounds)
    save(folder / "pixels.json", pixels)
    requests = []
    for s in plan:
        name = s["id"]
        facts = pixels[name]
        facts["audio"] = sounds[name]
        if s.get("motion"):
            text = prompt(s, facts)
            clip = folder / (name + ".mp4")
            requests.append(
                {
                    "id": name,
                    "clip": clip.name,
                    "binding": identity(clip, text),
                    "question": text,
                }
            )
    save(folder / "requests.json", {"video": video, "shots": requests})
    decisions = {}
    if args.vision:
        script = args.vision.resolve(strict=True)
        actions = [s for s in plan if s.get("motion")]

        def run(s):
            return classify(s, pixels[s["id"]], folder, script)

        with ThreadPoolExecutor(max_workers=2) as pool:
            for s, data in zip(actions, pool.map(run, actions), strict=True):
                decisions[s["id"]] = data
    if args.answers:
        model = read(args.answers)
        require(model["video"] == video and model["model"], "Foreign review")
        for q, decision in zip(requests, model["shots"], strict=True):
            require(
                q["id"] == decision["id"] and q["binding"] == decision["binding"],
                "Mismatched clip",
            )
            shot = next(s for s in plan if s["id"] == q["id"])
            decisions[q["id"]] = {
                "model": model["model"],
                "binding": q["binding"],
                "decision": validate(decision["decision"], shot),
            }
    checks = []
    for s in plan:
        name = s["id"]
        data = decisions.get(name, {})
        review = assess(s, pixels[name], data.get("decision"), bool(cfg.get("click")))
        checks.append({"id": name, **review, "vision": data, "measured": pixels[name]})
    report = {
        "video": video,
        "project": sha(Path("project.json")),
        "directory": str(folder),
        "shots": checks,
        "passed": not any(r["issues"] for r in checks),
        "coverage": len(decisions),
        "required": len(requests),
    }
    save(folder / "report.json", report)
    save(AUDIT / "motion-review.json", report)
    for r in checks:
        print(r["id"], r["issues"], r["edits"])
    return plan, report


def review_motion(cfg, args):
    require(
        bool(args.vision) == bool(args.share_clips),
        "Sharing requires both --vision and --share-clips",
    )
    if args.refine:
        require(
            args.hf and args.hf.is_file() and (args.vision or args.answers),
            "Specify a reviewer and --hf for a new render",
        )
        require(
            not (AUDIT / "motion-parent.json").exists(),
            "Review the candidate. Automatic refinement is limited to one iteration.",
        )
    plan, report = measure(cfg, args)
    if args.restore_audio:
        return restore(cfg, args, report)
    if report["passed"]:
        print("Motion review passed", report["video"])
        return
    if not args.refine:
        if not (args.vision or args.answers):
            print(
                "Local evidence ready. Vision pending:",
                report["directory"] + "/requests.json",
            )
            return
        raise SystemExit("Check audit/motion-review.json")
    require(
        any(s["edits"] for s in report["shots"]),
        "No safe automatic edit. Inspect the evidence.",
    )
    dest = candidate(cfg, plan, report, args.refine)
    launcher = str(args.hf.resolve())

    def call(*params):
        sp.run(
            [
                sys.executable,
                "-u",
                Path(__file__).resolve().with_name("demo.py"),
                *params,
            ],
            cwd=dest,
            check=True,
        )

    movie = "output/revised.mp4"
    call("verify-visual", "--hf", launcher, "--refine")
    call("build")
    call("render", "--hf", launcher, movie)
    call("verify-visual", movie)
    params = ["--vision", args.vision.resolve(), "--share-clips"] if args.vision else []
    try:
        call("review-motion", movie, *params)
    finally:
        path = dest / AUDIT / "motion-review.json"
        if path.exists():
            after = read(path)
            save(
                AUDIT / "motion-comparison.json",
                {
                    "source": report["video"],
                    "candidate": after["video"],
                    "passed": after["passed"],
                    "shots": [
                        {"id": a["id"], "before": a["issues"], "after": b["issues"]}
                        for a, b in zip(report["shots"], after["shots"], strict=True)
                    ],
                },
            )
    if not args.vision:
        print("Candidate needs fresh local visual decisions", dest)
