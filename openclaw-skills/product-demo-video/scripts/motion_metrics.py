"""Pixel and audio measurements in the final edit. Frame numbers are zero-based."""

import math
import subprocess as sp
from pathlib import Path

import cv2
import numpy as np
from compose import viewport
from inspect_take import read, require
from plan import source
from scipy import signal
from scipy.io import wavfile


def offset(actual, stem, start, stop, margin=19200):
    """Normalized correlation, in samples. Positive means the encoded sound is late."""
    start = max(start, 0)
    stop = min(stop, len(stem))
    x = stem[start:stop].astype(float)
    lo = max(0, start - margin)
    y = actual[lo : stop + margin].astype(float)
    if len(x) < 480 or len(y) < len(x) or np.max(np.abs(x)) < 1e-5:
        return None
    x -= x.mean()
    n = len(x)
    power = np.concatenate(([0.0], np.cumsum(y * y)))
    norm = np.sqrt(np.maximum((power[n:] - power[:-n]) * np.dot(x, x), 1e-12))
    corr = signal.correlate(y, x, mode="valid", method="fft") / norm
    p = int(corr.argmax())
    return {
        "ms": round((p + lo - start) / 48, 2),
        "correlation": round(float(corr[p]), 3),
    }


def sound_check(target, assets, plan, timing, info):
    def stem(f):
        rate, s = wavfile.read(f)
        require(
            rate == 48000 and s.ndim == 2 and s.dtype == np.int16,
            "Use original 48 kHz stems",
        )
        return s.mean(axis=1) / 32768

    data = sp.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            target,
            "-map",
            "0:a:0",
            "-ac",
            "1",
            "-ar",
            "48000",
            "-f",
            "f32le",
            "-",
        ]
    )
    actual = np.frombuffer(data, dtype="<f4")
    master = stem(Path("audit/master.wav"))
    voice = stem(assets / "voice.wav")
    fx = stem(assets / "effects.wav")
    bed = voice + stem(assets / "score.wav")
    pts = {
        s["codec_type"]: float(s["start_time"])
        for s in info["streams"]
        if s["codec_type"] in ("video", "audio")
    }
    delta = round((pts["audio"] - pts["video"]) * 48000)
    if delta:
        require(abs(delta) < len(master), "Audio outside video")
        actual = np.pad(actual, (max(delta, 0), 0))[max(-delta, 0) :]
    require(
        abs(len(master) - len(actual)) <= 2400,
        "Check decoded audio duration and timestamps",
    )
    refs = {}
    for s, cap in zip(plan, timing["captions"], strict=True):
        begin, end = s["first"] * 1600, s["stop"] * 1600
        sample = {
            "mix": offset(actual, master, begin, end),
            "voice": offset(actual, voice, cap[0] * 1600, cap[1] * 1600),
        }
        if s["cues"]:
            center = s["cues"][0]["frame"] * 1600
            ref = sample["voice"] or sample["mix"]
            delay = round(48 * ref["ms"]) if ref else 0
            # Remove aligned speech and score, never subtract an assumed click.
            lo = max(0, center - 24000)
            hi = min(len(actual), len(bed) + delay, center + 30000)
            lo = max(lo, delay)
            residual = actual[lo:hi] - bed[lo - delay : hi - delay]
            sample["effect"] = offset(
                residual, fx[lo:hi], center - lo - 800, center - lo + 7200
            )
            attacks = np.flatnonzero(np.abs(fx[center - 1600 : center + 3200]) > 0.011)
            sample["effectOnsetMs"] = (
                round((int(attacks[0]) - 1600) / 48, 2) if len(attacks) else None
            )
        refs[s["id"]] = sample
    return refs


def trajectory(s):
    """Validate AREC including visible motion against native telemetry and the cut."""
    d = Path("clipy") / s["take"]
    _, stat, events = source(d)
    require(stat["videoSHA256"] == s["sourceHash"], "Stale video binding")
    event = events[s["index"]]
    (cue,) = s["cues"]
    frame = cue["frame"]
    require(
        cue["index"] == event["index"]
        and cue["sourceMs"] == event["down"]
        and frame == s["first"] + round(event["down"] * 0.03) - s["sourceFirst"]
        and s["first"] <= frame < s["stop"],
        "AREC click differs from the current edit",
    )
    (l, t, w, h), scale = viewport(s)
    x, y, _, _ = s["crop"]

    def project(a, b):
        return [round((l + (a - x) * scale) / 2), round((t + (b - y) * scale) / 2)]

    points = {}
    for p in read(d / "recording.cursor.json")["events"]:
        n = s["first"] + round(p["time_ms"] * 0.03) - s["sourceFirst"]
        if s["first"] <= n <= frame and p["time_ms"] <= event["down"]:
            points[n] = project(p["x"], p["y"])
    click = project(event["x"], event["y"])
    require(
        points.get(frame) == click
        and l <= click[0] * 2 <= l + w
        and t <= click[1] * 2 <= t + h,
        "Click outside viewport",
    )
    return points, scale / 2


def guide_pixels(tile, radius):
    """Fraction of angles meeting a blue annulus near a raw sample, never infer a click from it."""
    if radius + 6 >= min(tile.shape[:2]) / 2:
        return 0.0
    theta = np.arange(64) * math.pi / 32
    d = np.arange(max(1, round(radius) - 4), round(radius) + 5)[:, None]
    x = (tile.shape[1] // 2 + np.rint(np.cos(theta) * d)).astype(int)
    y = (tile.shape[0] // 2 + np.rint(np.sin(theta) * d)).astype(int)
    b, g, r = tile[y, x].astype(np.int16).transpose(2, 0, 1)
    return round(float(((b - r > 65) & (b - g > 35) & (b > 149)).any(axis=0).mean()), 2)


def detect_pointer(tile, scale):
    """Measure a visible arrow tip, independently of its expected position. Other styles may abstain."""
    k = max(10, round(48 * scale))
    if k > min(tile.shape[:2]) // 2:
        return None
    margin = max(3, k // 5)
    pattern = np.full((k + margin * 2, k + margin * 2), 247, dtype=np.uint8)
    triangle = np.round(
        np.array([[0, 0], [0.28, 1], [0.49, 0.57], [1, 0.41]]) * k
    ).astype(np.int32)
    cv2.fillPoly(pattern, [triangle + margin], 12, lineType=cv2.LINE_AA)
    score = cv2.matchTemplate(
        cv2.cvtColor(tile, cv2.COLOR_BGR2GRAY), pattern, cv2.TM_CCOEFF_NORMED
    )
    _, conf, _, (a, b) = cv2.minMaxLoc(score)
    if conf < 0.64:
        # A light outline is more discriminative than the fill over dark slides.
        pattern[:] = 30
        border = (
            np.round(
                np.array([[0, 0], [0.24, 1], [0.48, 0.68], [1, 0.57]]) * round(k * 0.90)
            ).astype(np.int32)
            + margin
        )
        cv2.polylines(
            pattern, [border], True, 250, max(2, round(k * 0.13)), cv2.LINE_AA
        )
        cv2.fillPoly(pattern, [border], 10, lineType=cv2.LINE_AA)
        score = cv2.matchTemplate(
            cv2.cvtColor(tile, cv2.COLOR_BGR2GRAY), pattern, cv2.TM_CCOEFF_NORMED
        )
        _, conf, _, (a, b) = cv2.minMaxLoc(score)
        if conf < 0.58:
            return None
    return [
        a + margin - tile.shape[1] // 2,
        b + margin - tile.shape[0] // 2,
        round(conf, 3),
    ]


def patch(img, point, size=288):
    x, y = point
    d = size // 2
    if d <= x <= img.shape[1] - d and d <= y <= img.shape[0] - d:
        return img[y - d : y + d, x - d : x + d].copy()
    return cv2.getRectSubPix(img, (size, size), (float(x), float(y)))


def step_scale(before, after):
    """Estimate scale from tracked UI edges, ignoring the title and caption regions."""
    pts = cv2.goodFeaturesToTrack(before, 150, 0.01, 9)
    if pts is None or len(pts) < 9:
        return None
    follow, mask, err = cv2.calcOpticalFlowPyrLK(
        before, after, pts, None, winSize=(23, 23), maxLevel=3
    )
    use = (mask[:, 0] != 0) & (err[:, 0] < 32)
    if use.sum() < 8:
        return None
    matrix, inliers = cv2.estimateAffinePartial2D(
        pts[use], follow[use], ransacReprojThreshold=1.7
    )
    if matrix is None or inliers.sum() < max(6, use.sum() * 0.42):
        return None
    return round(math.hypot(*matrix[0, :2]), 5)


def zoom_stats(steps, moves):
    stats = []
    for a, b in zip(moves[::2], moves[1::2], strict=True):
        seq = [x for x in steps[a + 1 : b + 1] if x is not None]
        sign = 1 if not stats else -1
        stats.append(
            {
                "span": [a, b],
                "tracked": len(seq),
                "ratio": round(math.prod(seq), 3) if seq else None,
                "peak": round(max((abs(v - 1) for v in seq), default=0), 3),
                "reverse": sum((v - 1) * sign < -0.025 for v in seq),
            }
        )
    return stats


def longest(numbers):
    best = run = 0
    last = -2
    for n in sorted(numbers):
        run = run + 1 if n == last + 1 else 1
        best = max(run, best)
        last = n
    return best


def cue_evidence(frame_data, cue, scale):
    gaps = []
    trail = []
    rings = []
    for n, tile in frame_data.items():
        tip = detect_pointer(tile, scale)
        halo = guide_pixels(tile, 50 * scale)
        if tip:
            dist = round(math.hypot(*tip[:2]), 1)
            if n < cue and halo > 0.67 and dist > max(19, scale * 71):
                gaps.append(n)
            trail.append([n, *tip, halo])
        if cue - 2 <= n <= cue + 5:
            rings.append(
                [
                    n,
                    round(
                        max(
                            guide_pixels(tile, r * scale) for r in (21, 45, 63, 75, 83)
                        ),
                        2,
                    ),
                ]
            )
    return {
        "tipTrace": trail,
        "ringTrace": rings,
        "separated": gaps,
        "consecutive": longest(gaps),
    }


def subtitle_on(frame):
    # The approved PC caption has a dark plate across the centre of the lower safe area.
    return float((frame[986:1036, 850:1070].mean(axis=2) < 163).mean()) > 0.47


def continuity(pointer, raw, cue):
    """Track relative to motion in the source. Smoothing can legitimately lag the raw path."""
    visible = {
        n: (raw[n][0] + dx, raw[n][1] + dy)
        for n, dx, dy, conf, _ in pointer["tipTrace"]
        if n in raw and conf >= 0.58
    }
    steps = {n: math.dist(pt, raw[n - 1]) for n, pt in raw.items() if n - 1 in raw}
    measured = {
        n: math.dist(pt, visible[n - 1])
        for n, pt in visible.items()
        if n - 1 in visible
    }
    confidence = {n: score for n, _, _, score, _ in pointer["tipTrace"]}
    jumps = []
    for n, v in measured.items():
        before = [steps[k] for k in range(n - 4, n + 2) if k in steps]
        if (
            len(before) >= 4
            and min(confidence[n - 1], confidence[n]) >= 0.75
            and v > max(72, max(before) * 2.5)
        ):
            jumps.append(n)
    return {
        "coverage": round(len(visible) / len(raw), 3),
        "maxStepPx": round(max(measured.values()), 1) if measured else None,
        "maxSourceStepPx": round(max(steps.values()), 1) if steps else None,
        "outliers": jumps,
        "landingErrorPx": round(math.dist(visible[cue], raw[cue]), 2)
        if cue in visible
        else None,
    }


def evidence_strip(pointer, tiles, cue, raw):
    # Tiles stay fixed below the actual, uninterrupted 30 fps clip for temporal context.
    def speed(n):
        return math.dist(raw[n], raw[n - 2]) if n - 2 in raw else 0

    pivot = max(pointer["separated"] or list(raw), key=speed)
    wanted = [pivot - 4, pivot, pivot + 4, cue, cue + 2]
    frames = [min(tiles, key=lambda f: abs(f - v)) for v in wanted]
    body = np.zeros((224, 960, 3), np.uint8)
    for i, n in enumerate(frames):
        k = i * 192
        body[32:, k : k + 192] = cv2.resize(
            tiles[n], (192, 192), interpolation=cv2.INTER_AREA
        )
        cv2.putText(
            body,
            f"f{n}  {n - cue:+d}",
            (k + 10, 22),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.57,
            (220, 230, 245),
            1,
            cv2.LINE_AA,
        )
    return body, frames


def write_clip(file, thumbs, strip):
    with sp.Popen(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-y",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "bgr24",
            "-s",
            "960x764",
            "-r",
            "30",
            "-i",
            "pipe:0",
            "-an",
            "-c:v",
            "libx264",
            "-threads",
            "3",
            "-preset",
            "veryfast",
            "-crf",
            "15",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            file,
        ],
        stdin=sp.PIPE,
    ) as proc:
        for pic in thumbs:
            proc.stdin.write(memoryview(pic))
            proc.stdin.write(memoryview(strip))
        proc.stdin.close()
        require(proc.wait() == 0, "Failed to encode review excerpt")


def scan_movie(target, plan, timing, folder):
    """Stream the actual encode once. Keep at most one low-resolution shot in memory."""
    cv2.setNumThreads(1)
    frames = {}
    caps = []
    with sp.Popen(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            target,
            "-map",
            "0:v:0",
            "-an",
            "-vf",
            "scale=1920:1080:flags=area",
            "-pix_fmt",
            "bgr24",
            "-fps_mode",
            "passthrough",
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        stdout=sp.PIPE,
    ) as proc:
        for s in plan:
            (x, y, w, h), _ = viewport(s)
            is_action = bool(s.get("motion"))
            if is_action:
                raw, unit = trajectory(s)
                cue = s["cues"][0]["frame"]
            thumbs = []
            tiles = {}
            prev = None
            steps = []
            moves = s.get("camera", {}).get("moves", [])
            for n in range(s["first"], s["stop"]):
                buf = proc.stdout.read(1920 * 1080 * 3)
                require(len(buf) == 1920 * 1080 * 3, "Unexpected video EOF")
                frame = np.frombuffer(buf, dtype=np.uint8).reshape(1080, 1920, 3)
                caps.append(subtitle_on(frame))
                if not is_action:
                    continue
                if n in raw or cue < n <= cue + 5:
                    tiles[n] = patch(frame, raw.get(n, raw[cue]))
                if moves:
                    region = frame[y // 2 : (y + h) // 2, x // 2 : (x + w) // 2]
                    gray = cv2.resize(
                        cv2.cvtColor(region, cv2.COLOR_BGR2GRAY),
                        (720, round(h / w * 720)),
                        interpolation=cv2.INTER_AREA,
                    )
                    steps.append(step_scale(prev, gray) if prev is not None else None)
                    prev = gray
                thumbs.append(
                    cv2.resize(frame, (960, 540), interpolation=cv2.INTER_AREA)
                )
            if is_action:
                pointer = cue_evidence(tiles, cue, unit)
                pointer["movement"] = continuity(pointer, raw, cue)
                strip, nums = evidence_strip(pointer, tiles, cue, raw)
                ident = s["id"]
                write_clip(folder / (ident + ".mp4"), thumbs, strip)
                require(
                    cv2.imwrite(str(folder / (ident + ".png")), strip),
                    "Cannot write sequence",
                )
                frames[ident] = {
                    "clickFrame": cue,
                    "sourceMs": s["down"],
                    "projectedPx": raw[cue],
                    "samples": len(raw),
                    "tiles": nums,
                    "cursor": pointer,
                    "zoom": zoom_stats(steps, moves),
                    "scaleSteps": steps,
                }
                print(
                    ident,
                    "split",
                    pointer["consecutive"],
                    "tip",
                    len(pointer["tipTrace"]),
                    "zoom",
                    frames[ident]["zoom"],
                    flush=True,
                )
        while proc.stdout.read(2**20):
            pass
        require(proc.wait() == 0, "Movie decode failed")
    for s, cap in zip(plan, timing["captions"], strict=True):
        first, stop = s["first"], s["stop"]
        seen = [n for n in range(first, stop) if caps[n]]
        frames.setdefault(s["id"], {})["caption"] = {
            "expected": cap[:2],
            "observed": [seen[0], seen[-1] + 1] if seen else None,
            "missing": sum(not caps[n] for n in range(cap[0], cap[1])),
        }
    return frames
