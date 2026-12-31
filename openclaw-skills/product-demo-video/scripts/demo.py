"""Build a local 30 fps PC product demo. Run in a dedicated task workspace."""

import argparse
import json
import re
import subprocess as sp
from pathlib import Path

from inspect_take import read, require, scan, sha
from portable import transferred

ROOT = Path(__file__).resolve().parent


def save(file, data):
    Path(file).write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def ingest(names, defer_pointer=False):
    for name in names:
        require(re.fullmatch(r"[A-Za-z0-9_-]+", name), "Invalid take name")
        d = Path("clipy") / name
        prefix = transferred("recordly/" + name)
        if not (d / "conversion.json").exists():
            sp.run(
                [
                    "node",
                    ROOT / "convert.mjs",
                    prefix + ".mp4",
                    prefix + ".cursor.json",
                    d,
                ],
                check=True,
            )
        require(
            read(d / "conversion.json")["videoSHA256"] == sha(Path(prefix + ".mp4"))
            and read(d / "conversion.json")["sourceCursorSHA256"]
            == sha(Path(prefix + ".cursor.json")),
            "Use a fresh take name for changed inputs",
        )
        if not defer_pointer and not (d / "cursor.json").exists():
            sp.run(
                [
                    "node",
                    ROOT / "render-pointer.mjs",
                    prefix + ".take.json",
                    d,
                    d / "cursor",
                    "cursor",
                ],
                check=True,
            )
        scan(d, True)


def probe(file):
    return json.loads(
        sp.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_streams",
                "-show_format",
                "-of",
                "json",
                file,
            ]
        )
    )


def check(file, duration):
    info = probe(file)
    v = next(t for t in info["streams"] if t["codec_type"] == "video")
    a = next(t for t in info["streams"] if t["codec_type"] == "audio")
    require(
        (v["width"], v["height"], v["avg_frame_rate"], int(v["nb_frames"]))
        == (3840, 2160, "30/1", duration * 30),
        "Check delivery frame count, fps or size",
    )
    require(
        abs(float(a["duration"]) - duration) < 0.05
        and abs(float(v["duration"]) - duration) < 0.02,
        "Duration mismatch",
    )
    require(
        a["codec_name"] == "aac" and int(a["sample_rate"]) == 48000,
        "Audio format mismatch",
    )
    save("audit/probe.json", info)
    print(file, v["nb_frames"], v["codec_name"], a["codec_name"])


def project(cfg):
    name = cfg["project"]
    require(re.fullmatch(r"[A-Za-z0-9_-]+", name), "Invalid workspace folder")
    p = Path(name)
    require(
        (p / "hyperframes.json").is_file(), "Initialize a dedicated HyperFrames project"
    )
    return p


def storyboard(path, cfg, plan, limit, estimated=False):
    book = [
        "# " + cfg["title"],
        "",
        cfg["premise"],
        "",
        "| 秒 | 镜头 | 实录依据 | 旁白 |",
        "| --- | --- | --- | --- |",
    ]
    for x in plan:
        desc = " ".join(m[1] for m in x["lines"])
        book.append(
            f"| {x['start']:.2f}–{x['end']:.2f} | {x['title'].replace('*', '')} | {x['take']} 第{x['index'] + 1}次点击，取样 {x['evidence']['pts'] / 1000:.2f} 秒 | {desc} |"
        )
    if cfg.get("outro"):
        book.append(
            f"| {limit / 30:.2f}–{cfg['duration']} | 品牌落版 | 官方素材 | 无 |"
        )
    if estimated:
        book[1] = "\n配音前草案。时长按句子长度估算，最终以配音和原片校验为准。\n"
    path.write_text("\n".join(book) + "\n")


def draft(rows, limit):
    """Give the editor a rough cut without transmitting a script or invoking TTS."""
    from plan import make_plan

    weights = [max(3, sum(len(m[0]) for m in row["lines"])) for row in rows]
    require(limit >= 30 * len(rows), "Too many scenes for the duration")
    remaining = limit - 30 * len(rows)
    first = 0
    cuts = []
    for j, row in enumerate(rows):
        stop = 30 * (j + 1) + round(remaining * sum(weights[: j + 1]) / sum(weights))
        count = stop - first
        try:
            piece = make_plan(
                [row], {"captions": [[0, count, m[1]] for m in row["lines"]]}, count
            )[0]
        except ValueError as error:
            piece = dict(row, cues=[], timingWarning=str(error))
            print("Check estimated duration for", row["id"], str(error))
        for cue in piece["cues"]:
            cue["frame"] += first
        piece.update(first=first, stop=stop, start=first / 30, end=stop / 30)
        cuts.append(piece)
        first = stop
    return cuts


def compile_project(cfg, tts, dry):
    from compose import build
    from plan import cursor, make_plan, media, resolve
    from sound import mix, narrate, srt

    p = project(cfg)
    assets = p / "assets"
    require(
        isinstance(cfg["duration"], int) and cfg["duration"] >= 8, "Use whole seconds"
    )
    require(cfg["title"] and cfg["premise"], "Include a title and premise")
    outro = cfg.get("outro", 0)
    limit = round((cfg["duration"] - outro) * 30)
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
    for q in cfg["shots"]:
        require(
            re.fullmatch("[A-Za-z][A-Za-z0-9_-]*", q["id"]) and q["id"] not in ids,
            "Duplicate or invalid scene id",
        )
        ids.add(q["id"])
        require(
            q.get("title")
            and (
                q.get("layout", "top") in ("hero", "top", "proof", "side", "workspace")
            ),
            "Check title and layout",
        )
        require(
            q["lines"]
            and all(
                isinstance(m, list)
                and len(m) == 2
                and all(isinstance(x, str) and x.strip() for x in m)
                for m in q["lines"]
            ),
            "Missing narration",
        )
    require(
        cfg["shots"] and limit > 0 and 0 <= outro < cfg["duration"],
        "Check scene and ident duration",
    )
    files = [
        "title.ttf",
        "caption.ttf",
        "ByteSans-Regular.ttf",
        "ByteSans-Medium.ttf",
        "ByteSans-Bold.ttf",
        "day.png",
        "noon.png",
        "gsap.min.js",
    ]
    if outro:
        files.append("brand.mp4")
        require(
            abs(float(probe(assets / "brand.mp4")["format"]["duration"]) - outro)
            < 0.04,
            "Check ident duration",
        )
    for f in files:
        require((assets / f).is_file(), "Missing " + f)
    rows = [resolve(q) for q in cfg["shots"]]
    for row in rows:
        if row.get("motion"):
            cursor(Path("clipy") / row["take"])
    save("audit/evidence.json", rows)
    if dry:
        rough = draft(rows, limit)
        save("audit/draft-cuts.json", rough)
        storyboard(Path("audit/STORYBOARD-draft.md"), cfg, rough, limit, True)
        print("audit/STORYBOARD-draft.md")
        return
    voice, timing = narrate(cfg, Path("voice"), tts)
    plan = make_plan(rows, timing, limit)
    save("audit/plan.json", plan)
    save("audit/timing.json", timing)
    for item in plan:
        media(item, assets)
    save("audit/mix.json", mix(voice, cfg, plan, assets, Path("audit/master.wav")))
    (p / "captions.srt").write_text(srt(timing["captions"]))
    build(p, cfg, plan, timing)
    storyboard(p / "STORYBOARD.md", cfg, plan, limit)
    save(
        "audit/build.json",
        {
            "manifest": sha(Path("project.json")),
            "project": {
                str(u): sha(u)
                for u in [
                    p / "index.html",
                    *p.glob("compositions/*.html"),
                    *assets.glob("*"),
                    Path("audit/master.wav"),
                    Path("audit/plan.json"),
                    Path("audit/timing.json"),
                ]
                if u.is_file() and not u.name.startswith(".")
            },
        },
    )
    print(p / "STORYBOARD.md")


def release(cfg, hf, target):
    require(hf, "Choose a HyperFrames CLI via --hf")
    p = project(cfg)
    target = Path(target).resolve()
    require(not target.exists() and target.suffix == ".mp4", "Use a new MP4 output")
    target.parent.mkdir(parents=True, exist_ok=True)
    digest = read(Path("audit/build.json"))
    require(
        sha(Path("project.json")) == digest["manifest"]
        and all(sha(Path(f)) == v for f, v in digest["project"].items()),
        "Build changed. Rebuild and review frames.",
    )
    launch = str(Path(hf).resolve()) if "/" in hf else hf
    plate = Path("audit") / (target.stem + ".mov")
    require(not plate.exists(), "Choose a new render name")
    sp.run([launch, "check", "--json"], cwd=p, check=True)
    sp.run(
        [
            launch,
            "render",
            "--format",
            "mov",
            "--prores-profile",
            "hq",
            "--quality",
            "delivery",
            "--workers",
            "4",
            "--fps",
            "30",
            "--no-best-effort",
            "--frames-cache-dir",
            "off",
            "-o",
            plate.resolve(),
        ],
        cwd=p,
        check=True,
    )
    sp.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-n",
            "-i",
            plate,
            "-i",
            "audit/master.wav",
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-vf",
            "scale=iw:ih:out_color_matrix=bt709:flags=accurate_rnd+full_chroma_int,format=p010le",
            "-color_primaries",
            "bt709",
            "-colorspace",
            "bt709",
            "-color_trc",
            "bt709",
            "-c:v",
            "hevc_videotoolbox",
            "-tag:v",
            "hvc1",
            "-profile:v",
            "main10",
            "-b:v",
            "26000k",
            "-maxrate",
            "48M",
            "-g",
            "60",
            "-c:a",
            "aac",
            "-b:a",
            "256k",
            "-movflags",
            "+faststart",
            "-metadata",
            "title=" + cfg["title"],
            target,
        ],
        check=True,
    )
    check(target, cfg["duration"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    cmd = p.add_subparsers(dest="cmd", required=True)
    ing = cmd.add_parser("ingest")
    ing.add_argument("names", nargs="+")
    ing.add_argument("--defer-pointer", action="store_true")
    observe = cmd.add_parser("observe", help="Build local evidence before scripting")
    observe.add_argument("names", nargs="*")
    observe.add_argument(
        "--probe", action="store_true", help="Rescan and fill long gaps"
    )
    a = cmd.add_parser("draft", help="Bind intent.json to verified action evidence")
    a.add_argument(
        "--write",
        action="store_true",
        help="Manage project.json without replacing manual edits",
    )
    for key in ("voice", "click", "music", "chime", "logoSound"):
        a.add_argument("--" + key)
    a.add_argument("--speed", type=float)
    v = cmd.add_parser("verify-visual", help="Review a 4K proof or an encoded edit")
    v.add_argument("target", nargs="?", type=Path)
    v.add_argument("--hf")
    v.add_argument("--refine", action="store_true")
    import motion_review

    motion_review.arguments(cmd)
    cmd.add_parser("plan")
    cmd.add_parser("build").add_argument("--tts")
    r = cmd.add_parser("render")
    r.add_argument("--hf", required=True)
    r.add_argument("target")
    cmd.add_parser("check").add_argument("target")
    args = p.parse_args()
    require(
        not Path.cwd().resolve().is_relative_to(ROOT.parent),
        "Use a separate task workspace",
    )
    if args.cmd == "ingest":
        return ingest(args.names, args.defer_pointer)
    if args.cmd == "observe":
        from observations import observe

        return observe(args.names, args.probe)
    if args.cmd == "draft":
        from director import direct

        return direct(args)
    cfg = read(Path("project.json"))
    Path("audit").mkdir(exist_ok=True)
    if args.cmd == "review-motion":
        return motion_review.review_motion(cfg, args)
    if args.cmd == "verify-visual":
        from visual_review import verify_visual

        return verify_visual(cfg, args)
    if args.cmd in ("plan", "build"):
        compile_project(cfg, getattr(args, "tts", None), args.cmd == "plan")
    elif args.cmd == "render":
        release(cfg, args.hf, args.target)
    else:
        check(args.target, cfg["duration"])


if __name__ == "__main__":
    main()
