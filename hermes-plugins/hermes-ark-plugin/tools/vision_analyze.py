"""Ark override for Hermes ``vision_analyze`` with host-owned media safety."""

from __future__ import annotations

import asyncio
from copy import deepcopy
import io
import json
from typing import Any

from tools.vision_tools import VISION_ANALYZE_SCHEMA as HOST_SCHEMA

try:
    from tools.vision_tools_history_budget import native_turn_duplicate
except ImportError:  # Older Hermes hosts expose no reliable current-turn identity.
    native_turn_duplicate = None


def vision_schema() -> dict[str, Any]:
    """Keep Hermes' input contract private to this override."""
    from ..common.config import section_backend

    backend = "Ark Agent Plan" if section_backend("vision_analyze") == "ark-agent-plan" else "Ark API"
    schema = deepcopy(HOST_SCHEMA)
    schema["description"] = (
        f"Get a separate visual analysis from {backend}. When an image or screenshot is already visible, "
        "answer directly from its pixels. An attachment path is only a reference. For an explicit request to use "
        f"{backend}, Doubao, vision_analyze or a second reader, you MUST call this tool with independent_review=true, "
        "directly as the first step, even for an attached image. This tool works independently of CLI skills. "
        "Otherwise call only for missing pixels (a file or URL) or for a region requiring magnification."
    )
    schema["parameters"]["properties"]["independent_review"] = {
        "type": "boolean",
        "description": "Set to true only when the user explicitly requests an independent external review.",
    }
    return schema


def check_ark_vision() -> bool:
    from ..common.config import section_api_key
    return bool(section_api_key("vision_analyze"))


def _crop(data: bytes, region: Any) -> tuple[bytes, str]:
    if not isinstance(region, list) or len(region) != 4:
        return data, ""
    from PIL import Image
    with Image.open(io.BytesIO(data)) as image:
        x1, y1, x2, y2 = (int(value) for value in region)
        left, right = sorted((max(0, min(image.width, x1)), max(0, min(image.width, x2))))
        top, bottom = sorted((max(0, min(image.height, y1)), max(0, min(image.height, y2))))
        if right <= left or bottom <= top:
            raise ValueError("region does not overlap the image")
        cropped = image.crop((left, top, right, bottom)).convert("RGB")
        buffer = io.BytesIO()
        cropped.save(buffer, format="JPEG", quality=92)
        return buffer.getvalue(), "image/jpeg"


async def ark_vision_analyze(args: dict[str, Any], **kw: Any) -> str:
    from tools.image_source import ResolveContext, resolve_image_source
    try:
        from tools.context import is_interrupted
    except ImportError:
        from tools.interrupt import is_interrupted
    from ..common.auth import require_api_key
    from ..common.client import bytes_to_data_url, extract_chat_text, post_json, response_error
    from ..common.config import ark_base_url, section, section_backend, timeout_seconds

    cfg = section("vision_analyze")
    backend = section_backend("vision_analyze")
    default_model = "doubao-seed-2.1-lite" if backend == "ark-agent-plan" else "doubao-seed-2-1-lite-260915"
    model = str(cfg.get("model") or default_model)
    if is_interrupted():
        return json.dumps({"success": False, "analysis": "", "error": "Interrupted", "provider": "ark"})
    try:
        ref = str(args.get("image_url") or "")
        region = args.get("region")
        if region is not None and (
            not isinstance(region, list) or len(region) != 4 or any(type(v) is not int for v in region)
        ):
            raise ValueError("region must contain four integer coordinates")
        if (ref and args.get("independent_review") is not True and native_turn_duplicate is not None
                and native_turn_duplicate(ref, region)):
            return json.dumps({
                "success": True, "provider": "ark", "already_in_context": True,
                "external_review_performed": False,
                "message": "The full image is already in context. No external call was made. Answer from the "
                           "attached pixels directly. Only if the user explicitly requested an external second "
                           "opinion, invoke vision_analyze with independent_review=true.",
            })
        resolved = await resolve_image_source(
            ref,
            ResolveContext(task_id=kw.get("task_id")),
        )
        data, cropped_mime = await asyncio.to_thread(_crop, resolved.data, region)
        image_url = bytes_to_data_url(data, cropped_mime or resolved.mime)
        response = await asyncio.to_thread(
            post_json,
            ark_base_url("vision_analyze"),
            "chat/completions",
            require_api_key("vision_analyze"),
            {
                "model": model,
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "image_url", "image_url": {"url": image_url}},
                        {"type": "text", "text": str(args.get("question") or "")},
                    ],
                }],
                "temperature": float(cfg.get("temperature", 0.1)),
                "max_tokens": int(cfg.get("max_tokens", 2000)),
            },
            timeout=max(timeout_seconds("vision_analyze", 300), 60),
        )
        if response.status_code >= 400:
            raise RuntimeError(response_error(response))
        text = extract_chat_text(response.json())
        if not text:
            raise RuntimeError("Ark vision response contained no analysis text")
        return json.dumps({"success": True, "analysis": text, "model": model, "provider": "ark",
                           "backend": backend, "external_review_performed": True}, ensure_ascii=False)
    except Exception as exc:
        return json.dumps({"success": False, "analysis": "", "error": str(exc), "model": model, "provider": "ark", "backend": backend}, ensure_ascii=False)
