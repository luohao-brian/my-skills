#!/usr/bin/env python3
"""Generate, separate, or dub audio with Seed Audio 1.5 on Ark."""

from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import NamedTuple
import urllib.error
import urllib.parse
import urllib.request
import uuid


ENDPOINT = "https://ark.cn-beijing.volces.com/api/v3/contents/generations"
MODEL = "doubao-seed-audio-1-5-261128"
API_KEY_ENV = "ARK_API_KEY"
FORMATS = ("wav", "mp3", "pcm", "ogg_opus")
SAMPLE_RATES = (8000, 16000, 24000, 32000, 44100, 48000)
SUFFIXES = {"ogg_opus": ".ogg"}
PRESETS_PATH = Path(__file__).resolve().parent.parent / "references/preset-voices.json"
ROLES_BY_TYPE = {
    "audio_url": ("reference_audio", "separate_audio"),
    "image_url": ("reference_image",),
    "video_url": ("reference_video", "dubbing_video"),
}
SUBTITLE_INCLUDES = ("subtitles.srt", "subtitles.jsonl")
SOURCE_SUBTITLE_INCLUDES = ("subtitles_source.srt", "subtitles_source.jsonl")
INCLUDES = ("video_url", *SUBTITLE_INCLUDES, *SOURCE_SUBTITLE_INCLUDES)
DUBBING_LANGUAGES = ("zh", "en")
SRT_TIME = r"[0-9]{2,}:[0-5][0-9]:[0-5][0-9],[0-9]{3}"


class SubtitleTiming(NamedTuple):
    source: bytes
    windows: list[tuple[int, int]]


def list_voices(query: str = "") -> list[dict[str, str]]:
    voices = json.loads(PRESETS_PATH.read_text(encoding="utf-8"))["voices"]
    query = query.casefold()
    return [voice for voice in voices if query in voice["name"].casefold()
            or query in voice["id"].casefold() or query in voice["scenario"].casefold()]


def get_api_key() -> str:
    key = os.environ.get(API_KEY_ENV, "").strip()
    if not key:
        raise ValueError(f"missing {API_KEY_ENV}")
    return key


def build_payload(prompt: str, voices: list[str]) -> dict:
    if len(voices) > 6:
        raise ValueError("at most 6 reference voices are supported")
    presets = {voice["id"] for voice in list_voices()} if voices else set()
    content = [{"type": "text", "text": prompt}]
    for voice in voices:
        if voice in presets:
            url = f"speaker://{voice}"
        elif voice.startswith("file://file-"):
            url = voice
        else:
            raise ValueError(f"unknown voice {voice!r}; use --list-voices or a registered file:// ID")
        content.append({"type": "audio_url", "audio_url": {"url": url}, "role": "reference_audio"})
    labels = {int(index) for index in re.findall(r"@(?:音频|Audio)([1-9]\d*)", prompt)}
    expected = set(range(1, len(voices) + 1))
    if labels - expected or (len(voices) > 1 and labels != expected):
        raise ValueError(f"prompt voice labels must match the {len(voices)} --voice values in order")
    return {"model": MODEL, "content": content}


def classify_content(content: object) -> str:
    if not isinstance(content, list) or not content:
        raise ValueError("content must be a nonempty array")
    roles: Counter[str] = Counter()
    texts = 0
    for item in content:
        if not isinstance(item, dict):
            raise ValueError("each content item must be an object")
        kind = item.get("type")
        if kind == "text":
            text = item.get("text")
            if not isinstance(text, str) or not text.strip() or len(text) > 10000:
                raise ValueError("content text must contain 1–10000 characters")
            if "role" in item:
                raise ValueError("text content has no role")
            texts += 1
            continue
        if not isinstance(kind, str) or kind not in ROLES_BY_TYPE:
            raise ValueError(f"unsupported content type: {kind!r}")
        role = item.get("role")
        if role not in ROLES_BY_TYPE[kind]:
            raise ValueError(f"invalid role {role!r} for {kind}")
        media = item.get(kind)
        url = media.get("url") if isinstance(media, dict) else None
        if not isinstance(url, str) or not url.strip():
            raise ValueError(f"{kind}.url is required for {role}")
        if role == "separate_audio" and url.startswith(("speaker://", "file://")):
            raise ValueError("separate_audio requires a recording URL or data URI")
        roles[role] += 1

    if roles["dubbing_video"]:
        if roles != {"dubbing_video": 1} or texts:
            raise ValueError("video dubbing takes exactly one dubbing_video and no text")
        return "video_dubbing"
    if texts != 1:
        raise ValueError("text generation, reference generation, and separation require one text item")
    if roles["separate_audio"]:
        if roles != {"separate_audio": 1}:
            raise ValueError("audio separation takes exactly one separate_audio with the text instructions")
        return "audio_separation"
    if roles["reference_image"] and roles != {"reference_image": 1}:
        raise ValueError("image reference takes one image without audio or video references")
    if roles["reference_video"] > 1 or roles["reference_audio"] > 6:
        raise ValueError("reference generation takes at most one video and six audio references")
    return "reference_to_audio" if roles else "text_to_audio"


def prepare_payload(payload: dict, audio_format: str | None, sample_rate: int | None) -> str:
    model = payload.setdefault("model", MODEL)
    if not isinstance(model, str) or (model != MODEL and not re.fullmatch(r"ep-[\w-]+", model)):
        raise ValueError(f"model must be {MODEL} or a Seed Audio 1.5 endpoint ID")
    content = payload.get("content")
    task = classify_content(content)
    audio_format = audio_format or payload.get("output_format", "wav")
    if audio_format not in FORMATS:
        raise ValueError(f"invalid output_format: {audio_format!r}")
    payload["output_format"] = audio_format
    settings = payload.setdefault("audio_config", {})
    if not isinstance(settings, dict):
        raise ValueError("audio_config must be an object")
    default_rate = 48000 if audio_format == "ogg_opus" else 44100
    rate = sample_rate if sample_rate is not None else settings.get("sample_rate", default_rate)
    if type(rate) is not int or rate not in SAMPLE_RATES or (audio_format == "ogg_opus" and rate != 48000):
        raise ValueError(f"invalid sample_rate {rate!r} for {audio_format}; ogg_opus uses 48000 Hz")
    settings["sample_rate"] = rate
    if task in ("audio_separation", "video_dubbing") and settings.keys() & {
        "speech_rate", "loudness_rate", "pitch_rate",
    }:
        raise ValueError("speech_rate, loudness_rate, and pitch_rate require a generation task")

    dubbing = payload.get("dubbing_config")
    if task == "video_dubbing":
        target_language = dubbing.get("target_language") if isinstance(dubbing, dict) else None
        if target_language not in DUBBING_LANGUAGES:
            raise ValueError("dubbing_config.target_language must be zh (Mandarin Chinese) or en (English)")
        if "custom_subtitle" in dubbing:
            subtitle = dubbing["custom_subtitle"]
            if ("glossaries" in dubbing or not isinstance(subtitle, dict)
                    or subtitle.get("format") != "srt" or not isinstance(subtitle.get("url"), str)
                    or not subtitle["url"].startswith(("https://", "http://", "tos://"))):
                raise ValueError("custom_subtitle requires an SRT URL and is exclusive with glossaries")
    elif "dubbing_config" in payload:
        raise ValueError("dubbing_config requires a dubbing_video")

    include = payload.get("include", [])
    if not isinstance(include, list) or any(item not in INCLUDES for item in include):
        raise ValueError(f"include must be an array of: {', '.join(INCLUDES)}")
    if task == "audio_separation" and include:
        raise ValueError("audio separation returns audio tracks only")
    if task != "video_dubbing" and any(item in SOURCE_SUBTITLE_INCLUDES for item in include):
        raise ValueError("source subtitles require a dubbing_video")
    if "video_url" in include:
        if not any(item["type"] == "video_url" for item in content):
            raise ValueError("include video_url requires a reference or dubbing video")
        if settings.get("speech_rate", 0) != 0:
            raise ValueError("keep the original speed when returning a video")
    return task


def generate(payload: dict, key: str, timeout: int) -> dict:
    request = urllib.request.Request(
        ENDPOINT,
        data=json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        with exc:
            detail = exc.read(4000).decode("utf-8", "replace").replace(key, "[REDACTED]")
            request_id = exc.headers.get("X-Request-Id", "") if exc.headers else ""
        raise RuntimeError(f"Ark HTTP {exc.code} (request_id={request_id}): {detail}") from exc
    if not isinstance(data, dict):
        raise RuntimeError("Ark returned a non-object response")
    if data.get("error"):
        raise RuntimeError(f"Ark request {data.get('id')}: {data['error']}")
    return data


def collect_artifacts(data: dict, audio_format: str, video_suffix: str) -> list[dict]:
    content = data.get("content")
    if not isinstance(content, dict) or not isinstance(content.get("audios"), list) or not content["audios"]:
        raise RuntimeError(f"Ark request {data.get('id')} returned no audio tracks")
    artifacts = []
    suffix = SUFFIXES.get(audio_format, f".{audio_format}")
    for index, audio in enumerate(content["audios"], start=1):
        if not isinstance(audio, dict):
            raise RuntimeError("Ark returned an invalid audio track")
        name = f"audio{suffix}" if len(content["audios"]) == 1 else f"track-{index:02d}{suffix}"
        artifact = {"kind": "audio", "name": name, "url": audio.get("url")}
        if "type" in audio:
            artifact["track_type"] = audio["type"]
        if "description" in audio:
            artifact["description"] = audio["description"]
        artifacts.append(artifact)

    for key in ("subtitles", "subtitles_source"):
        subtitles = content.get(key, [])
        if not isinstance(subtitles, list):
            raise RuntimeError(f"Ark returned an invalid {key} list")
        for index, subtitle in enumerate(subtitles, start=1):
            if not isinstance(subtitle, dict) or subtitle.get("format") not in ("srt", "jsonl"):
                raise RuntimeError(f"Ark returned an invalid {key} item")
            prefix = "source-subtitles" if key == "subtitles_source" else "subtitles"
            fmt = subtitle["format"]
            artifacts.append({
                "kind": "subtitle", "name": f"{prefix}-{index:02d}.{fmt}", "url": subtitle.get("url"),
                "format": fmt, "channel": "source" if key == "subtitles_source" else "generated",
            })

    if content.get("video_url"):
        url = content["video_url"]
        if not isinstance(url, str):
            raise RuntimeError("Ark returned an invalid video URL")
        suffix = Path(urllib.parse.urlsplit(url).path).suffix.lower()
        suffix = suffix if suffix in (".mp4", ".mov") else video_suffix
        artifacts.append({"kind": "video", "name": f"video{suffix}", "url": url})
    for artifact in artifacts:
        url = artifact["url"]
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            raise RuntimeError(f"Ark returned an invalid download URL for {artifact['name']}")
    return artifacts


def download_artifact(url: str, destination: Path, timeout: int) -> int:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response, destination.open("wb") as file:
            shutil.copyfileobj(response, file)
    except urllib.error.HTTPError as exc:
        exc.close()
        raise RuntimeError(f"downloading {destination.name} failed with HTTP {exc.code}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"downloading {destination.name} failed: {exc.reason}") from exc
    size = destination.stat().st_size
    if not size:
        raise RuntimeError(f"Ark returned an empty {destination.name}")
    return size


def read_subtitle_url(path: Path) -> str:
    address = path.read_text(encoding="utf-8-sig").strip()
    if address.startswith("env:"):
        variable = address.removeprefix("env:")
        if not re.fullmatch(r"[A-Z_][A-Z0-9_]*", variable):
            raise ValueError("invalid subtitle URL environment variable name")
        address = os.environ.get(variable, "").strip()
        if not address:
            raise ValueError(f"missing subtitle URL in {variable}")
    if not address or any(char.isspace() for char in address):
        raise ValueError("--subtitle-url-file must resolve to one subtitle URL")
    return address


def read_srt_windows(url: str, local_copy: Path | None, timeout: int) -> SubtitleTiming:
    if local_copy is not None:
        source = local_copy.read_bytes()
    else:
        if not url.startswith(("https://", "http://")):
            raise ValueError("pass a local SRT copy to --mute-outside-srt when using a TOS URI")
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                source = response.read()
        except urllib.error.HTTPError as exc:
            exc.close()
            raise RuntimeError(f"reading input SRT failed with HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError("reading input SRT failed") from exc

    def milliseconds(value: str) -> int:
        h, m, s, ms = map(int, re.split("[:,]", value))
        return ((h * 60 + m) * 60 + s) * 1000 + ms

    windows = []
    text = source.decode("utf-8-sig")
    for cue in re.split(r"\n[ \t]*\n", "\n".join(text.splitlines()).strip()):
        lines = cue.splitlines()
        timing = re.fullmatch(rf"\s*({SRT_TIME})\s*-->\s*({SRT_TIME})\s*", lines[1]) if len(lines) >= 3 else None
        if timing is None or not lines[0].strip().isdigit() or not any(line.strip() for line in lines[2:]):
            raise ValueError("input SRT must have numbered cues with timestamps and text")
        start, end = map(milliseconds, timing.groups())
        if not 0 < end - start <= 15000 or (windows and start < windows[-1][1]):
            raise ValueError("input SRT cues must be ordered, nonoverlapping, and at most 15 seconds")
        windows.append((start, end))
    return SubtitleTiming(source, windows)


def mute_outside_srt(
    original: Path, destination: Path, kind: str, windows: list[tuple[int, int]], timeout: int
) -> None:
    enabled = "+".join(f"gte(t,{start / 1000:.3f})*lt(t,{end / 1000:.3f})" for start, end in windows)
    audio_filter = f"asetpts=N/SR/TB,aeval=exprs='val(ch)*({enabled})':c=same"
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(original)]
    if kind == "video":
        command += ["-map", "0:v:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k"]
    else:
        fmt = original.suffix.lstrip(".")
        command += ["-f", fmt]
        if fmt == "ogg":
            command += ["-c:a", "libopus"]
    command += ["-map", "0:a:0", "-af", audio_filter, str(destination)]
    try:
        subprocess.run(command, check=True, capture_output=True, timeout=timeout)
    except subprocess.CalledProcessError as exc:
        error = exc.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"applying SRT timing to {kind} failed: {error}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"applying SRT timing to {kind} timed out") from exc


def save_artifacts(
    artifacts: list[dict], output: Path | None, output_dir: Path, timeout: int,
    *, subtitle_timing: SubtitleTiming | None = None,
) -> list[dict]:
    if output and sum(item["kind"] == "audio" for item in artifacts) != 1:
        raise ValueError("multiple audio tracks require --output-dir")
    parent = output.parent if output else output_dir
    parent.mkdir(parents=True, exist_ok=True)
    run_id = uuid.uuid4().hex[:12]
    directory = parent / (f"{output.stem}-artifacts-{run_id}" if output else f"audio-{run_id}")
    delivered = []
    with tempfile.TemporaryDirectory(prefix=".seed-audio-", dir=parent) as temporary:
        staging = Path(temporary) / "artifacts"
        staging.mkdir()
        for index, artifact in enumerate(artifacts):
            name = artifact["name"]
            primary = output is not None and index == 0
            staged_path = Path(temporary) / "primary" if primary else staging / name
            size = download_artifact(artifact["url"], staged_path, timeout)
            path = output if primary else directory / name
            item = {
                **{key: value for key, value in artifact.items() if key not in ("url", "name")},
                "local_path": str(path), "bytes": size,
            }
            if subtitle_timing is not None and artifact["kind"] in ("audio", "video"):
                original_name = f"{Path(name).stem}-provider{Path(name).suffix}"
                original = staging / original_name
                staged_path.replace(original)
                mute_outside_srt(original, staged_path, artifact["kind"], subtitle_timing.windows, timeout)
                item["bytes"] = staged_path.stat().st_size
                item["provider_local_path"] = str(directory / original_name)
            delivered.append(item)
        if subtitle_timing is not None:
            input_name = "input-subtitles.srt"
            (staging / input_name).write_bytes(subtitle_timing.source)
            delivered.append({
                "kind": "subtitle", "format": "srt", "channel": "input",
                "local_path": str(directory / input_name), "bytes": len(subtitle_timing.source),
            })
        publish_directory = not output or len(delivered) > 1
        if publish_directory:
            staging.replace(directory)
        if output:
            try:
                (Path(temporary) / "primary").replace(output)
            except OSError:
                if publish_directory:
                    shutil.rmtree(directory)
                raise
    return delivered


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("prompt", nargs="?", help="Scene or sound-effect description")
    source.add_argument("--prompt-file", type=Path, help="UTF-8 scene prompt")
    source.add_argument("--request-file", type=Path, help="Native Seed Audio 1.5 request JSON")
    source.add_argument("--list-voices", nargs="?", const="", metavar="QUERY", help="List or search preset voices")
    parser.add_argument("--voice", action="append", default=[], help="Preset speaker ID or registered file:// ID in @音频N order")
    parser.add_argument("--include", choices=INCLUDES, action="append", help="Request an additional artifact")
    parser.add_argument("--subtitle-url-file", type=Path, help="External SRT URL or env:VARIABLE reference")
    parser.add_argument(
        "--mute-outside-srt", nargs="?", const=True, type=Path, metavar="LOCAL_SRT",
        help="Mute delivered audio outside the input SRT cues. Pass a local SRT copy for TOS URIs.",
    )
    output_group = parser.add_mutually_exclusive_group()
    output_group.add_argument("--output", type=Path, help="Output path for a single audio track")
    output_group.add_argument("--output-dir", type=Path, help="Parent directory for a new folder of artifacts")
    parser.add_argument("--format", choices=FORMATS)
    parser.add_argument("--sample-rate", type=int, choices=SAMPLE_RATES)
    parser.add_argument("--timeout", type=int, help="Request timeout in seconds")
    args = parser.parse_args(argv)
    key = ""
    subtitle_url = ""
    request_id = None
    try:
        if args.list_voices is not None:
            print(json.dumps({"voices": list_voices(args.list_voices)}, ensure_ascii=False))
            return 0
        if args.request_file:
            if args.voice:
                raise ValueError("use content[].audio_url for voices in --request-file")
            payload = json.loads(args.request_file.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("request JSON must be an object")
        else:
            prompt = args.prompt_file.read_text(encoding="utf-8") if args.prompt_file else args.prompt
            payload = build_payload(prompt, args.voice)
        dubbing = payload.get("dubbing_config")
        if args.subtitle_url_file is not None:
            if not isinstance(dubbing, dict) or "custom_subtitle" in dubbing:
                raise ValueError("--subtitle-url-file requires dubbing_config without a custom_subtitle")
            subtitle_url = read_subtitle_url(args.subtitle_url_file)
            dubbing["custom_subtitle"] = {"format": "srt", "url": subtitle_url}
        elif isinstance(dubbing, dict) and isinstance(dubbing.get("custom_subtitle"), dict):
            url = dubbing["custom_subtitle"].get("url")
            if isinstance(url, str):
                subtitle_url = url
        if args.include is not None:
            payload["include"] = args.include
        output = args.output.expanduser().absolute() if args.output else None
        default_dir = Path.home() / "Documents/agent-workspace/ark-seed-audio"
        output_dir = (args.output_dir or default_dir).expanduser().absolute()
        if output and output.is_dir():
            raise ValueError("--output must be an audio file path")
        format_from_suffix = next(
            (fmt for fmt in FORMATS if output and output.suffix.lower() == SUFFIXES.get(fmt, f".{fmt}")),
            None,
        )
        audio_format = args.format
        if audio_format is None and "output_format" not in payload:
            audio_format = format_from_suffix
        task = prepare_payload(payload, audio_format, args.sample_rate)
        if output and task == "audio_separation":
            raise ValueError("audio separation requires --output-dir or the default artifact directory")
        if format_from_suffix is not None and format_from_suffix != payload["output_format"]:
            raise ValueError("--output file extension must match the audio format")
        default_timeout = 900 if task == "video_dubbing" else 300
        timeout = args.timeout if args.timeout is not None else default_timeout
        if timeout <= 0:
            raise ValueError("--timeout must be positive")

        subtitle_timing = None
        if args.mute_outside_srt is not None:
            if task != "video_dubbing" or not subtitle_url:
                raise ValueError("--mute-outside-srt requires video dubbing with external SRT subtitles")
            if payload["output_format"] == "pcm":
                raise ValueError("--mute-outside-srt requires wav, mp3, or ogg_opus to identify the audio channels")
            if not shutil.which("ffmpeg"):
                raise ValueError("--mute-outside-srt requires ffmpeg")
            local_copy = args.mute_outside_srt if isinstance(args.mute_outside_srt, Path) else None
            subtitle_timing = read_srt_windows(subtitle_url, local_copy, timeout)

        key = get_api_key()
        data = generate(payload, key, timeout)
        request_id = data.get("id")
        audio_format = data.get("output_format", payload["output_format"])
        if audio_format not in FORMATS or (format_from_suffix is not None and audio_format != format_from_suffix):
            raise RuntimeError(f"unexpected Ark output format: {audio_format!r}")
        if subtitle_timing is not None and audio_format == "pcm":
            raise RuntimeError("Ark returned raw PCM for SRT masking, which requires an audio container")
        audio_config = data.get("audio_config")
        if audio_config is not None and not isinstance(audio_config, dict):
            raise RuntimeError("Ark returned invalid audio_config")
        sample_rate = (audio_config or {}).get("sample_rate", payload["audio_config"]["sample_rate"])
        if type(sample_rate) is not int or sample_rate <= 0:
            raise RuntimeError(f"unexpected Ark sample rate: {sample_rate!r}")
        video_url = next((item["video_url"]["url"] for item in payload["content"] if item["type"] == "video_url"), "")
        video_suffix = ".mov" if urllib.parse.urlsplit(video_url).path.lower().endswith(".mov") else ".mp4"
        artifacts = save_artifacts(
            collect_artifacts(data, audio_format, video_suffix), output, output_dir, timeout,
            subtitle_timing=subtitle_timing,
        )
        audio_paths = [item["local_path"] for item in artifacts if item["kind"] == "audio"]
        result = {
            "success": True,
            "model": data.get("model", payload["model"]),
            "task": task,
            "request_id": request_id,
            "format": audio_format,
            "sample_rate": sample_rate,
            "local_path": audio_paths[0] if len(audio_paths) == 1 else None,
            "artifacts": artifacts,
            "usage": data.get("usage"),
        }
        if task == "video_dubbing":
            result["target_language"] = dubbing["target_language"]
        if subtitle_timing is not None:
            result["subtitle_audio"] = {"mode": "mute_outside_srt", "cues": len(subtitle_timing.windows)}
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        message = str(exc)
        for secret in (subtitle_url, key):
            if secret:
                message = message.replace(secret, "[REDACTED]")
        print(json.dumps({"success": False, "request_id": request_id, "error": message}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
