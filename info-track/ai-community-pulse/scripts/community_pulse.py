#!/usr/bin/env python3
"""Collect fixed-channel AI community topics and render a compact brief."""

from __future__ import annotations

import argparse
import concurrent.futures
import email.utils
import gzip
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict, deque
from collections.abc import Iterable
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parent.parent
CHANNELS_PATH = BASE_DIR / "references" / "channels.json"
LOCAL_TZ = ZoneInfo("Asia/Shanghai")
TOPIC_HEADINGS = {
    "sysadmin": "🐧 Linux 与系统管理",
    "systems": "🖥️ AI 系统与本地推理",
    "agents": "🤖 Agent 与开发工具",
    "workflows": "🔧 工作流与产品实践",
    "models": "🧠 模型与评测",
    "semiconductors": "🧱 芯片、半导体与算力",
}
TOPIC_ORDER = list(TOPIC_HEADINGS)
DEFAULT_PER_TOPIC = 3
DEFAULT_BRIEF_LIMIT = 12
USER_AGENT = "ai-community-pulse/1.0 (+fixed-channel collector)"
EXCLUDED_HOSTS = {"github.com", "www.github.com"}
DEFAULT_MAX_SECONDS = 720
HTTP_TIMEOUT_SECONDS = 6
OPENCLI_TIMEOUT_SECONDS = 12
OPENCLI_WORKERS = 1
OPENCLI_SEMAPHORE = threading.BoundedSemaphore(1)
LOCAL_NO_PROXY = ("localhost", "127.0.0.1", "::1")


def proxy_url(value: str) -> str:
    cleaned = value.strip()
    parsed = urllib.parse.urlsplit(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise argparse.ArgumentTypeError("proxy must be an http:// or https:// URL")
    return cleaned


def configure_proxy(
    http_proxy: str | None,
    https_proxy: str | None,
    no_proxy: str | None,
) -> None:
    """Apply explicit proxy settings only to this process and its children."""
    if not any((http_proxy, https_proxy, no_proxy)):
        return

    for scheme, value in (("http", http_proxy), ("https", https_proxy)):
        for key in (f"{scheme}_proxy", f"{scheme.upper()}_PROXY"):
            if value:
                os.environ[key] = value
            elif http_proxy or https_proxy:
                os.environ.pop(key, None)

    bypass = [*LOCAL_NO_PROXY]
    bypass.extend(part.strip() for part in (no_proxy or "").split(",") if part.strip())
    bypass_value = ",".join(dict.fromkeys(bypass))
    os.environ["no_proxy"] = bypass_value
    os.environ["NO_PROXY"] = bypass_value

    node_options = os.environ.get("NODE_OPTIONS", "").strip()
    if (http_proxy or https_proxy) and "--use-env-proxy" not in node_options.split():
        os.environ["NODE_OPTIONS"] = f"{node_options} --use-env-proxy".strip()
    if http_proxy or https_proxy:
        os.environ["NODE_NO_WARNINGS"] = "1"

    urllib.request.install_opener(urllib.request.build_opener())


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return data


def dump_json(data: dict[str, Any], path: Path | None) -> None:
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if path is None:
        print(payload, end="")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload, encoding="utf-8")


def write_text(text: str, path: Path | None) -> None:
    if path is None:
        print(text, end="")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def clean_text(value: Any, limit: int = 420) -> str:
    text = re.sub(r"<[^>]+>", " ", str(value or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def describe_error(exc: BaseException) -> str:
    message = str(exc).strip().replace("<", "[").replace(">", "]")
    if not message:
        message = repr(exc).replace("<", "[").replace(">", "]")
    return f"{type(exc).__name__}: {message}"


def log_progress(message: str) -> None:
    print(f"[ai-community-pulse] {message}", file=sys.stderr, flush=True)


def remaining_timeout(deadline: float | None, default: float) -> float:
    if deadline is None:
        return default
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("collection deadline exceeded")
    return max(0.2, min(default, remaining))


def read_json_url(url: str, timeout: float) -> Any:
    # Large Polymarket event pages require gzip. urllib leaves decoding to us.
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json", "Accept-Encoding": "gzip"},
    )
    opener = urllib.request.build_opener()
    with opener.open(request, timeout=timeout) as response:
        payload = response.read()
        if response.headers.get("Content-Encoding", "").strip().lower() == "gzip":
            payload = gzip.decompress(payload)
    if not payload:
        raise ValueError("empty response body")
    return json.loads(payload.decode("utf-8"))


def http_json(url: str, timeout: int = HTTP_TIMEOUT_SECONDS, deadline: float | None = None) -> Any:
    try:
        return read_json_url(url, remaining_timeout(deadline, timeout))
    except Exception as exc:
        raise RuntimeError(f"request failed: {describe_error(exc)}") from exc


def http_bytes(url: str, timeout: int = HTTP_TIMEOUT_SECONDS, deadline: float | None = None) -> bytes:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml,application/xml,text/xml"},
    )
    try:
        with urllib.request.urlopen(request, timeout=remaining_timeout(deadline, timeout)) as response:
            payload = response.read()
    except Exception as exc:
        raise RuntimeError(f"request failed: {describe_error(exc)}") from exc
    if not payload:
        raise RuntimeError("request failed: empty response body")
    return payload


def parse_date(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    text = str(value).strip().replace("Z", "+00:00")
    try:
        result = datetime.fromisoformat(text)
    except ValueError:
        result = None
        for pattern in (
            "%a %b %d %H:%M:%S %z %Y",
            "%m/%d/%Y, %I:%M:%S %p",
            "%m/%d/%Y, %H:%M:%S",
        ):
            try:
                result = datetime.strptime(text, pattern)
                break
            except ValueError:
                continue
        if result is None:
            return None
    return result.replace(tzinfo=LOCAL_TZ) if result.tzinfo is None else result


def iso_or_none(value: Any) -> str | None:
    parsed = parse_date(value)
    return parsed.astimezone(timezone.utc).isoformat() if parsed else None


def within_window(value: Any, start: datetime, end: datetime) -> bool:
    parsed = parse_date(value)
    return parsed is not None and start <= parsed <= end


def normalized_url(url: str) -> str:
    parsed = urllib.parse.urlsplit(url)
    query = urllib.parse.urlencode(
        sorted(
            (key, value)
            for key, value in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
            if not key.casefold().startswith(("utm_", "ref"))
        )
    )
    return urllib.parse.urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path.rstrip("/"), query, ""))


def excluded_url(url: str) -> bool:
    host = urllib.parse.urlsplit(url).netloc.lower().split(":", 1)[0]
    return host in EXCLUDED_HOSTS


def keyword_matches(text: str, keywords: Iterable[str]) -> bool:
    haystack = text.casefold()
    for keyword in keywords:
        needle = keyword.casefold()
        if re.fullmatch(r"[a-z0-9][a-z0-9+._/-]*", needle):
            if re.search(rf"(?<![a-z0-9]){re.escape(needle)}(?![a-z0-9])", haystack):
                return True
        elif needle in haystack:
            return True
    return False


# Exclude the subject even when it appears in an unrelated fixed feed or a URL.
EXCLUDED_SUBJECT = re.compile(r"open[\s_.-]*claw|askclaw|clawdbot|moltbot", re.IGNORECASE)
SHELL_EXAMPLE = re.compile(
    r"(?:^|[\s$\x60])(?:find|grep|awk|sed|tar|du|df|ip|ss|ls|ps|tail|head|cut|stat|curl|chmod|chown|mount|sort|xargs|"
    r"rsync|strace|lsof|dmesg|systemctl|journalctl|sysctl|tcpdump|ssh|sudo|apt|dnf)\s+(?:[-/.'\x22]|[\w:]+=|"
    r"!!|status\b|show\b|edit\b|restart\b|list-\w+|[a-z]+\.service\b)|/(?:etc|proc|sys|var/log)/", re.IGNORECASE,
)
NOISE = re.compile(
    r"\b(?:quota reset|limit resets?|reset (?:time|today|my quota|your quota|the quota)|usage (?:cap|limits?)|"
    r"promotional credits?|promotional \w+ credits?|credits? expired|subscription (?:expired|plans?)|"
    r"out of credits|free credits|promo code|coupon|giveaway|referral link|discount code|"
    r"subscribe (?:now|to)|join (?:us|our|my|the waitlist)|sign up (?:now|for)|webinar|"
    r"market size|market forecast|looking to connect|newsletter signup|promo credits|credit reset|in this course|which model should i|how to (?:sign up|subscribe|buy)|how do i (?:subscribe|sign up|buy)|"
    r"should i (?:buy|swap|upgrade to|subscribe)|would you (?:buy|swap|pay for|subscribe to)|"
    r"happy new year|is (?:it|pro|plus) worth it|which (?:plan|subscription)|beginner here)\b|"
    r"(?:credits?|quota|limits?).{0,24}\breset\b|\breset.{0,20}(?:quota|credits?|limits?)\b|"
    r"\b(?:used|hit|consumed|exhausted|ran out of)\b.{0,45}\b(?:quota|credits|subscription limit)\b|"
    r"\b\d{1,3}% of (?:my |your |the )?.{0,26}\bquota\b|"
    r"额度.{0,8}(?:重置|刷新|不够|用完)|重置.{0,6}额度|拼车|优惠码|邀请返利|免费领|订阅优惠|抽奖|求邀请码|"
    r"^(?:what (?:do|can|should) i do with|what should i (?:buy|use)|would you use|would anyone use|which (?:gpu|laptop|subscription) should|anyone want to buy)\b|"
    r"新年快乐|怎么开通|如何购买|套餐怎么选", re.IGNORECASE,
)
PRACTICE = re.compile(
    r"\b(?:benchmarked|tested|measured|reproduced|compared|profiling|profiled|debugged|debugging|"
    r"postmortem|post-mortem|root cause|workaround|regression|deadlock|oom|segfault|"
    r"(?:server|kernel|process|driver|application|app|system|gpu) crash(?:es|ed)?|"
    r"troubleshoot(?:ing)?|latency|throughput|p99|p95|cache hit|memory leak|failed|timeouts?|"
    r"failover|rollback|test suite|eval harness|ablation|false positive|false negative|"
    r"how (?:i|we) (?:built|implemented|shipped|fixed|optimized|deployed|evaluated)|"
    r"step[- ]by[- ]step|before and after|i (?:ran|trained|migrated|automated|replaced|switched)|"
    r"we (?:migrated|automated|replaced|switched)|cut costs?|cost breakdown|benchmarks? (?:on|of)|"
    r"reproducible|experiments?|retrospective|what i learned|lessons? learned|from scratch|"
    r"steps to reproduce|repro steps|test setup|error rate|health checks?|retries|"
    r"checkpoints?|parallel .{1,24} nodes|scoped .{0,24}key|access controls?|retry policy|"
    r"cache invalidation|failure modes?|worktrees|testing strategy|runbook|"
    r"error handler|fallback|stuck at|disconnecting|infinite loop|"
    r"latency bottleneck|memory bottleneck|training bottleneck|first byte|from source|pipeline stages?|cost per (?:request|task|token)|speedup|"
    r"tensor parallel|parallelism|loss curve|accuracy|breakdown|latency distribution)\b|"
    r"\b\d+(?:\.\d+)?\s*(?:x|×)\s*(?:faster|slower|rtx|rx|h\d+|a\d+|b\d+)|"
    r"(?:\d+\.?\d*%|[$€]\d+(?:\.\d+)?)\s*(?:of|per|faster|slower|less|more|lower|higher)\b|"
    r"\b(?:up|down|(?:reduced?|improved?|cut|lowered)(?: [a-z]+){0,4} by) \d+(?:\.\d+)?%|"
    r"\b(?:pip install|docker run|apt install|case-sensitive|case-insensitive|command not found)\b|"
    r"\bcosts? (?:[$€]|per\b)|\b(?:ranked?|ranks) #\d+.{0,60}\b(?:score|at|from)\b|"
    r"\d+(?:[.,]\d+)?\s*(?:ms|[µμ]s|gbps|watt[s]?|[km]? (?:tokens?|requests?)|"
    r"tok(?:ens?)?/s|t/s|rps|qps)\b|(?:--[a-z][a-z-]{3,})|"
    r"\b(?:ran|runs?|fits?|uses?|saved|wrote|requires?|consumes?|reduced|cut|freed|to|from|less than)\b"
    r".{0,30}?\b\d+(?:[.,]\d+)?\s*[kmgt]i?b\b|"
    r"复现|故障|排查|排障|实测|调优|对照实验|压测|根因|复盘|回滚|吞吐|丢包|内存泄漏|死锁|"
    r"迁移过程|配置示例|故障转移|节省了|踩坑|验收|延迟降低|成本对比", re.IGNORECASE,
)
TECHNICAL = re.compile(
    r"\b(?:benchmarks?|evaluation|dataset|quantization|quantized|training|fine[- ]tuning|"
    r"inference|vram|offload|attention|precision|scheduler|compilers?|architecture|"
    r"benchmarked|time per output token|zero-copy|booting|uefi|bash script|"
    r"bottleneck|drivers?|patch(?:es)?|kernel|firmware|filesystem|permission[s]?|backup|"
    r"vulnerabilit(?:y|ies)|security fix|cve-\d+|protocol|sandbox|context window|"
    r"tool calling|agent harness|batching|parallelism|scaling|cache|performance|"
    r"routing|monitoring|configuration|compatibility|mitigation|optimization|"
    r"analysis index|language models?|model weights?|hardware requirements|inference engine|api server|running locally|memory bandwidth|runtime|distillation|latency|replicas?|segmentation|vs\.?|versus)\b|"
    r"测试集|评测|对比|性能|量化|推理速度|驱动|补丁|显存|内存占用|上下文|并发|监控|隔离|权限|调度|备份|兼容性|文件系统",
    re.IGNORECASE,
)


# Prefer a concrete command, fault, or measured outcome over descriptions of a product.
DETAIL = re.compile(
    r"\b(?:root cause|regression|workaround|failover|deadlock|oom|segfault|rollback|"
    r"postmortem|disconnecting|command not found|health checks?|error handler|stuck at|"
    r"\d+x [abh]\d{2,3}|p99|p95|failed|debugged|reproduced|cost per task|error rate|failure modes?)\b|"
    r"\d+\.?\d*\s*(?:%|ms\b|tok(?:ens?)?/s\b|t/s\b|requests?/s\b|x faster\b)|"
    r"复现|根因|排查|复盘|压测|故障|死锁|内存泄漏|回滚|实测", re.IGNORECASE,
)


def content_text(value: str) -> str:
    """Exclude short URL slugs from keyword and measurement detection."""
    return re.sub(r"https?://\S+|(?<!\S)#(?!\d)\w+", " ", value, flags=re.IGNORECASE).strip()


def scheduled_registry(config: dict[str, Any], end: datetime) -> dict[str, Any]:
    """Activate weekly feeds only on the configured Shanghai calendar day."""
    registry = deepcopy(config)
    weekly = registry.get("weekly", {})
    active = end.astimezone(LOCAL_TZ).isoweekday() == weekly.get("iso_weekday")
    registry["_weekly_active"] = active
    registry["_skipped"] = [] if active else weekly.get("sources", [])
    for key in ("twitter_accounts", "reddit_subreddits"):
        daily = registry[key]
        seen = {channel.casefold() for channels in daily.values() for channel in channels}
        for topic, channels in weekly.get(key, {}).items():
            for channel in channels:
                if channel.casefold() in seen:
                    raise ValueError(f"weekly channel also configured elsewhere: {key}/{channel}")
                seen.add(channel.casefold())
            if active:
                daily.setdefault(topic, []).extend(channels)
    return registry


def screen_candidates(items: Iterable[dict[str, Any]], registry: dict[str, Any]) -> list[dict[str, Any]]:
    """Use evidence cues for triage. The editor still checks the underlying claim."""
    weekly = registry.get("weekly", {})
    weekly_channels = {
        (source, name.casefold())
        for source, key in (("twitter", "twitter_accounts"), ("reddit", "reddit_subreddits"))
        for group in weekly.get(key, {}).values() for name in group
    }
    practice_only = {
        (source, name.casefold())
        for source, group in registry.get("practice_only", {}).items() for name in group
    }
    kept = []
    for row in items:
        source = row["source"]
        key = (source, row["channel"].casefold())
        occasional = source in weekly.get("sources", []) or key in weekly_channels
        if occasional and not registry.get("_weekly_active"):
            continue
        text = f"{row['title']} {row['summary']}"
        if EXCLUDED_SUBJECT.search(f"{text} {row['channel']} {urllib.parse.unquote(row['url'])}"):
            continue
        text = content_text(text)
        if NOISE.search(text) or re.match(r"^RT\s+@", text, re.IGNORECASE):
            continue
        if row["kind"] == "prediction_market":
            if row["metrics"].get("probability") is None:
                continue
            signal = "market"
        elif SHELL_EXAMPLE.search(text) or PRACTICE.search(text):
            signal = "practice"
        elif not occasional and key not in practice_only and TECHNICAL.search(text):
            signal = "technical"
        else:
            continue
        kept.append({**row, "signal": signal, "cadence": "weekly" if occasional else "daily"})
    return kept


def classify(text: str, registry: dict[str, Any], preferred: str | None = None) -> str | None:
    if EXCLUDED_SUBJECT.search(text):
        return None
    text = content_text(text)
    topics = registry["topics"]
    matches: list[tuple[int, str]] = []
    for topic in TOPIC_ORDER:
        if topic not in topics:
            continue
        count = sum(1 for word in topics[topic]["keywords"] if keyword_matches(text, [word]))
        if topic == "sysadmin" and SHELL_EXAMPLE.search(text):
            count += 1
        if count:
            matches.append((count, topic))
    if not matches:
        return None
    matches.sort(
        key=lambda row: (
            -row[0],
            row[1] != preferred if preferred else False,
            TOPIC_ORDER.index(row[1]),
        )
    )
    return matches[0][1]


def date_allowed(
    value: Any, start: datetime | None, end: datetime | None, allow_undated: bool = False,
) -> bool:
    if start is None or end is None:
        return True
    parsed = parse_date(value)
    if parsed is None:
        return allow_undated
    return start <= parsed <= end


def candidate(
    *, title: Any, url: Any, summary: Any, date: Any, source: str, channel: str,
    topic: str, kind: str = "community", metrics: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    clean_title = clean_text(title, 220)
    clean_url = str(url or "").strip()
    if not clean_title or not clean_url.startswith(("http://", "https://")) or excluded_url(clean_url):
        return None
    return {
        "title": clean_title,
        "url": clean_url,
        "summary": clean_text(summary or clean_title),
        "date": iso_or_none(date),
        "source": source,
        "channel": channel,
        "topic": topic,
        "kind": kind,
        "metrics": metrics or {},
    }


def opencli(
    args: list[str], timeout: int = OPENCLI_TIMEOUT_SECONDS, deadline: float | None = None,
) -> list[dict[str, Any]]:
    command = ["opencli", *args, "-f", "json"]
    if args[0] in {"twitter", "reddit", "linux-do", "bilibili", "zhihu"}:
        command.extend(["--window", "background", "--site-session", "ephemeral", "--keep-tab", "false"])
    with OPENCLI_SEMAPHORE:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=remaining_timeout(deadline, timeout),
            check=False,
        )
    if result.returncode not in (0, 66):
        message = clean_text(result.stdout or result.stderr or f"exit {result.returncode}", 260)
        raise RuntimeError(message)
    if result.returncode == 66 or not result.stdout.strip():
        return []
    payload = json.loads(result.stdout)
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("items", "posts", "results", "data"):
            rows = payload.get(key)
            if isinstance(rows, list):
                return [row for row in rows if isinstance(row, dict)]
    raise ValueError("OpenCLI output is not a list")


def add_source_status(
    statuses: dict[str, Any], source: str, ok: bool, raw: int, selected: int,
    error: str | None = None, warning: str | None = None,
) -> None:
    statuses[source] = {
        "ok": ok, "count": raw, "selected": selected, "error": error,
        **({"warning": warning} if warning else {}),
    }


def collect_bluesky(
    registry: dict[str, Any], start: datetime, end: datetime, deadline: float | None = None,
) -> tuple[list[dict[str, Any]], int]:
    output: list[dict[str, Any]] = []
    raw_count = 0
    successes = 0
    errors: list[str] = []
    endpoint = "https://public.api.bsky.app/xrpc/app.bsky.feed.getFeed"
    for feed in registry["bluesky_feeds"]:
        url = endpoint + "?" + urllib.parse.urlencode({"feed": feed["uri"], "limit": 35})
        try:
            payload = http_json(url, deadline=deadline)
            successes += 1
        except Exception as exc:
            errors.append(f"{feed['name']}: {describe_error(exc)}")
            continue
        rows = payload.get("feed", []) if isinstance(payload, dict) else []
        raw_count += len(rows)
        for row in rows:
            post = row.get("post", {})
            record = post.get("record", {})
            text = clean_text(record.get("text", ""), 600)
            created = record.get("createdAt") or post.get("indexedAt")
            if not within_window(created, start, end):
                continue
            topic = classify(text, registry, feed["topic"])
            if topic is None:
                continue
            author = post.get("author", {})
            handle = author.get("handle") or str(post.get("uri", "")).split("/")[2]
            rkey = str(post.get("uri", "")).rsplit("/", 1)[-1]
            item = candidate(
                title=text.split(". ", 1)[0] or text,
                url=f"https://bsky.app/profile/{handle}/post/{rkey}",
                summary=text,
                date=created,
                source="bluesky",
                channel=feed["name"],
                topic=topic,
                metrics={
                    "likes": post.get("likeCount"), "reposts": post.get("repostCount"),
                    "replies": post.get("replyCount"), "quotes": post.get("quoteCount"),
                },
            )
            if item:
                output.append(item)
    if successes == 0 and errors:
        raise RuntimeError("; ".join(errors))
    return output, raw_count


def collect_hackernews(
    registry: dict[str, Any], start: datetime, end: datetime, deadline: float | None = None,
) -> tuple[list[dict[str, Any]], int]:
    output: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    raw_count = 0
    root = "https://hacker-news.firebaseio.com/v0"
    feed_by_id: dict[int, str] = {}
    for feed in registry["hackernews_feeds"]:
        ids = http_json(f"{root}/{feed}.json", deadline=deadline)[:45]
        for item_id in ids:
            if item_id not in seen_ids:
                seen_ids.add(item_id)
                feed_by_id[item_id] = feed

    def fetch_item(item_id: int) -> tuple[int, dict[str, Any] | None]:
        try:
            row = http_json(f"{root}/item/{item_id}.json", deadline=deadline)
            return item_id, row if isinstance(row, dict) else None
        except Exception:
            return item_id, None

    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        rows = list(pool.map(fetch_item, feed_by_id))

    for item_id, row in rows:
        if row is None:
            continue
        raw_count += 1
        title = clean_text(row.get("title", ""))
        body = clean_text(row.get("text", ""))
        if not within_window(row.get("time"), start, end):
            continue
        topic = classify(f"{title} {body}", registry)
        if topic is None:
            continue
        item = candidate(
            title=title,
            url=f"https://news.ycombinator.com/item?id={item_id}",
            summary=body or title,
            date=row.get("time"),
            source="hackernews",
            channel=feed_by_id[item_id].replace("stories", ""),
            topic=topic,
            metrics={"points": row.get("score"), "comments": row.get("descendants")},
        )
        if item:
            output.append(item)
    return output, raw_count


def collect_v2ex(
    registry: dict[str, Any], start: datetime, end: datetime, deadline: float | None = None,
) -> tuple[list[dict[str, Any]], int]:
    output: list[dict[str, Any]] = []
    raw_count = 0
    successes = 0
    errors: list[str] = []
    preferences: dict[str, set[str]] = defaultdict(set)
    for topic, nodes in registry["v2ex_nodes"].items():
        for node in nodes:
            preferences[node].add(topic)
    for node, topics in preferences.items():
        preferred = next(iter(topics)) if len(topics) == 1 else None
        try:
            rows = http_json(
                "https://www.v2ex.com/api/topics/show.json?"
                + urllib.parse.urlencode({"node_name": node}),
                deadline=deadline,
            )
            successes += 1
        except Exception as exc:
            errors.append(f"{node}: {describe_error(exc)}")
            continue
        if not isinstance(rows, list):
            continue
        raw_count += len(rows)
        for row in rows[:25]:
            title = clean_text(row.get("title", ""))
            body = clean_text(row.get("content", ""))
            if not within_window(row.get("created"), start, end):
                continue
            topic = classify(f"{title} {body}", registry, preferred)
            if topic is None:
                continue
            item = candidate(
                title=title,
                url=row.get("url") or f"https://www.v2ex.com/t/{row.get('id')}",
                summary=body or title,
                date=row.get("created"),
                source="v2ex",
                channel=node,
                topic=topic,
                metrics={"replies": row.get("replies")},
            )
            if item:
                output.append(item)
    if successes == 0 and errors:
        raise RuntimeError("; ".join(errors))
    return output, raw_count


def collect_opencli_public(
    registry: dict[str, Any], source: str, start: datetime, end: datetime,
    deadline: float | None = None,
) -> tuple[list[dict[str, Any]], int]:
    output: list[dict[str, Any]] = []
    raw_count = 0
    successes = 0
    errors: list[str] = []
    config_key = {"lobsters": "lobsters", "lesswrong": "lesswrong", "producthunt": "producthunt"}[source]
    specs = registry[config_key]

    def fetch_spec(spec: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]] | None, str | None]:
        try:
            rows = opencli(
                [source, spec["command"], *spec.get("args", []), "--limit", "25"],
                deadline=deadline,
            )
            return spec, rows, None
        except Exception as exc:
            return spec, None, describe_error(exc)

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(specs))) as pool:
        fetched = list(pool.map(fetch_spec, specs))

    for spec, rows, error in fetched:
        if error is not None:
            errors.append(f"{spec['channel']}: {error}")
            continue
        assert rows is not None
        successes += 1
        raw_count += len(rows)
        for row in rows:
            title = row.get("title") or row.get("name") or row.get("topic")
            summary = row.get("summary") or row.get("tagline") or row.get("description") or title
            topic = classify(
                f"{title or ''} {summary or ''} {row.get('tags', '')}",
                registry,
                spec.get("topic"),
            )
            if topic is None:
                continue
            date = row.get("created_at") or row.get("date") or row.get("published_at")
            if not date_allowed(date, start, end, bool(spec.get("allow_undated"))):
                continue
            item = candidate(
                title=title,
                url=row.get("url") or row.get("link"),
                summary=summary,
                date=date,
                source=source,
                channel=spec["channel"],
                topic=topic,
                kind="product" if source == "producthunt" else "community",
                metrics={key: row.get(key) for key in ("score", "comments", "karma", "rank") if row.get(key) is not None},
            )
            if item:
                output.append(item)
    if successes == 0 and errors:
        raise RuntimeError("; ".join(errors))
    return output, raw_count


def collect_lesswrong(
    registry: dict[str, Any], start: datetime, end: datetime, deadline: float | None = None,
) -> tuple[list[dict[str, Any]], int]:
    output: list[dict[str, Any]] = []
    raw_count = 0
    successes = 0
    errors: list[str] = []
    for spec in registry["lesswrong"]:
        try:
            root = ET.fromstring(http_bytes(spec["url"], timeout=15, deadline=deadline))
            successes += 1
        except Exception as exc:
            errors.append(f"{spec['channel']}: {describe_error(exc)}")
            continue
        rows = root.findall("./channel/item")
        raw_count += len(rows)
        for row in rows:
            title = clean_text(row.findtext("title") or "")
            summary = clean_text(row.findtext("description") or title)
            url = clean_text(row.findtext("link") or row.findtext("guid") or "")
            published_text = row.findtext("pubDate") or ""
            try:
                published = email.utils.parsedate_to_datetime(published_text)
            except (TypeError, ValueError):
                published = None
            if not date_allowed(published, start, end):
                continue
            topic = classify(f"{title} {summary}", registry)
            if topic is None:
                continue
            item = candidate(
                title=title,
                url=url,
                summary=summary,
                date=published,
                source="lesswrong",
                channel=spec["channel"],
                topic=topic,
            )
            if item:
                output.append(item)
    if successes == 0 and errors:
        raise RuntimeError("; ".join(errors))
    return output, raw_count


def json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except json.JSONDecodeError:
            return []
    return []


def collect_polymarket(
    registry: dict[str, Any], deadline: float | None = None,
    *, start: datetime | None = None, end: datetime | None = None,
) -> tuple[list[dict[str, Any]], int]:
    config = registry["polymarket"]
    urls = ["https://gamma-api.polymarket.com/events?active=true&closed=false&limit=200&order=volume24hr&ascending=false"]
    urls += [f"https://gamma-api.polymarket.com/events?active=true&closed=false&limit=100&tag_id={tag}" for tag in config["tag_ids"]]
    urls += [f"https://gamma-api.polymarket.com/events?active=true&closed=false&limit=100&series_id={series}" for series in config["series_ids"]]
    events: dict[str, dict[str, Any]] = {}
    for url in urls:
        rows = http_json(url, deadline=deadline)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if isinstance(row, dict):
                events[str(row.get("id") or row.get("slug"))] = row
    output: list[dict[str, Any]] = []
    for event in events.values():
        event_title = clean_text(event.get("title", ""))
        if not keyword_matches(event_title, config["terms"]):
            continue
        markets = event.get("markets") if isinstance(event.get("markets"), list) else []
        active_markets = [market for market in markets if not market.get("closed")]
        selected_market = max(
            active_markets or markets or [{}],
            key=lambda market: float(market.get("volume24hr") or market.get("liquidity") or 0),
        )
        title = clean_text(selected_market.get("question") or event_title)
        topic = classify(f"{event_title} {title}", registry)
        if topic is None:
            continue
        probability = None
        outcomes = json_list(selected_market.get("outcomes"))
        prices = json_list(selected_market.get("outcomePrices"))
        if len(outcomes) == len(prices) and outcomes:
            try:
                yes_index = next((i for i, outcome in enumerate(outcomes) if str(outcome).casefold() == "yes"), 0)
                probability = round(float(prices[yes_index]) * 100, 1)
            except (ValueError, TypeError):
                pass
        summary = f"当前市场概率约 {probability}%（市场定价，不是事实判断）" if probability is not None else "预测市场事件（市场定价，不是事实判断）"
        item = candidate(
            title=f"预测市场：{title}",
            url=f"https://polymarket.com/event/{event.get('slug')}",
            summary=summary,
            date=event.get("creationDate") or event.get("createdAt"),
            source="polymarket",
            channel="AI / chips fixed market universe",
            topic=topic,
            kind="prediction_market",
            metrics={
                "probability": probability,
                "volume24hr": selected_market.get("volume24hr") or event.get("volume24hr"),
                "liquidity": selected_market.get("liquidity") or event.get("liquidity"),
            },
        )
        if item and date_allowed(item["date"], start, end):
            output.append(item)
    return output, len(events)


def row_to_generic_candidate(
    row: dict[str, Any], registry: dict[str, Any], source: str, channel: str, preferred: str | None = None,
) -> dict[str, Any] | None:
    if source == "twitter" and row.get("is_retweet"):
        return None
    title = row.get("title") or row.get("text") or row.get("content") or row.get("name")
    summary = row.get("summary") or row.get("description") or row.get("selftext") or row.get("text") or row.get("content") or title
    query = f"{title or ''} {summary or ''}"
    topic = classify(query, registry, preferred)
    # Measurements on a dedicated channel may omit the project name.
    if (
        topic is None and preferred in registry["topics"]
        and not EXCLUDED_SUBJECT.search(query) and PRACTICE.search(content_text(query))
    ):
        topic = preferred
    if topic is None:
        return None
    url = row.get("url") or row.get("link") or row.get("permalink")
    if isinstance(url, str) and url.startswith("/"):
        bases = {"reddit": "https://www.reddit.com", "twitter": "https://x.com", "bilibili": "https://www.bilibili.com", "zhihu": "https://www.zhihu.com", "linux-do": "https://linux.do"}
        url = bases.get(source, "") + url
    return candidate(
        title=title, url=url, summary=summary,
        date=(
            row.get("created_at") or row.get("created_utc") or row.get("created")
            or row.get("date") or row.get("time") or row.get("published_at")
        ),
        source=source, channel=channel, topic=topic,
        metrics={key: row.get(key) for key in ("score", "comments", "likes", "replies", "rank") if row.get(key) is not None},
    )


def collect_browser_sources(
    registry: dict[str, Any],
    start: datetime | None = None,
    end: datetime | None = None,
    deadline: float | None = None,
) -> tuple[
    dict[str, list[dict[str, Any]]], dict[str, tuple[int, int]], dict[str, str], dict[str, str]
]:
    collected: dict[str, list[dict[str, Any]]] = defaultdict(list)
    counts: dict[str, tuple[int, int]] = {}
    errors: dict[str, str] = {}
    warnings: dict[str, str] = {}

    tasks: list[tuple[str, str, str | None, bool, list[str]]] = []
    skipped = registry.get("_skipped", [])
    for source, config_key in (("twitter", "twitter_accounts"), ("reddit", "reddit_subreddits")):
        preferences: dict[str, set[str]] = defaultdict(set)
        for preferred, channels in registry[config_key].items():
            for channel in channels:
                preferences[channel].add(preferred)
        for channel, topics in preferences.items():
            preferred = next(iter(topics)) if len(topics) == 1 else None
            args = (
                [source, "tweets", channel, "--limit", "12"]
                if source == "twitter"
                else [source, "subreddit", channel, "--sort", "hot", "--limit", "12"]
            )
            tasks.append((source, channel, preferred, False, args))

    for source, config_key in (("zhihu", "zhihu"), ("linux-do", "linux_do"), ("bilibili", "bilibili")):
        if source in skipped:
            continue
        for spec in registry[config_key]:
            tasks.append(
                (
                    source,
                    spec["channel"],
                    spec.get("topic"),
                    bool(spec.get("allow_undated")),
                    [source, spec["command"], *spec.get("args", []), "--limit", "25"],
                )
            )

    def fetch_channel(
        task: tuple[str, str, str | None, bool, list[str]],
    ) -> tuple[str, str, str | None, bool, list[dict[str, Any]] | None, str | None]:
        source, channel, preferred, allow_undated, command = task
        try:
            timeout = {"bilibili": 20, "reddit": 18}.get(source, OPENCLI_TIMEOUT_SECONDS)
            rows = opencli(command, timeout=timeout, deadline=deadline)
            return source, channel, preferred, allow_undated, rows, None
        except subprocess.TimeoutExpired as exc:
            return source, channel, preferred, allow_undated, None, f"timeout ({exc.timeout:.0f}s)"
        except Exception as exc:
            return source, channel, preferred, allow_undated, None, describe_error(exc)

    workers = max(1, min(OPENCLI_WORKERS, len(tasks)))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(fetch_channel, task): index
            for index, task in enumerate(tasks)
        }
        fetched: list[
            tuple[str, str, str | None, bool, list[dict[str, Any]] | None, str | None] | None
        ] = [None] * len(tasks)
        completed = 0
        for future in concurrent.futures.as_completed(futures):
            fetched[futures[future]] = future.result()
            completed += 1
            if completed % 10 == 0 or completed == len(tasks):
                log_progress(f"browser channels complete={completed}/{len(tasks)}")

    raw_by_source: dict[str, int] = defaultdict(int)
    selected_by_source: dict[str, int] = defaultdict(int)
    successes_by_source: dict[str, int] = defaultdict(int)
    errors_by_source: dict[str, list[str]] = defaultdict(list)
    for result in fetched:
        assert result is not None
        source, channel, preferred, allow_undated, rows, error = result
        if error is not None:
            errors_by_source[source].append(f"{channel}: {error}")
            continue
        assert rows is not None
        successes_by_source[source] += 1
        raw_by_source[source] += len(rows)
        for row in rows:
            item = row_to_generic_candidate(row, registry, source, channel, preferred)
            if item and date_allowed(item.get("date"), start, end, allow_undated):
                collected[source].append(item)
                selected_by_source[source] += 1

    for source in ("twitter", "reddit", "zhihu", "linux-do", "bilibili"):
        if source in skipped:
            continue
        channel_errors = errors_by_source[source]
        if successes_by_source[source]:
            counts[source] = (raw_by_source[source], selected_by_source[source])
            if channel_errors:
                warnings[source] = clean_text("; ".join(channel_errors), 720)
        else:
            errors[source] = clean_text("; ".join(channel_errors) or "all fixed channels failed", 720)
    return collected, counts, errors, warnings


def deduplicate(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    output: list[dict[str, Any]] = []
    for item in items:
        key = normalized_url(item["url"])
        if key in seen:
            continue
        seen.add(key)
        output.append(item)
    return output


def configured_channel_count(registry: dict[str, Any], source: str) -> int:
    direct_keys = {
        "bluesky": "bluesky_feeds",
        "hackernews": "hackernews_feeds",
        "lobsters": "lobsters",
        "lesswrong": "lesswrong",
        "producthunt": "producthunt",
        "zhihu": "zhihu",
        "linux-do": "linux_do",
        "bilibili": "bilibili",
    }
    if source in direct_keys:
        return len(registry[direct_keys[source]])
    if source == "v2ex":
        return len({channel for channels in registry["v2ex_nodes"].values() for channel in channels})
    if source in ("twitter", "reddit"):
        key = "twitter_accounts" if source == "twitter" else "reddit_subreddits"
        return len({channel for channels in registry[key].values() for channel in channels})
    if source == "polymarket":
        return 1
    return 0


def add_source_diagnostics(
    statuses: dict[str, Any], items: list[dict[str, Any]], registry: dict[str, Any],
) -> None:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in items:
        grouped[item["source"]].append(item)
    for source, status in statuses.items():
        source_items = grouped.get(source, [])
        status["channels_configured"] = configured_channel_count(registry, source)
        status["deduplicated"] = len(source_items)
        status["topics"] = {
            topic: sum(item["topic"] == topic for item in source_items)
            for topic in TOPIC_ORDER
        }
        status["channels_with_candidates"] = len({item["channel"] for item in source_items})


def collect_document(args: argparse.Namespace) -> dict[str, Any]:
    end = datetime.now(timezone.utc)
    registry = scheduled_registry(load_json(args.channels), end)
    skipped = registry["_skipped"]
    start = end - timedelta(hours=args.hours)
    deadline = time.monotonic() + args.max_seconds
    statuses: dict[str, Any] = {}
    candidates: list[dict[str, Any]] = []

    collectors = {
        "bluesky": lambda: collect_bluesky(registry, start, end, deadline),
        "hackernews": lambda: collect_hackernews(registry, start, end, deadline),
        "v2ex": lambda: collect_v2ex(registry, start, end, deadline),
        "lobsters": lambda: collect_opencli_public(registry, "lobsters", start, end, deadline),
        "lesswrong": lambda: collect_lesswrong(registry, start, end, deadline),
        "producthunt": lambda: collect_opencli_public(registry, "producthunt", start, end, deadline),
        "polymarket": lambda: collect_polymarket(registry, deadline, start=start, end=end),
    }
    collectors = {k: v for k, v in collectors.items() if k not in skipped}
    log_progress(
        f"collecting {len(collectors)} public sources in parallel "
        f"(deadline={args.max_seconds}s)"
    )
    public_results: dict[str, tuple[list[dict[str, Any]], int] | BaseException] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(collectors)) as pool:
        futures = {pool.submit(collector_fn): source for source, collector_fn in collectors.items()}
        for future in concurrent.futures.as_completed(futures):
            source = futures[future]
            try:
                rows, raw = future.result()
                public_results[source] = (rows, raw)
                log_progress(f"source={source} ok raw={raw} matched={len(rows)}")
            except Exception as exc:
                public_results[source] = exc
                message = clean_text(describe_error(exc), 360)
                log_progress(f"source={source} failed error={message}")

    for source in collectors:
        result = public_results[source]
        if isinstance(result, BaseException):
            message = clean_text(describe_error(result), 360)
            add_source_status(statuses, source, False, 0, 0, message)
        else:
            rows, raw = result
            candidates.extend(rows)
            add_source_status(statuses, source, True, raw, len(rows))

    browser_sources = ["twitter", "reddit", "zhihu", "linux-do", "bilibili"]
    browser_sources = [source for source in browser_sources if source not in skipped]
    if args.skip_browser:
        for source in browser_sources:
            add_source_status(statuses, source, False, 0, 0, "browser-backed collection disabled by --skip-browser")
    else:
        try:
            log_progress(
                f"collecting browser-backed fixed channels with {OPENCLI_WORKERS} worker(s)"
            )
            browser_rows, counts, errors, warnings = collect_browser_sources(
                registry, start, end, deadline
            )
            for source in browser_sources:
                if source in errors:
                    add_source_status(statuses, source, False, 0, 0, errors[source])
                    log_progress(f"source={source} failed error={errors[source]}")
                    continue
                rows = browser_rows.get(source, [])
                raw, selected = counts.get(source, (0, 0))
                candidates.extend(rows)
                add_source_status(statuses, source, True, raw, selected, warning=warnings.get(source))
                log_progress(f"source={source} ok raw={raw} matched={selected}")
        except Exception as exc:
            message = clean_text(describe_error(exc), 360)
            for source in browser_sources:
                if source not in statuses:
                    add_source_status(statuses, source, False, 0, 0, message)
            log_progress(f"browser collection failed error={message}")

    shortlisted = screen_candidates(candidates, registry)
    screened = Counter(row["source"] for row in shortlisted)
    for name, status in statuses.items():
        status["matched"] = status["selected"]
        status["selected"] = screened[name]
    deduplicated = deduplicate(shortlisted)
    add_source_diagnostics(statuses, deduplicated, registry)
    log_progress(f"collection complete candidates={len(deduplicated)}")
    return {
        "window": {"start": start.isoformat(), "end": end.isoformat(), "hours": args.hours},
        "sources": statuses,
        "candidates": deduplicated,
        "schedule": {
            "weekly_active": registry["_weekly_active"], "skipped_sources": skipped,
            "weekly_limit": registry.get("weekly", {}).get("max_items", 2),
        },
    }


def evidence_order(item: dict[str, Any]) -> tuple[bool, str]:
    text = content_text(f"{item['title']} {item.get('summary', '')}")
    return bool(SHELL_EXAMPLE.search(text) or DETAIL.search(text)), item.get("date") or ""


def select_brief(data: dict[str, Any], limit_per_topic: int = DEFAULT_PER_TOPIC) -> list[dict[str, Any]]:
    """Prefer evidence, rotate topics and channels, then allow a small weekly supplement."""
    schedule = data.get("schedule", {})
    remaining_weekly = schedule.get("weekly_limit", 2)
    chosen: list[dict[str, Any]] = []
    seen: set[str] = set()
    counts: Counter[str] = Counter()
    channels: Counter[tuple[str, str]] = Counter()
    pools: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for item in data.get("candidates", []):
        if item.get("cadence") == "weekly" and not schedule.get("weekly_active"):
            continue
        text = f"{item['title']} {item.get('summary', '')} {item['url']} {item['channel']}"
        if EXCLUDED_SUBJECT.search(urllib.parse.unquote(text)) or NOISE.search(content_text(text)):
            continue
        pools[(item.get("signal", "technical"), item["topic"])].append(item)
    for signal in ("practice", "technical", "market"):
        queues: dict[str, deque[dict[str, Any]]] = {}
        for topic in TOPIC_ORDER:
            by_channel: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
            for item in sorted(pools[(signal, topic)], key=evidence_order, reverse=True):
                by_channel[(item["source"], item["channel"])].append(item)
            queues[topic] = deque(
                bucket[i] for i in range(max(map(len, by_channel.values()), default=0))
                for bucket in by_channel.values() if i < len(bucket)
            )
        for _ in range(limit_per_topic):
            for topic, queue in queues.items():
                while queue and counts[topic] < limit_per_topic:
                    item = queue.popleft()
                    channel = (item["source"], item["channel"])
                    weekly = item.get("cadence") == "weekly"
                    title = re.sub(r"\W+", "", content_text(item["title"]).casefold())[:100]
                    if channels[channel] >= 2 or (weekly and remaining_weekly <= 0) or (title and title in seen):
                        continue
                    seen.add(title)
                    chosen.append(item)
                    counts[topic] += 1
                    channels[channel] += 1
                    remaining_weekly -= int(weekly)
                    if len(chosen) == DEFAULT_BRIEF_LIMIT:
                        return chosen
                    break
    return chosen


def render_markdown(data: dict[str, Any], limit_per_topic: int) -> str:
    start = parse_date(data["window"]["start"]).astimezone(LOCAL_TZ)
    end = parse_date(data["window"]["end"]).astimezone(LOCAL_TZ)
    lines = [
        f"# AI 社区与生态热点｜{end:%Y-%m-%d}",
        "",
        f"统计窗口：{start:%Y-%m-%d %H:%M} ～ {end:%Y-%m-%d %H:%M}（Asia/Shanghai）",
    ]
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in select_brief(data, limit_per_topic):
        grouped[item["topic"]].append(item)

    for topic in TOPIC_ORDER:
        lines += ["", f"## {TOPIC_HEADINGS[topic]}", ""]
        selected = grouped.get(topic, [])
        if not selected:
            lines.append("本期无入选话题。")
            continue
        for item in selected:
            title = item["title"]
            summary = item.get("summary") or title
            label = f"{item['source']} · {item['channel']}"
            lines += [f"### {title}", "", f"摘要：{summary}", "", "社区来源：", "", f"- [{label}]({item['url']})", ""]

    successful = [name for name, row in data.get("sources", {}).items() if row.get("ok") and not row.get("warning")]
    partial = [(name, row["warning"]) for name, row in data.get("sources", {}).items() if row.get("warning")]
    failed = [(name, row.get("error") or "unknown error") for name, row in data.get("sources", {}).items() if not row.get("ok")]
    lines += ["## 采集状态", "", f"- 成功：{', '.join(successful) if successful else '无'}"]
    if partial:
        lines.append("- 部分频道失败：" + "；".join(f"{name}（{clean_text(warning, 180)}）" for name, warning in partial))
    if failed:
        lines.append("- 未采集：" + "；".join(f"{name}（{clean_text(error, 160)}）" for name, error in failed))
    else:
        lines.append("- 未采集：无")
    skipped = data.get("schedule", {}).get("skipped_sources", [])
    if skipped:
        lines.append("- 按周采集，本期跳过：" + ", ".join(skipped))
    return "\n".join(lines).rstrip() + "\n"


def validate_document(data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for key in ("window", "sources", "candidates"):
        if key not in data:
            errors.append(f"missing top-level field: {key}")
    for index, item in enumerate(data.get("candidates", [])):
        for key in ("title", "url", "summary", "source", "channel", "topic", "kind", "metrics"):
            if key not in item:
                errors.append(f"candidates[{index}] missing {key}")
        if item.get("topic") not in TOPIC_ORDER:
            errors.append(f"candidates[{index}] invalid topic")
    return errors


def cmd_collect(args: argparse.Namespace) -> int:
    document = collect_document(args)
    errors = validate_document(document)
    if errors:
        raise ValueError("\n".join(errors))
    dump_json(document, args.output)
    return 0


def cmd_render(args: argparse.Namespace) -> int:
    data = load_json(args.input)
    errors = validate_document(data)
    if errors:
        raise ValueError("\n".join(errors))
    write_text(render_markdown(data, args.limit_per_topic), args.output)
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    document = collect_document(args)
    errors = validate_document(document)
    if errors:
        raise ValueError("\n".join(errors))
    dump_json(document, args.json_output)
    write_text(render_markdown(document, args.limit_per_topic), args.report_output)
    return 0


def add_collection_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--hours", type=int, default=72, help="Rolling collection window in hours (default: 72).")
    parser.add_argument("--channels", type=Path, default=CHANNELS_PATH, help="Fixed channel registry JSON.")
    parser.add_argument("--skip-browser", action="store_true", help="Skip browser/login-backed sources.")
    parser.add_argument(
        "--http-proxy",
        type=proxy_url,
        help="HTTP proxy URL for this collection process only.",
    )
    parser.add_argument(
        "--https-proxy",
        type=proxy_url,
        help="HTTPS proxy URL for this collection process only.",
    )
    parser.add_argument(
        "--no-proxy",
        help="Comma-separated hosts that bypass the explicit proxy; local bridge hosts are always included.",
    )
    parser.add_argument(
        "--max-seconds",
        type=int,
        default=DEFAULT_MAX_SECONDS,
        help=f"Overall collection deadline in seconds (default: {DEFAULT_MAX_SECONDS}).",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Collect fixed-channel AI community topics.")
    subparsers = parser.add_subparsers(dest="command", required=True)
    collect = subparsers.add_parser("collect", help="Collect candidates into JSON.")
    add_collection_args(collect)
    collect.add_argument("--output", type=Path, help="JSON output path; stdout when omitted.")
    collect.set_defaults(func=cmd_collect)

    render = subparsers.add_parser("render", help="Render collected JSON into Markdown.")
    render.add_argument("--input", type=Path, required=True)
    render.add_argument("--output", type=Path, help="Markdown output path; stdout when omitted.")
    render.add_argument("--limit-per-topic", type=int, default=DEFAULT_PER_TOPIC)
    render.set_defaults(func=cmd_render)

    run = subparsers.add_parser("run", help="Collect and render in one command.")
    add_collection_args(run)
    run.add_argument("--json-output", type=Path, required=True)
    run.add_argument("--report-output", type=Path, required=True)
    run.add_argument("--limit-per-topic", type=int, default=DEFAULT_PER_TOPIC)
    run.set_defaults(func=cmd_run)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if hasattr(args, "max_seconds") and args.max_seconds <= 0:
            raise ValueError("--max-seconds must be greater than zero")
        if hasattr(args, "http_proxy"):
            configure_proxy(args.http_proxy, args.https_proxy, args.no_proxy)
        return int(args.func(args))
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
