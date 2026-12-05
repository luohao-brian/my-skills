#!/usr/bin/env python3
from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import mimetypes
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any


# Official contract: https://www.volcengine.com/docs/82379/1541523?lang=zh
DEFAULT_BACKEND = "ark-agent-plan"
DEFAULT_RESOLUTION = "2K"
DEFAULT_OUTPUT_DIR = Path.home() / "Documents" / "hermes-workspace" / "images"
REQUEST_TIMEOUT_SECONDS = 180
PRO_MODEL = "doubao-seedream-5-0-pro-260628"
FLASH_MODEL = "doubao-seedream-5-0-flash-260915"
SEEDREAM_55_MODEL = "doubao-seedream-5-5-261028"
PLAN_PRO_MODEL = "doubao-seedream-5-0-pro"
PLAN_FLASH_MODEL = "doubao-seedream-5.0-flash"
PLAN_SEEDREAM_55_MODEL = "doubao-seedream-5.5"
SEEDREAM_55_ALIAS = "seedream-5.5"
SEEDREAM_55_MODELS = (SEEDREAM_55_MODEL, PLAN_SEEDREAM_55_MODEL)
PRO_FLASH_MODELS = (PRO_MODEL, FLASH_MODEL, PLAN_PRO_MODEL, PLAN_FLASH_MODEL)
ASPECT_RATIOS = ("1:1", "3:4", "4:3", "3:2", "2:3", "16:9", "9:16", "21:9")
SIZE_ALIASES = {value: value for value in ASPECT_RATIOS}
BACKGROUNDS = ("auto", "transparent", "opaque")
LAYER_FIELDS = ("z_index", "bounding_box", "name", "description", "text_recognition")

BACKENDS = {
    "ark-agent-plan": {
        "base_url": "https://ark.cn-beijing.volces.com/api/plan/v3",
        "api_key_env": "ARK_AGENT_PLAN_API_KEY",
        "model": PLAN_PRO_MODEL,
    },
    "ark-api": {
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "api_key_env": "ARK_API_KEY",
        "model": "doubao-seedream-5-0-260128",
    },
}
BACKEND_MODELS = {
    "ark-agent-plan": (PLAN_PRO_MODEL, PLAN_FLASH_MODEL, PLAN_SEEDREAM_55_MODEL),
    "ark-api": ("doubao-seedream-5-0-260128", PRO_MODEL, FLASH_MODEL, SEEDREAM_55_MODEL),
}
SINGLE_IMAGE_CAPABILITIES = {
    "resolutions": ("1K", "1.5K", "2K"),
    "max_references": 10,
    "max_images": 1,
    "multi_image": False,
    "web_search": False,
    "layer_decomposition": True,
}
MODEL_CAPABILITIES = {
    "doubao-seedream-5-0-260128": {
        "resolutions": ("2K", "3K", "4K"),
        "max_references": 14,
        "max_images": 15,
        "multi_image": True,
        "web_search": True,
        "layer_decomposition": False,
    },
    **dict.fromkeys((*PRO_FLASH_MODELS, *SEEDREAM_55_MODELS), SINGLE_IMAGE_CAPABILITIES),
}


def resolve_backend(name: str) -> tuple[dict[str, str], str]:
    profile = BACKENDS.get(name)
    if profile is None:
        raise ValueError(f"Unsupported backend: {name}")
    api_key_env = profile["api_key_env"]
    api_key = os.getenv(api_key_env, "").strip()
    if not api_key:
        raise ValueError(f"Missing {api_key_env} for backend {name}")
    return profile, api_key


def require_requests():
    try:
        import requests
    except ImportError:
        print("Error: requests is unavailable in the caller-selected Python environment", file=sys.stderr)
        sys.exit(1)
    return requests


def normalize_resolution(value: str, *, allow_auto: bool = False) -> str:
    normalized = value.strip().upper()
    allowed = {"1K", "1.5K", "2K", "3K", "4K"}
    if allow_auto:
        allowed.add("AUTO")
    if normalized not in allowed:
        raise ValueError(f"Unsupported resolution: {value}")
    return "auto" if normalized == "AUTO" else normalized


def normalize_size(value: str) -> str:
    """Normalize the deprecated --size compatibility input."""
    size = value.strip()
    if size in ASPECT_RATIOS:
        return size
    if size.lower() in {"1k", "1.5k", "2k", "3k", "4k", "auto"}:
        return normalize_resolution(size, allow_auto=True)
    if re.fullmatch(r"\d+[xX]\d+", size):
        return size.lower()
    return size


def resolve_size(aspect_ratio: str, resolution: str) -> str:
    """Return a provider-native tier; aspect ratio is expressed in the prompt."""
    if aspect_ratio not in ASPECT_RATIOS:
        raise ValueError(f"Unsupported aspect ratio: {aspect_ratio}")
    return normalize_resolution(resolution)


def prompt_with_aspect_ratio(prompt: str, aspect_ratio: str) -> str:
    text = prompt.strip()
    if not text:
        return text
    if aspect_ratio.replace(" ", "") in text.replace(" ", ""):
        return text
    return f"{text.rstrip('。.!！')}，画面宽高比为 {aspect_ratio}。"


def infer_backend(model: str) -> str:
    return "ark-agent-plan" if model in (*BACKEND_MODELS["ark-agent-plan"], SEEDREAM_55_ALIAS) else "ark-api"


def resolve_model(backend: str, model: str) -> str:
    if model == SEEDREAM_55_ALIAS:
        return PLAN_SEEDREAM_55_MODEL if backend == "ark-agent-plan" else SEEDREAM_55_MODEL
    return model


def validate_pixel_size(model: str, value: str) -> None:
    match = re.fullmatch(r"(\d+)x(\d+)", value)
    if not match:
        raise ValueError(f"Invalid pixel size: {value}; expected WIDTHxHEIGHT")
    width, height = (int(part) for part in match.groups())
    if width < 1 or height < 1 or width > 16 * height or height > 16 * width:
        raise ValueError("Pixel size aspect ratio must be between 1:16 and 16:1")
    if model in (*SEEDREAM_55_MODELS, *PRO_FLASH_MODELS):
        limit = 8_294_400 if model == SEEDREAM_55_MODEL else 4_624_220
        if not 921_600 <= width * height <= limit:
            raise ValueError(f"Model {model} pixel size must contain 921600 to {limit} pixels")


def validate_request(
    backend: str,
    model: str,
    resolution: str,
    count: int | None,
    *,
    image_count: int = 0,
    layer_decomposition: bool = False,
    web_search: bool = False,
    provider_size: str | None = None,
    prompt: str = "prompt",
    output_format: str = "png",
    background: str | None = None,
    text_recognition: bool = False,
) -> None:
    model = resolve_model(backend, model)
    if model not in BACKEND_MODELS[backend]:
        raise ValueError(f"Model {model} is not supported by backend {backend}")
    capabilities = MODEL_CAPABILITIES[model]
    is_55 = model in SEEDREAM_55_MODELS
    if background is not None:
        if not is_55 or layer_decomposition:
            raise ValueError("Background selection requires Seedream 5.5 image generation")
        if background not in BACKGROUNDS:
            raise ValueError("Background must be auto, transparent, or opaque")
        if background == "transparent" and output_format != "png":
            raise ValueError("Transparent background requires PNG output")
    if text_recognition and not (is_55 and layer_decomposition):
        raise ValueError("Text recognition requires Seedream 5.5 layer decomposition")

    if layer_decomposition:
        if not capabilities["layer_decomposition"]:
            raise ValueError("Layer decomposition requires Seedream 5.5 or Seedream 5.0 Pro/Flash")
        if image_count != 1:
            raise ValueError("Layer decomposition requires exactly one input image")
        if is_55 and count is not None and not 2 <= count <= 100:
            raise ValueError("Seedream 5.5 layer decomposition accepts 2 to 100 output images including the base")
        if not is_55 and count not in (None, 1):
            raise ValueError("Layer decomposition does not accept multiple output requests")
        if provider_size is not None:
            raise ValueError("Layer decomposition accepts only 1K, 1.5K, 2K, or auto")
        normalized = normalize_resolution(resolution, allow_auto=True)
        if normalized not in {"1K", "1.5K", "2K", "auto"}:
            raise ValueError("Layer decomposition accepts only 1K, 1.5K, 2K, or auto")
    else:
        if not prompt.strip():
            raise ValueError("Prompt is required for image generation")
        normalized = normalize_resolution(resolution)
        if provider_size is None and normalized not in capabilities["resolutions"]:
            values = ", ".join(capabilities["resolutions"])
            raise ValueError(f"Model {model} supports {values}")
        if provider_size is not None:
            validate_pixel_size(model, provider_size)
        count = 1 if count is None else count
        if not 1 <= count <= capabilities["max_images"]:
            raise ValueError(f"Model {model} accepts 1 to {capabilities['max_images']} output images")
        if capabilities["multi_image"] and image_count + count > 15:
            raise ValueError("Reference image count plus maximum output images must not exceed 15")

    if web_search and not capabilities["web_search"]:
        raise ValueError(f"Model {model} does not support web search")
    if image_count > capabilities["max_references"]:
        raise ValueError(f"Model {model} accepts at most {capabilities['max_references']} reference images")


def build_payload(
    *,
    model: str,
    prompt: str,
    images: list[str],
    aspect_ratio: str,
    resolution: str,
    count: int | None,
    backend: str | None = None,
    provider_size: str | None = None,
    output_format: str = "png",
    response_format: str = "url",
    web_search: bool = False,
    layer_decomposition: bool = False,
    background: str | None = None,
    text_recognition: bool = False,
) -> dict[str, Any]:
    selected_backend = backend or infer_backend(model)
    model = resolve_model(selected_backend, model)
    validate_request(
        selected_backend,
        model,
        resolution,
        count,
        image_count=len(images),
        layer_decomposition=layer_decomposition,
        web_search=web_search,
        provider_size=provider_size,
        prompt=prompt,
        output_format=output_format,
        background=background,
        text_recognition=text_recognition,
    )
    effective_prompt = prompt.strip()
    if not layer_decomposition and provider_size is None:
        effective_prompt = prompt_with_aspect_ratio(effective_prompt, aspect_ratio)

    payload: dict[str, Any] = {
        "model": model,
        "size": provider_size or normalize_resolution(resolution, allow_auto=layer_decomposition),
        "output_format": output_format,
        "response_format": response_format,
        "watermark": False,
    }
    if effective_prompt:
        payload["prompt"] = effective_prompt
    if images:
        payload["image"] = images[0] if len(images) == 1 else images
    if layer_decomposition:
        payload["layer_decomposition"] = True
        if model in SEEDREAM_55_MODELS:
            options = {}
            if count is not None:
                options["max_images"] = count
            if text_recognition:
                options["text_recognition"] = True
            if options:
                payload["layer_decomposition_options"] = options
    elif MODEL_CAPABILITIES[model]["multi_image"]:
        payload["sequential_image_generation"] = "auto" if count is not None and count > 1 else "disabled"
        if count is not None and count > 1:
            payload["sequential_image_generation_options"] = {"max_images": count}
    if background is not None:
        payload["background"] = background
    if web_search:
        payload["tools"] = [{"type": "web_search"}]
    return payload


def file_to_data_url(path: str) -> str:
    source = Path(path).expanduser()
    if not source.is_file():
        raise ValueError(f"Reference image does not exist: {path}")
    mime = mimetypes.guess_type(source.name)[0] or "application/octet-stream"
    payload = base64.b64encode(source.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{payload}"


def normalize_image_input(value: str) -> str:
    source = value.strip()
    if source.startswith("file-"):
        raise ValueError(
            "Ark image generation does not accept Files API file_id references; "
            "use an HTTP(S) image URL or a local image/data URL"
        )
    if source.startswith(("https://", "http://", "data:")):
        return source
    return file_to_data_url(source)


def image_ext(raw: bytes, fallback: str = "png") -> str:
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        return "webp"
    return fallback


def output_path(output: str | None, ext: str, index: int = 0) -> Path:
    if output:
        path = Path(output).expanduser()
        suffix_ext = "jpg" if path.suffix.lower() in {".jpg", ".jpeg"} else path.suffix.lower().lstrip(".")
        if suffix_ext != ext:
            path = path.with_suffix(f".{ext}")
        path.parent.mkdir(parents=True, exist_ok=True)
        if index:
            path = path.with_name(f"{path.stem}_{index + 1}{path.suffix}")
        return path
    DEFAULT_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    suffix = f"_{index + 1}" if index else ""
    return DEFAULT_OUTPUT_DIR / f"ark_image_{stamp}{suffix}.{ext}"


def save_b64(value: str, output: str | None, index: int = 0) -> Path:
    payload = value.split(",", 1)[1] if value.startswith("data:") and "," in value else value
    raw = base64.b64decode(payload)
    path = output_path(output, image_ext(raw), index)
    path.write_bytes(raw)
    return path


def save_url(url: str, output: str | None, index: int = 0) -> Path:
    requests = require_requests()
    response = requests.get(url, timeout=REQUEST_TIMEOUT_SECONDS)
    response.raise_for_status()
    content_type = response.headers.get("content-type", "")
    fallback = "jpg" if "jpeg" in content_type else "webp" if "webp" in content_type else "png"
    path = output_path(output, image_ext(response.content, fallback), index)
    path.write_bytes(response.content)
    return path


def save_image(item: dict[str, Any], output: str | None, index: int) -> dict[str, Any] | None:
    if item.get("error"):
        return None
    remote_url = item.get("url")
    if item.get("b64_json"):
        path = save_b64(item["b64_json"], output, index)
    elif remote_url:
        path = save_url(remote_url, output, index)
    else:
        return None
    return {
        "local_path": str(path.resolve()),
        "remote_url": remote_url,
        "size": item.get("size"),
        "output_format": item.get("output_format"),
        **{field: item[field] for field in (*LAYER_FIELDS, "background") if field in item},
    }


def save_seedream_55_layers(items: list[Any], output: str | None, limit: int) -> list[dict[str, Any]]:
    if not 2 <= len(items) <= limit:
        raise RuntimeError(f"Expected a base image and layers within the {limit}-image limit")
    for item in items:
        if not isinstance(item, dict) or item.get("error") or not (item.get("b64_json") or item.get("url")):
            raise RuntimeError("Seedream 5.5 returned an incomplete layer set")
        if type(item.get("z_index")) is not int:
            raise RuntimeError("Seedream 5.5 returned a layer without its stacking index")
    ordered = sorted(items, key=lambda item: item["z_index"])
    if [item["z_index"] for item in ordered] != list(range(len(items))):
        raise RuntimeError("Seedream 5.5 returned missing or repeated layer indices")

    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    destination = Path(output).expanduser() if output else DEFAULT_OUTPUT_DIR / f"ark_image_{stamp}.png"
    destination.parent.mkdir(parents=True, exist_ok=True)
    outputs = []
    with tempfile.TemporaryDirectory(prefix=".seedream-layers-", dir=destination.parent) as directory:
        staging = Path(directory)
        moves = []
        for index, item in enumerate(ordered):
            image = save_image(item, str(staging / "image.png"), index)
            if image is None:
                raise RuntimeError("Seedream 5.5 returned an incomplete layer set")
            source = Path(image["local_path"])
            with source.open("rb") as file:
                ext = image_ext(file.read(12), fallback="")
            if ext not in ("png", "jpg") or (index and ext != "png"):
                raise RuntimeError("Seedream 5.5 must return a PNG or JPEG base and PNG layers")
            target = output_path(str(destination), ext, index)
            if target.is_dir():
                raise ValueError(f"Layer output must be a file: {target}")
            image.update(
                local_path=str(target.parent.resolve() / target.name),
                output_format="jpeg" if ext == "jpg" else ext,
            )
            outputs.append(image)
            moves.append((source, target))

        published = []
        try:
            for index, (source, target) in enumerate(moves):
                backup = None
                if target.exists() or target.is_symlink():
                    backup = staging / f"previous-{index}"
                    target.replace(backup)
                published.append((target, backup))
                source.replace(target)
        except OSError:
            for target, backup in reversed(published):
                if backup is not None:
                    backup.replace(target)
                else:
                    target.unlink(missing_ok=True)
            raise
    return outputs


def save_layer_metadata(images: list[dict[str, Any]]) -> Path:
    path = Path(images[0]["local_path"]).with_suffix(".layers.json")
    layers = [
        {
            "path": Path(image["local_path"]).name,
            **{field: image[field] for field in LAYER_FIELDS if field in image},
        }
        for image in images
    ]
    with tempfile.TemporaryDirectory(prefix=".seedream-metadata-", dir=path.parent) as directory:
        staged = Path(directory) / "layers.json"
        staged.write_text(json.dumps({"layers": layers}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        staged.replace(path)
    return path


def public_payload(payload: dict[str, Any]) -> dict[str, Any]:
    result = dict(payload)
    image = result.get("image")
    if isinstance(image, str) and image.startswith("data:"):
        result["image"] = "<local-image-data>"
    elif isinstance(image, list):
        result["image"] = ["<local-image-data>" if value.startswith("data:") else value for value in image]
    return result


def request_id_from(response: Any, body: dict[str, Any]) -> str | None:
    return body.get("request_id") or response.headers.get("x-request-id") or response.headers.get("x-tt-logid")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate or decompose images with Ark Seedream")
    parser.add_argument("prompt", nargs="?", default="")
    parser.add_argument("--image", action="append", default=[], help="Reference image path, URL, or data URL; repeat in prompt order")
    parser.add_argument("--aspect-ratio", default="1:1", choices=ASPECT_RATIOS)
    parser.add_argument("--resolution", help="Resolution tier; defaults to 2K, or auto for layers")
    parser.add_argument("--size", help="Exact WIDTHxHEIGHT, or a compatibility alias for aspect ratio or resolution")
    parser.add_argument("--max-images", type=int, help="Maximum Lite group count or Seedream 5.5 layer count including the base")
    parser.add_argument("--count", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--model", help="Backend-compatible model ID or seedream-5.5")
    parser.add_argument("--output", help="Output image path")
    parser.add_argument("--output-format", choices=("png", "jpeg"), default="png")
    parser.add_argument("--response-format", choices=("url", "b64_json"), default="url")
    parser.add_argument("--web-search", action="store_true", help="Enable Lite web search")
    parser.add_argument("--background", choices=BACKGROUNDS, help="Background mode for Seedream 5.5 generation")
    parser.add_argument("--layer-decomposition", action="store_true", help="Split one input into a base image and layers")
    parser.add_argument("--text-recognition", action="store_true", help="Request rich-text OCR with Seedream 5.5 layer decomposition")
    parser.add_argument("--dry-run", action="store_true", help="Validate and print the request without calling Ark")
    parser.add_argument("--backend", choices=BACKENDS, default=DEFAULT_BACKEND)
    args = parser.parse_args(argv)

    if args.max_images is not None and args.count is not None:
        parser.error("use --max-images or the deprecated --count alias, not both")
    max_images = args.max_images if args.max_images is not None else args.count
    model = resolve_model(args.backend, args.model or BACKENDS[args.backend]["model"])
    aspect_ratio = args.aspect_ratio
    resolution = args.resolution or ("auto" if args.layer_decomposition else DEFAULT_RESOLUTION)
    provider_size: str | None = None

    try:
        if args.size:
            normalized = normalize_size(args.size)
            if normalized in ASPECT_RATIOS:
                aspect_ratio = normalized
            elif normalized in {"1K", "1.5K", "2K", "3K", "4K", "auto"}:
                resolution = normalized
            elif re.fullmatch(r"\d+x\d+", normalized):
                provider_size = normalized
            else:
                raise ValueError(f"Unsupported --size value: {args.size}")
        images = [normalize_image_input(value) for value in args.image]
        payload = build_payload(
            backend=args.backend,
            model=model,
            prompt=args.prompt,
            images=images,
            aspect_ratio=aspect_ratio,
            resolution=resolution,
            count=max_images,
            provider_size=provider_size,
            output_format=args.output_format,
            response_format=args.response_format,
            web_search=args.web_search,
            layer_decomposition=args.layer_decomposition,
            background=args.background,
            text_recognition=args.text_recognition,
        )
    except Exception as exc:
        print(json.dumps({"success": False, "backend": args.backend, "model": model, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2

    if args.dry_run:
        print(json.dumps({"success": True, "dry_run": True, "backend": args.backend, "request": public_payload(payload)}, ensure_ascii=False, indent=2))
        return 0

    api_key = ""
    request_id = None
    try:
        profile, api_key = resolve_backend(args.backend)
        requests = require_requests()
        response = requests.post(
            f"{profile['base_url']}/images/generations",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json=payload,
            timeout=REQUEST_TIMEOUT_SECONDS,
        )
        request_id = request_id_from(response, {})
        if response.status_code >= 400:
            raise RuntimeError(f"HTTP {response.status_code}: {response.text[:500]}")
        body = response.json()
        if not isinstance(body, dict):
            raise RuntimeError("Ark returned a non-object image response")
        request_id = request_id_from(response, body)
        if body.get("error"):
            raise RuntimeError(f"Ark image error: {body['error']}")
        items = body.get("data") or []
        if not isinstance(items, list) or not items:
            raise RuntimeError("No image in response")
        layer_fields: dict[str, Any] = {}
        if args.layer_decomposition and model in SEEDREAM_55_MODELS:
            outputs = save_seedream_55_layers(items, args.output, 30 if max_images is None else max_images)
            try:
                layer_fields["layers_path"] = str(save_layer_metadata(outputs))
            except OSError as exc:
                layer_fields.update(layers_path=None, warnings=[f"Could not save layer metadata: {exc}"])
        else:
            outputs = []
            for index, item in enumerate(items):
                if isinstance(item, dict) and (image := save_image(item, args.output, index)) is not None:
                    outputs.append(image)
        if not outputs:
            raise RuntimeError("No usable image in response")
        print(json.dumps({
            "success": True,
            "type": "image",
            "backend": args.backend,
            "local_path": outputs[0]["local_path"],
            "remote_url": outputs[0]["remote_url"],
            "images": outputs,
            "count": len(outputs),
            "model": model,
            "prompt": payload.get("prompt", ""),
            "aspect_ratio": None if args.layer_decomposition or provider_size else aspect_ratio,
            "resolution": resolution,
            "size": payload["size"],
            "used_reference_image": bool(images),
            "layer_decomposition": args.layer_decomposition,
            "usage": body.get("usage"),
            "request_id": request_id,
            **layer_fields,
        }, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        message = str(exc).replace(api_key, "[REDACTED]") if api_key else str(exc)
        print(json.dumps({
            "success": False, "backend": args.backend, "model": model, "request_id": request_id, "error": message,
        }, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
