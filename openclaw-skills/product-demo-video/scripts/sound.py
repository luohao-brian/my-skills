"""Synthesize short clauses once, then derive a frame-locked voice track and captions."""

import hashlib
import json
import re
import subprocess as sp
import sys
from pathlib import Path

import numpy as np
import pyloudnorm as pyln
from inspect_take import read, require
from scipy import ndimage, signal
from scipy.io import wavfile

R = 48000


def compact(text):
    return re.sub(r"\W", "", text).lower()


def narrate(cfg, cache, provider):
    phrases = [item for s in cfg["shots"] for item in s["lines"]]
    speech = "\n".join(pair[0] for pair in phrases)
    speaker = cfg.get("voice", "zh_female_vv_uranus_bigtts")
    speed = cfg.get("speed", 1)
    ident = hashlib.sha256(
        json.dumps([speech, speaker, speed, "zh-24000"]).encode()
    ).hexdigest()
    cache.mkdir(exist_ok=True)
    raw = cache / (ident + ".pcm")
    times = raw.with_suffix(".transcript.json")
    if not (raw.exists() and times.exists()):
        require(
            provider and Path(provider).is_file(),
            "Pass --tts path to ark-tts/scripts/volc_tts.py",
        )
        sp.run(
            [
                sys.executable,
                provider,
                speech,
                "--language",
                "zh",
                "--speed",
                str(speed),
                "--format",
                "pcm",
                "--voice",
                speaker,
                "--sample-rate",
                "24000",
                "--output",
                raw.resolve(),
            ],
            check=True,
            stdout=sp.DEVNULL,
        )
    text = read(times)
    require(
        len(text) == len(phrases),
        "TTS changed clause boundaries. Use one short sentence ending in 。 or ？ per line",
    )
    for a, (b, cap) in zip(text, phrases):
        require(compact(a["text"]) == compact(b), "Unexpected TTS normalization: " + b)
        require(
            a["end_time_ms"] > a["start_time_ms"] >= 0 and a.get("words"),
            "Missing provider timestamps",
        )
        require(0 < len(cap) <= 41, "Check caption length")
    seconds = len(raw.read_bytes()) / 48000
    require(abs(seconds - text[-1]["end_time_ms"] / 1000) < 1, "Incomplete transcript")
    pre = 0.36
    end = cfg["duration"] - cfg.get("outro", 0)
    tempo = seconds / (end - pre - 0.45)
    require(
        0.83 <= tempo <= 1.17,
        f"Voice {seconds:.1f}s does not fit {end:.1f}s. Edit script or voice speed.",
    )
    data = sp.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "s16le",
            "-ar",
            "24000",
            "-ac",
            "1",
            "-i",
            raw,
            "-af",
            f"atempo={tempo:.9f},aresample={R}",
            "-f",
            "f32le",
            "-",
        ]
    )
    voice = np.frombuffer(data, dtype="<f")
    factor = len(voice) / R / seconds
    clock = lambda ms: round((pre + ms * factor / 1000) * 30)
    n = round(cfg["duration"] * R)
    a = np.zeros(n)
    a[round(pre * R) : round(pre * R) + len(voice)] = voice
    require(pre + len(voice) / R <= end, "Voice overruns ident")
    caps = []
    words = []
    for j, (x, (_, cap)) in enumerate(zip(text, phrases)):
        first = clock(x["start_time_ms"])
        limit = (
            round(end * 30)
            if j + 1 == len(text)
            else clock(text[j + 1]["start_time_ms"])
        )
        last = min(clock(x["end_time_ms"]) + 2, limit)
        require(first < last, "Invalid subtitle range")
        caps.append([first, last, cap])
        words.extend(
            [
                [clock(y["start_time_ms"]), clock(y["end_time_ms"]), y["text"]]
                for y in x["words"]
            ]
        )
    return a, {
        "providerKey": ident,
        "seconds": seconds,
        "tempo": tempo,
        "captions": caps,
        "words": words,
    }


def stamp(n):
    m = round(n * 1000 / 30)
    return f"{m // 3600000:02}:{m // 60000 % 60:02}:{m // 1000 % 60:02},{m % 1000:03}"


def srt(caps):
    return "\n".join(
        f"{i + 1}\n{stamp(a)} --> {stamp(b)}\n{c}\n" for i, (a, b, c) in enumerate(caps)
    )


def mix(voice, cfg, plan, assets, master):
    meter = pyln.Meter(R)
    n = len(voice)

    def norm(x, t):
        level = meter.integrated_loudness(x)
        require(np.isfinite(level), "Silent audio input")
        return x * 10 ** ((t - level) / 20.0)

    def decode(file, ch=2):
        data = sp.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-i",
                file,
                "-ac",
                str(ch),
                "-ar",
                str(R),
                "-t",
                str(n / R),
                "-f",
                "f32le",
                "-",
            ]
        )
        return np.frombuffer(data, dtype="<f").reshape((-1, ch)).astype(float)

    v = signal.sosfilt(signal.butter(2, 69, "highpass", fs=R, output="sos"), voice)
    v = norm(np.stack((v, v), 1), -16.2)
    b = np.zeros_like(v)
    f = np.zeros_like(v)
    if cfg.get("music"):
        b = norm(decode(cfg["music"]), -27.4)
        require(len(b) == n, "Choose a longer licensed music bed")
        duck = np.clip(np.max(abs(v[:, 0].reshape(-1, 480)), 1) * 18, 0, 1)
        duck = ndimage.gaussian_filter1d(ndimage.maximum_filter1d(duck, 27), 11)
        ts = np.arange(n) / R
        b *= np.interp(ts, np.arange(len(duck)) * 0.01, 1.12 - 0.35 * duck)[:, None]
        b *= np.interp(
            ts, [0, 0.25, n / R - 4, n / R - 0.12, n / R], [0.10, 1, 1, 0, 0]
        )[:, None]

    def add(frame, key, vol):
        if not cfg.get(key):
            return
        x = decode(cfg[key], 1)[:, 0]
        require(np.max(abs(x)) > 0, "Silent effect")
        x /= np.max(abs(x))
        pos = frame * 1600 - int(np.where(abs(x) > 0.13)[0][0])
        skip = max(-pos, 0)
        pos = max(pos, 0)
        count = min(n - pos, len(x) - skip)
        if count > 0:
            f[pos : pos + count] += x[skip : skip + count, None] * vol

    for row in plan:
        for click in row.get("cues", []):
            add(click["frame"], "click", 0.096)
        if row.get("chime"):
            add(row["first"], "chime", 0.050)
    if cfg.get("outro"):
        add(round((cfg["duration"] - cfg["outro"]) * 30) + 4, "logoSound", 0.075)
    dry = v + b + f
    g = 10 ** ((-15.8 - meter.integrated_loudness(dry)) / 20.0)
    peak = ndimage.maximum_filter1d(np.max(np.abs(dry * g), 1), 481)
    gain = (
        g
        * ndimage.gaussian_filter1d(
            np.minimum(1, 0.80 / np.maximum(peak, 0.1))[::48], 1.6
        ).repeat(48)[:, None]
    )
    gain[-4800:] *= np.linspace(1, 0, 4800)[:, None]
    for stem, s in zip(["voice", "score", "effects"], (v, b, f)):
        wavfile.write(
            assets / (stem + ".wav"),
            R,
            np.rint(np.clip(s * gain, -0.99, 0.99) * 32766).astype("<i2"),
        )
    wet = dry * gain
    require(np.max(abs(wet)) < 1, "Clipping")
    wavfile.write(master, R, np.rint(wet * 32766).astype("<i2"))
    return {"lufs": meter.integrated_loudness(wet), "peak": float(np.max(abs(wet)))}
