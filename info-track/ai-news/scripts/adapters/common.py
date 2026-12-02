"""Shared adapter helpers."""

from __future__ import annotations

import gzip
import html
import re
import time
from typing import Any
from urllib.request import Request, urlopen


USER_AGENT = "Mozilla/5.0 ai-news-skill/1.0"


def fetch_text(url: str, timeout: int = 30, *, accept_gzip: bool = False) -> str:
    headers = {"User-Agent": USER_AGENT}
    if accept_gzip:
        headers["Accept-Encoding"] = "gzip"
    request = Request(url, headers=headers)
    last_error: Exception | None = None
    for attempt in range(3):
        try:
            with urlopen(request, timeout=timeout) as response:
                payload = response.read()
                if response.headers.get("Content-Encoding", "").lower() == "gzip":
                    payload = gzip.decompress(payload)
                charset = response.headers.get_content_charset() or "utf-8"
                return payload.decode(charset, errors="replace")
        except Exception as exc:
            last_error = exc
            if "HTTP Error 429" in str(exc):
                break
            if attempt < 2:
                time.sleep(1 + attempt)
    assert last_error is not None
    raise last_error


def strip_html(value: str | None) -> str:
    text = re.sub(r"<script\b.*?</script>", " ", value or "", flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<style\b.*?</style>", " ", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def first_text(*values: Any) -> str:
    for value in values:
        if value is None:
            continue
        text = strip_html(str(value))
        if text:
            return text
    return ""


def absolutize_url(base_url: str, url: str) -> str:
    if not url:
        return ""
    if url.startswith(("http://", "https://")):
        return url
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        match = re.match(r"^(https?://[^/]+)", base_url)
        return (match.group(1) if match else base_url.rstrip("/")) + url
    return base_url.rstrip("/") + "/" + url
