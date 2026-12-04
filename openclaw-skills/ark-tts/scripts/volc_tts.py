#!/usr/bin/env python3
from __future__ import annotations

import argparse
import base64
import binascii
import datetime as dt
import json
import os
import sys
import tempfile
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote

FINISH_CODE = 20_000_000
# Official V3 HTTP chunked protocol and payload fields:
# https://www.volcengine.com/docs/6561/1598757?lang=zh
# Agent Plan exposes the same protocol through the fixed /api/v3/plan route.
DEFAULT_BACKEND = "ark-agent-plan"
BACKENDS = {
    "ark-agent-plan": {
        "endpoint": "https://openspeech.bytedance.com/api/v3/plan/tts/unidirectional",
        "api_key_env": "ARK_AGENT_PLAN_API_KEY",
    },
    "ark-api": {
        "endpoint": "https://openspeech.bytedance.com/api/v3/tts/unidirectional",
        "api_key_env": "ARK_TTS_X_API_KEY",
    },
}
RESOURCE_ID = "seed-tts-2.0"
DEFAULT_VOICE = "zh_female_vv_uranus_bigtts"
TTS_3_MODEL = "doubao-seed-tts-3.0"
TTS_3_ENDPOINT = "https://voice.cn-beijing.volces.com/api/v3/text-to-speech/{voice}/streaming"
TTS_3_DEFAULT_VOICE = "multi_female_tuanzi_v3_uranus_bigtts"
TTS_3_CLOSED = "TTS_STREAM_FINAL_REASON_CLOSED"
TTS_3_OPTIONS = {
    "language_code", "output_format", "voice_settings", "enable_subtitle", "pronunciation_dictionary",
    "session_id", "watermark", "text_normalization", "enable_markdown_filter", "silence_duration",
}
FORMATS = ("mp3", "ogg_opus", "pcm")
SAMPLE_RATES = (8000, 16000, 22050, 24000, 32000, 44100, 48000)
REQUEST_TIMEOUT_SECONDS = 120
LANGUAGE_ALIASES = {"zh": "zh", "zh-cn": "zh", "en": "en", "en-us": "en"}


def resolve_backend(name: str) -> tuple[dict[str, str], str]:
    profile = BACKENDS.get(name)
    if profile is None:
        raise ValueError(f"Unsupported backend: {name}")
    api_key_env = profile["api_key_env"]
    api_key = os.getenv(api_key_env, "").strip()
    if not api_key:
        raise ValueError(f"Missing {api_key_env} for backend {name}")
    return profile, api_key


def default_output(fmt: str, *, unique: bool = False) -> Path:
    out_dir = Path("outputs") / "tts"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    if unique:
        stamp += f"_{uuid.uuid4().hex[:8]}"
    return out_dir / f"tts_{stamp}.{fmt}"


def normalize_language(value: object) -> str:
    code = value.strip().lower() if isinstance(value, str) else ""
    if code not in LANGUAGE_ALIASES:
        raise ValueError("language must be zh (Mandarin Chinese) or en (English)")
    return LANGUAGE_ALIASES[code]


def build_payload(
    text: str,
    voice: str,
    fmt: str,
    sample_rate: int,
    speed: float = 1.0,
    language: str | None = None,
    emotion: str | None = None,
) -> dict[str, Any]:
    language_code = normalize_language(language if language is not None else "zh")
    additions: dict[str, Any] = {
        "disable_markdown_filter": True,
        "enable_subtitle": True,
        "explicit_language": "zh-cn" if language_code == "zh" else "en",
    }
    if emotion:
        additions["emotion"] = emotion
    return {
        "user": {"uid": "ark-tts"},
        "req_params": {
            "text": text,
            "speaker": voice,
            "audio_params": {
                "format": fmt,
                "sample_rate": sample_rate,
                "speed_ratio": speed,
                "enable_subtitle": True,
            },
            "additions": json.dumps(additions, ensure_ascii=False),
        },
    }


def iter_tts_items(response: Any):
    decoder = json.JSONDecoder()
    buffer = ""
    for chunk in response.iter_content(chunk_size=4096, decode_unicode=True):
        if not chunk:
            continue
        buffer += chunk
        while True:
            buffer = buffer.lstrip()
            if not buffer:
                break
            try:
                item, offset = decoder.raw_decode(buffer)
            except json.JSONDecodeError:
                break
            yield item
            buffer = buffer[offset:]


def words_to_segment(sentence: dict[str, Any], segment_id: int) -> dict[str, Any] | None:
    words = sentence.get("words")
    if not isinstance(words, list):
        return None
    timed_words = [
        word for word in words
        if isinstance(word, dict)
        and isinstance(word.get("startTime"), (int, float))
        and isinstance(word.get("endTime"), (int, float))
        and word.get("startTime") >= 0
        and word.get("endTime") >= 0
    ]
    if not timed_words:
        return None
    text = str(sentence.get("text") or "").strip()
    if not text:
        text = "".join(str(word.get("word") or "") for word in timed_words).strip()
    if not text:
        return None
    projected_words = [
        {
            "text": str(word.get("word") or ""),
            "start_time_ms": round(float(word["startTime"]) * 1000),
            "end_time_ms": round(float(word["endTime"]) * 1000),
            **({"confidence": word["confidence"]} if isinstance(word.get("confidence"), (int, float)) else {}),
        }
        for word in timed_words
        if str(word.get("word") or "")
    ]
    if not projected_words:
        return None
    return {
        "id": segment_id,
        "text": text,
        "start_time_ms": min(word["start_time_ms"] for word in projected_words),
        "end_time_ms": max(word["end_time_ms"] for word in projected_words),
        "words": projected_words,
    }


def parse_stream(response: Any) -> tuple[bytes, list[dict[str, Any]]]:
    chunks: list[bytes] = []
    transcript: list[dict[str, Any]] = []
    for item in iter_tts_items(response):
        code = int(item.get("code", 0))
        if code == 0 and item.get("data"):
            chunks.append(base64.b64decode(item["data"]))
        elif code == 0 and isinstance(item.get("sentence"), dict):
            segment = words_to_segment(item["sentence"], len(transcript))
            if segment is not None:
                transcript.append(segment)
        elif code == FINISH_CODE:
            break
        elif code > 0:
            raise RuntimeError(f"TTS error chunk: {item}")
    if not chunks:
        raise RuntimeError("TTS finished without audio")
    return b"".join(chunks), transcript


def synthesize(
    *,
    requests: Any,
    endpoint: str,
    api_key: str,
    text: str,
    voice: str,
    fmt: str,
    sample_rate: int,
    speed: float,
    language: str | None,
    emotion: str | None,
) -> tuple[bytes, list[dict[str, Any]]]:
    request_id = str(uuid.uuid4())
    response = requests.post(
        endpoint,
        headers={
            "X-Api-Key": api_key,
            "X-Api-Resource-Id": RESOURCE_ID,
            "Content-Type": "application/json",
            "Connection": "keep-alive",
            "X-Control-Require-Usage-Tokens-Return": "*",
            "X-Api-Request-Id": request_id,
        },
        json=build_payload(text, voice, fmt, sample_rate, speed, language, emotion),
        stream=True,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    try:
        if response.status_code >= 400:
            log_id = response.headers.get("x-tt-logid") or response.headers.get("X-Tt-Logid")
            raise RuntimeError(f"HTTP {response.status_code}: {response.text[:500]}; request_id={log_id or request_id}")
        audio, transcript = parse_stream(response)
        return audio, transcript
    finally:
        response.close()


def build_tts_3_payload(args: argparse.Namespace) -> dict[str, Any]:
    payload = json.loads(args.options_file.read_text(encoding="utf-8")) if args.options_file else {}
    if not isinstance(payload, dict):
        raise ValueError("--options-file must contain a JSON object")
    unknown = payload.keys() - TTS_3_OPTIONS
    if unknown:
        raise ValueError(f"unknown TTS 3.0 options: {', '.join(sorted(unknown))}")
    if args.ssml_file:
        ssml = args.ssml_file.read_text(encoding="utf-8")
        if not ssml.strip():
            raise ValueError("SSML input is empty")
        payload["ssml"] = ssml
    else:
        if not args.text or not args.text.strip() or len(args.text) > 10000:
            raise ValueError("TTS 3.0 text must contain 1–10000 characters")
        payload["text"] = args.text
    payload["model_id"] = TTS_3_MODEL

    language = args.language if args.language is not None else payload.get("language_code", "zh")
    payload["language_code"] = normalize_language(language)
    subtitles = args.timestamps or payload.get("enable_subtitle", False)
    if not isinstance(subtitles, bool):
        raise ValueError("enable_subtitle must be a boolean")
    payload["enable_subtitle"] = subtitles

    output_format = payload.setdefault("output_format", {})
    if not isinstance(output_format, dict):
        raise ValueError("output_format must be an object")
    fmt = args.format or output_format.get("format", "mp3")
    if fmt not in FORMATS:
        raise ValueError(f"invalid TTS 3.0 output format: {fmt!r}")
    default_rate = 48000 if fmt == "ogg_opus" else 24000
    rate = args.sample_rate if args.sample_rate is not None else output_format.get("sample_rate", default_rate)
    if type(rate) is not int or rate not in SAMPLE_RATES or (fmt == "ogg_opus" and rate != 48000):
        raise ValueError(f"invalid sample rate {rate!r} for {fmt}; ogg_opus uses 48000 Hz")
    if "bit_rate" in output_format:
        bit_rate = output_format["bit_rate"]
        if type(bit_rate) is not int or bit_rate not in (64000, 160000) or fmt == "pcm":
            raise ValueError("bit_rate must be 64000 or 160000 for mp3 or ogg_opus")
        if fmt == "mp3" and rate == 8000 and bit_rate != 64000:
            raise ValueError("8000 Hz mp3 requires bit_rate 64000")
    output_format.update(format=fmt, sample_rate=rate)

    settings = payload.get("voice_settings")
    if settings is None:
        settings = {}
    if not isinstance(settings, dict):
        raise ValueError("voice_settings must be an object")
    if args.speed is not None:
        settings["speed"] = args.speed
    if args.instruction:
        settings["instructions"] = args.instruction
    for field in ("speed", "volume"):
        value = settings.get(field, 1.0)
        if type(value) not in (int, float) or not 0.5 <= value <= 2.0:
            raise ValueError(f"voice_settings.{field} must be between 0.5 and 2.0")
    pitch = settings.get("pitch", 0)
    if type(pitch) is not int or not -12 <= pitch <= 12:
        raise ValueError("voice_settings.pitch must be an integer between -12 and 12")
    instructions = settings.get("instructions", [])
    if not isinstance(instructions, list) or any(
        not isinstance(item, str) or not item.strip() for item in instructions
    ):
        raise ValueError("voice_settings.instructions must contain nonempty strings")
    if settings:
        payload["voice_settings"] = settings
    return payload


def tts_3_error(item: dict[str, Any]) -> str:
    details = item.get("error")
    if not isinstance(details, dict):
        return str(details or item)
    code = details.get("code") or details.get("type") or "error"
    message = details.get("message") or str(details)
    request_id = details.get("request_id") or item.get("request_id")
    suffix = f" (request_id={request_id})" if request_id else ""
    return f"{code}: {message}{suffix}"


def parse_tts_3_stream(response: Any) -> tuple[bytes, list[dict[str, Any]]]:
    audio = bytearray()
    transcript = []
    for line in response.iter_lines(chunk_size=4096):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except ValueError as exc:
            raise RuntimeError("invalid JSONL event in TTS 3.0 response") from exc
        if not isinstance(item, dict) or not isinstance(item.get("event"), str):
            raise RuntimeError("TTS 3.0 response item is missing an event")
        event = item["event"]
        if event == "error":
            raise RuntimeError(tts_3_error(item))
        if event == "audio":
            data = item.get("audio")
            if not isinstance(data, str) or not data:
                raise RuntimeError("TTS 3.0 audio event is empty")
            try:
                audio.extend(base64.b64decode(data, validate=True))
            except (ValueError, binascii.Error) as exc:
                raise RuntimeError("TTS 3.0 audio event contains invalid Base64") from exc
        elif event == "alignment":
            segment = words_to_segment(item, len(transcript))
            if segment is not None:
                transcript.append(segment)
        elif event == "final":
            if item.get("is_final") is not True or item.get("reason") != TTS_3_CLOSED:
                raise RuntimeError(f"unexpected TTS 3.0 final event: {item.get('reason')!r}")
            if not audio:
                raise RuntimeError("TTS 3.0 finished without audio")
            return bytes(audio), transcript
    raise RuntimeError("TTS 3.0 stream closed without a successful final event")


def synthesize_tts_3(
    *, requests: Any, api_key: str, voice: str, payload: dict[str, Any]
) -> tuple[bytes, list[dict[str, Any]]]:
    request_id = str(uuid.uuid4())
    response = requests.post(
        TTS_3_ENDPOINT.format(voice=quote(voice, safe="")),
        headers={"Content-Type": "application/json", "X-Api-Key": api_key, "X-Request-Id": request_id},
        json=payload,
        stream=True,
        timeout=REQUEST_TIMEOUT_SECONDS,
        allow_redirects=False,
    )
    log_id = response.headers.get("X-Tt-Logid") or response.headers.get("x-tt-logid")
    trace = f"request_id={request_id}" + (f", log_id={log_id}" if log_id else "")
    try:
        if response.status_code != 200:
            detail = response.text[:600]
            try:
                item = response.json()
            except ValueError:
                item = None
            if isinstance(item, dict) and item.get("error"):
                detail = tts_3_error(item)
            raise RuntimeError(f"HTTP {response.status_code}: {detail}")
        return parse_tts_3_stream(response)
    except RuntimeError as exc:
        raise RuntimeError(f"TTS 3.0 {exc} ({trace})") from exc
    finally:
        response.close()


def save_result(output_path: Path, audio: bytes, transcript: list[dict[str, Any]]) -> Path | None:
    transcript_path = output_path.with_suffix(".transcript.json")
    if output_path.is_dir() or transcript_path.is_dir():
        raise ValueError("audio and transcript output paths must be files")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".ark-tts-", dir=output_path.parent) as staging:
        staged_audio = Path(staging) / "audio"
        staged_audio.write_bytes(audio)
        if transcript:
            staged_transcript = Path(staging) / "transcript"
            staged_transcript.write_text(json.dumps(transcript, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            staged_transcript.replace(transcript_path)
        staged_audio.replace(output_path)
        if not transcript:
            transcript_path.unlink(missing_ok=True)
    return transcript_path if transcript else None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate speech with Ark TTS")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("text", nargs="?", help="Text to synthesize")
    source.add_argument("--ssml-file", type=Path, help="UTF-8 SSML input for Seed TTS 3.0")
    parser.add_argument("--output", help="Output audio path")
    parser.add_argument("--voice", help="Voice ID for the selected model")
    parser.add_argument("--format", choices=FORMATS)
    parser.add_argument("--model", choices=(RESOURCE_ID, TTS_3_MODEL), default=RESOURCE_ID)
    parser.add_argument("--backend", choices=BACKENDS)
    parser.add_argument("--speed", type=float, help="Speech speed ratio between 0.5 and 2.0")
    parser.add_argument("--language", help="zh for Mandarin Chinese (default) or en for English")
    parser.add_argument("--emotion", help="Optional Seed TTS 2.0 emotion name")
    parser.add_argument("--sample-rate", type=int, choices=SAMPLE_RATES)
    parser.add_argument("--instruction", action="append", help="Seed TTS 3.0 reading instruction; repeat to add more")
    parser.add_argument("--timestamps", action="store_true", help="Request word timestamps with Seed TTS 3.0")
    parser.add_argument("--options-file", type=Path, help="JSON object of additional Seed TTS 3.0 request options")
    args = parser.parse_args(argv)
    is_tts_3 = args.model == TTS_3_MODEL
    backend = args.backend or ("ark-api" if is_tts_3 else DEFAULT_BACKEND)
    voice = args.voice if args.voice is not None else (TTS_3_DEFAULT_VOICE if is_tts_3 else DEFAULT_VOICE)
    if args.speed is not None and not 0.5 <= args.speed <= 2.0:
        parser.error("--speed must be between 0.5 and 2.0")
    if is_tts_3 and backend != "ark-api":
        parser.error(f"{TTS_3_MODEL} requires --backend ark-api")
    if not is_tts_3 and (args.instruction or args.timestamps or args.ssml_file or args.options_file):
        parser.error(f"--instruction, --timestamps, --ssml-file, and --options-file require --model {TTS_3_MODEL}")
    if is_tts_3 and args.emotion is not None:
        parser.error("TTS 3.0 uses --instruction or inline tags in the text for expression")
    if is_tts_3 and (not voice.strip() or voice in (".", "..")):
        parser.error("--voice must contain a voice ID")

    model_fields = {"model": TTS_3_MODEL, "resource_id": None} if is_tts_3 else {"resource_id": RESOURCE_ID}
    try:
        payload = build_tts_3_payload(args) if is_tts_3 else None
        language = (
            payload["language_code"] if payload is not None
            else normalize_language(args.language if args.language is not None else "zh")
        )
        profile, api_key = resolve_backend(backend)
    except (OSError, ValueError) as exc:
        print(
            json.dumps({"success": False, "backend": backend, "error": str(exc)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 2

    try:
        import requests
    except ImportError as exc:
        print(json.dumps({"success": False, "backend": backend, "error": f"requests is unavailable: {exc}"}, ensure_ascii=False), file=sys.stderr)
        return 2

    try:
        if payload is not None:
            fmt = payload["output_format"]["format"]
            sample_rate = payload["output_format"]["sample_rate"]
            speed = (payload.get("voice_settings") or {}).get("speed", 1.0)
            audio, transcript = synthesize_tts_3(requests=requests, api_key=api_key, voice=voice, payload=payload)
        else:
            fmt = args.format or "mp3"
            sample_rate = args.sample_rate or 24000
            speed = args.speed if args.speed is not None else 1.0
            audio, transcript = synthesize(
                requests=requests,
                endpoint=profile["endpoint"],
                api_key=api_key,
                text=args.text,
                voice=voice,
                fmt=fmt,
                sample_rate=sample_rate,
                speed=speed,
                language=language,
                emotion=args.emotion,
            )
        output_path = Path(args.output).expanduser() if args.output else default_output(fmt, unique=is_tts_3)
        transcript_path = save_result(output_path, audio, transcript)
        print(json.dumps({
            "success": True,
            "type": "audio",
            "backend": backend,
            **model_fields,
            "language": language,
            "local_path": str(output_path),
            "transcript_path": str(transcript_path) if transcript_path else None,
            "transcript_segments": len(transcript),
            "format": fmt,
            "bytes": len(audio),
            "speaker": voice,
            "sample_rate": sample_rate,
            "speed": speed,
        }, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(json.dumps({
            "success": False,
            "backend": backend,
            **model_fields,
            "error": str(exc).replace(api_key, "[REDACTED]"),
        }, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
