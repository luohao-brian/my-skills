from __future__ import annotations

import gzip
import importlib.util
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "community_pulse.py"
SPEC = importlib.util.spec_from_file_location("community_pulse", SCRIPT)
assert SPEC and SPEC.loader
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class CommunityPulseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = MODULE.load_json(MODULE.CHANNELS_PATH)

    def test_json_requests_accept_gzip_and_read_both_encodings(self) -> None:
        url = "https://gamma-api.polymarket.com/events?limit=200"
        payload = b'[{"id":"123"}]'
        for encoding in ("gzip", "GZip", ""):
            with self.subTest(encoding=encoding), mock.patch.object(
                MODULE.urllib.request, "build_opener"
            ) as build:
                opener = build.return_value
                response = opener.open.return_value.__enter__.return_value
                response.headers = {"Content-Encoding": encoding} if encoding else {}
                response.read.return_value = gzip.compress(payload) if encoding else payload
                self.assertEqual(MODULE.read_json_url(url, 5), [{"id": "123"}])
                request = opener.open.call_args.args[0]
                self.assertEqual(request.get_header("Accept-encoding"), "gzip")

    def test_local_date_is_parsed_in_shanghai_timezone(self) -> None:
        parsed = MODULE.parse_date("8/16/2026, 9:34:53 PM")
        self.assertEqual(parsed.astimezone(timezone.utc).isoformat(), "2026-08-16T13:34:53+00:00")

    def test_undated_rows_require_explicit_snapshot_permission(self) -> None:
        start = datetime(2026, 8, 15, tzinfo=timezone.utc)
        end = datetime(2026, 8, 17, tzinfo=timezone.utc)
        self.assertFalse(MODULE.date_allowed(None, start, end))
        self.assertTrue(MODULE.date_allowed(None, start, end, allow_undated=True))

    def test_created_field_reaches_candidate_date(self) -> None:
        item = MODULE.row_to_generic_candidate(
            {
                "title": "Local LLM inference engine update",
                "created": "8/16/2026, 9:34:53 PM",
                "url": "/r/LocalLLM/comments/abc123/topic/",
            },
            self.registry,
            "reddit",
            "LocalLLM",
        )
        self.assertEqual(item["date"], "2026-08-16T13:34:53+00:00")
        self.assertEqual(item["url"], "https://www.reddit.com/r/LocalLLM/comments/abc123/topic/")

    def test_content_score_beats_channel_preference(self) -> None:
        topic = MODULE.classify(
            "A new LLM benchmark for reasoning models",
            self.registry,
            preferred="agents",
        )
        self.assertEqual(topic, "models")

    def test_harness_and_inference_terms_fill_weak_topic_gaps(self) -> None:
        self.assertEqual(
            MODULE.classify("DeepSeek Harness desktop deployment", self.registry),
            "agents",
        )
        self.assertEqual(MODULE.classify("DSH desktop client", self.registry), "agents")
        self.assertEqual(
            MODULE.classify("Local LLM inference engine adds speculative decoding", self.registry),
            "systems",
        )

    def test_producthunt_category_rows_obey_window(self) -> None:
        registry = dict(self.registry)
        registry["producthunt"] = [
            {"command": "posts", "channel": "ai-agents", "topic": "agents"}
        ]
        rows = [
            {
                "name": "Recent Agent",
                "tagline": "AI agent harness",
                "date": "2026-08-16",
                "url": "https://www.producthunt.com/products/recent-agent",
            },
            {
                "name": "Old Agent",
                "tagline": "AI agent harness",
                "date": "2026-08-01",
                "url": "https://www.producthunt.com/products/old-agent",
            },
        ]
        with mock.patch.object(MODULE, "opencli", return_value=rows):
            selected, raw = MODULE.collect_opencli_public(
                registry,
                "producthunt",
                datetime(2026, 8, 15, tzinfo=timezone.utc),
                datetime(2026, 8, 17, tzinfo=timezone.utc),
            )
        self.assertEqual(raw, 2)
        self.assertEqual([row["title"] for row in selected], ["Recent Agent"])

    def test_lesswrong_rss_preserves_date_and_deduplicates_later(self) -> None:
        registry = dict(self.registry)
        registry["lesswrong"] = [
            {"channel": "frontpage", "url": "https://www.lesswrong.com/feed.xml?view=frontpage"}
        ]
        payload = b"""<?xml version='1.0'?>
        <rss><channel><item>
          <title>New LLM benchmark</title>
          <link>https://www.lesswrong.com/posts/example/new-llm-benchmark</link>
          <description>A reasoning model evaluation.</description>
          <pubDate>Sun, 16 Aug 2026 12:00:00 GMT</pubDate>
        </item></channel></rss>"""
        with mock.patch.object(MODULE, "http_bytes", return_value=payload):
            selected, raw = MODULE.collect_lesswrong(
                registry,
                datetime(2026, 8, 15, tzinfo=timezone.utc),
                datetime(2026, 8, 17, tzinfo=timezone.utc),
            )
        self.assertEqual(raw, 1)
        self.assertEqual(selected[0]["source"], "lesswrong")
        self.assertEqual(selected[0]["date"], "2026-08-16T12:00:00+00:00")

    def test_source_diagnostics_use_deduplicated_candidates(self) -> None:
        statuses = {"reddit": {"ok": True}}
        items = [
            {"source": "reddit", "channel": "a", "topic": "agents"},
            {"source": "reddit", "channel": "b", "topic": "systems"},
        ]
        MODULE.add_source_diagnostics(statuses, items, self.registry)
        self.assertEqual(statuses["reddit"]["channels_configured"], len({
            name for group in self.registry["reddit_subreddits"].values() for name in group
        }))
        self.assertEqual(statuses["reddit"]["deduplicated"], 2)
        self.assertEqual(statuses["reddit"]["channels_with_candidates"], 2)
        self.assertEqual(statuses["reddit"]["topics"]["agents"], 1)

    def test_fixed_channels_have_one_cadence_and_exclude_retired_sources(self) -> None:
        self.assertEqual(set(MODULE.TOPIC_ORDER), set(self.registry["topics"]))
        for key in ("twitter_accounts", "reddit_subreddits"):
            daily = {name.lower() for group in self.registry[key].values() for name in group}
            weekly = {name.lower() for group in self.registry["weekly"][key].values() for name in group}
            self.assertTrue(daily.isdisjoint(weekly))
            self.assertFalse({"openclaw", "askclaw", "openclawusecases", "ai_agents", "lmarena_ai"} & (daily | weekly))
        self.assertNotIn("openclaw", str(self.registry).lower())
        self.assertIn("codex", self.registry["weekly"]["reddit_subreddits"]["agents"])
        daily_reddit = {name for group in self.registry["reddit_subreddits"].values() for name in group}
        self.assertTrue({"ClaudeAI", "singularity", "AMD", "Semiconductors"} <= daily_reddit)
        self.assertTrue({"tecmint", "sysxplore"} <= set(self.registry["twitter_accounts"]["sysadmin"]))

    def test_sunday_additions_follow_shanghai_date_without_mutating_the_base(self) -> None:
        def commands(timestamp: str) -> tuple[list[list[str]], dict[str, object]]:
            calls = []
            registry = MODULE.scheduled_registry(self.registry, datetime.fromisoformat(timestamp))

            def read(args, **kwargs):
                calls.append(args)
                return []

            with mock.patch.object(MODULE, "opencli", side_effect=read), mock.patch.object(MODULE, "log_progress"):
                _, _, errors, _ = MODULE.collect_browser_sources(registry)
            self.assertFalse(errors)
            return calls, registry

        sat, _ = commands("2027-01-02T15:59:59+00:00")
        sun, reg = commands("2027-01-02T16:00:00+00:00")
        mon, _ = commands("2027-01-03T16:00:00+00:00")
        self.assertEqual(sat, mon)
        self.assertTrue(reg["_weekly_active"])
        self.assertEqual({cmd[0] for cmd in sat}, {"twitter", "reddit"})
        self.assertEqual({cmd[0] for cmd in sun}, {"twitter", "reddit", "zhihu", "bilibili"})
        self.assertFalse(any("codex" in cmd for cmd in sat))
        self.assertEqual(sum("codex" in cmd for cmd in sun), 1)
        self.assertTrue(any("n8n" in cmd for cmd in sat))

    def test_sunday_budget_is_shared_and_other_days_skip_entire_platforms(self) -> None:
        def make_doc(timestamp: str):
            registry = MODULE.scheduled_registry(self.registry, datetime.fromisoformat(timestamp))
            examples = [
                MODULE.candidate(
                    title=f"Case {i} measured vLLM latency {i}ms", summary="", date=timestamp,
                    url=f"https://example.org/{i}", source=site, channel=name, topic=topic,
                )
                for i, (site, name, topic) in enumerate([
                    ("reddit", "codex", "agents"), ("reddit", "chipdesign", "semiconductors"),
                    ("twitter", "crewAIInc", "workflows"), ("zhihu", "hot", "systems"),
                    ("reddit", "Vllm", "systems"),
                ])
            ]
            return {
                "candidates": MODULE.screen_candidates(examples, registry),
                "schedule": {"weekly_active": registry["_weekly_active"], "weekly_limit": 2},
            }
        daily = make_doc("2027-01-04T06:30:00+08:00")
        weekly = make_doc("2027-01-03T06:30:00+08:00")
        self.assertEqual([row["channel"] for row in daily["candidates"]], ["Vllm"])
        self.assertEqual(len(weekly["candidates"]), 5)
        picked = MODULE.select_brief(weekly)
        self.assertEqual(sum(row["cadence"] == "weekly" for row in picked), 2)
        self.assertIn("Vllm", [row["channel"] for row in picked])
        weekly["schedule"]["weekly_active"] = False
        self.assertEqual([item["channel"] for item in MODULE.select_brief(weekly)], ["Vllm"])

    def test_noise_rejection_and_technical_examples_across_feeds(self) -> None:
        daily = MODULE.scheduled_registry(self.registry, datetime.fromisoformat("2027-01-01T06:30:00+08:00"))

        def screen(text, channel="tecmint", url="https://example.org/topic", **extra):
            row = MODULE.row_to_generic_candidate(
                {"text": text, "name": "display name", "url": url, **extra},
                daily, "twitter", channel, "sysadmin",
            )
            return MODULE.screen_candidates([row] if row else [], daily)

        for text in (
            "tail -n +2 data.csv", "journalctl -u my.service", "sudo !!",
            "Linux 内核升级后网卡丢包的复盘", "systemd service failed after reboot",
        ):
            with self.subTest(text=text):
                result = screen(text)
                self.assertEqual(result[0]["topic"], "sysadmin")
                self.assertEqual(result[0]["signal"], "practice")
                self.assertEqual(result[0]["title"], text)
        for text in (
            "Linux scheduler tested on Open-Claw", "Using OpenClaw with Linux, tested 1ms latency",
            "vLLM latency for Moltbot", "Quota reset today, benchmarked Claude Code",
            "I hit 80% of my Codex quota", "Claude Code 额度重置后实测", "Linux benchmark giveaway",
            "Would you swap my Linux PC for an 8GB gaming machine? Deadlock",
            "AI agents market size forecast at 30% of spending", "Linux benchmark: join our newsletter", "A short link https://t.co/AB9GB",
            "Claude Code just doubled the quota",
        ):
            with self.subTest(text=text):
                self.assertFalse(screen(text))
        self.assertFalse(screen("Linux kernel patch", url="https://example.org/open%63law/post"))
        self.assertFalse(screen("Linux kernel patch", is_retweet=True))
        self.assertTrue(screen("Linux kernel patch"))
        self.assertTrue(screen("Linux kernel patch", channel="nixcraft"))
        self.assertTrue(screen("Linux cache hit regression", channel="nixcraft"))

    def test_market_supplement_needs_recent_date_and_known_probability(self) -> None:
        events = [
            {"id": day, "title": "GPU", "slug": f"gpu-{day}", "createdAt": f"2027-01-{day:02d}T09:00:00+08:00",
             "markets": [{"question": "GPU", "outcomes": ["Yes", "No"], "outcomePrices": ["0.42", "0.58"]}]}
            for day in (1, 8)
        ]
        start = datetime.fromisoformat("2027-01-07T10:00:00+08:00")
        end = datetime.fromisoformat("2027-01-10T10:00:00+08:00")
        registry = MODULE.scheduled_registry(self.registry, end)
        with mock.patch.object(MODULE, "http_json", return_value=events):
            rows, _ = MODULE.collect_polymarket(registry, start=start, end=end)
        self.assertEqual([row["url"] for row in rows], ["https://polymarket.com/event/gpu-8"])
        self.assertEqual(MODULE.screen_candidates(rows, registry)[0]["signal"], "market")
        self.assertFalse(MODULE.screen_candidates([{**rows[0], "metrics": {}}], registry))

    def test_reddit_body_and_weekly_blocking(self) -> None:
        rows = {"title": "Probe results", "selftext": "Two vLLM replicas failed health checks", "url": "/r/Vllm/abc"}
        item = MODULE.row_to_generic_candidate(rows, self.registry, "reddit", "Vllm", "systems")
        self.assertEqual(item["topic"], "systems")
        self.assertIn("health checks", item["summary"])
        self.assertEqual(MODULE.screen_candidates([item], self.registry)[0]["signal"], "practice")
        self.assertFalse(MODULE.screen_candidates([{**item, "channel": "codex"}], self.registry))
        self.assertFalse(MODULE.row_to_generic_candidate(
            {**rows, "selftext": rows["selftext"] + " OpenClaw"}, self.registry, "reddit", "Vllm", "systems",
        ))

    def test_community_evidence_survives_without_practice_keywords(self) -> None:
        registry = MODULE.scheduled_registry(self.registry, datetime.fromisoformat("2027-01-01T06:30:00+08:00"))
        items = []
        for source, channel, title in (
            ("hackernews", "top", "Claude silently made unrequested changes to a project"),
            ("reddit", "ClaudeAI", "Claude sends the titles of conversations to a third party"),
            ("reddit", "hardware", "AMD reportedly testing three RDNA configurations"),
            ("twitter", "LangChain", "Around half of our Claude Code spend never made it into a PR"),
        ):
            item = MODULE.row_to_generic_candidate(
                {"title": title, "url": f"https://example.org/{channel}"}, registry, source, channel,
            )
            self.assertIsNotNone(item)
            items.append(item)
        kept = MODULE.screen_candidates(items, registry)
        self.assertEqual([r["url"] for r in kept], [r["url"] for r in items])
        self.assertIn("discussion", {r["signal"] for r in kept})

    def test_supplements_do_not_displace_core_or_discard_matching_headlines(self) -> None:
        core = ["models", "agents", "systems", "semiconductors"]
        self.assertEqual(MODULE.TOPIC_ORDER[:4], core)
        doc = {
            "window": {"start": "2027-01-01T00:00:00Z", "end": "2027-01-04T00:00:00Z"},
            "sources": {},
            "candidates": [
                {"title": f"Model comparison {i}", "source": "twitter", "channel": "bench",
                 "topic": "models", "url": f"https://example.org/{i}"} for i in range(13)
            ],
        }
        other = {**doc["candidates"][0], "source": "reddit", "channel": "ml", "url": "https://example.org/other"}
        doc["candidates"].append(other)
        base = MODULE.select_brief(doc)
        self.assertEqual(len(base), 12)
        self.assertIn(other, base)
        self.assertIn(doc["candidates"][0], base)
        self.assertNotIn("Linux 与系统管理", MODULE.render_markdown(doc, 12))
        doc["candidates"].extend(
            {**other, "topic": topic, "url": f"https://example.org/{topic}"}
            for topic in ("sysadmin", "workflows")
        )
        self.assertEqual(MODULE.select_brief(doc)[:12], base)
        self.assertEqual(len(MODULE.select_brief(doc)), 14)

    def test_preview_is_per_topic_and_preserves_failure_reporting(self) -> None:
        candidates = [
            {
                "topic": topic, "signal": "practice", "source": "reddit", "channel": f"{topic}-{i % 2}",
                "title": f"{topic} failure {i}", "url": f"https://example.org/{topic}/{i}",
            }
            for topic in MODULE.TOPIC_ORDER for i in range(5)
        ]
        doc = {
            "window": {"start": "2027-01-01T00:00:00Z", "end": "2027-01-04T00:00:00Z"},
            "sources": {"reddit": {"ok": True, "warning": "channel timeout"}, "twitter": {"ok": False, "error": "offline"}},
            "candidates": [*candidates, {**candidates[0], "url": "https://example.org/copy"}],
        }
        picked = MODULE.select_brief(doc)
        self.assertEqual(len(picked), len(candidates) + 1)
        self.assertEqual(len({item["url"] for item in picked}), len(picked))
        self.assertEqual(set(MODULE.TOPIC_ORDER), {item["topic"] for item in picked})
        md = MODULE.render_markdown(doc, 1)
        self.assertIn("channel timeout", md)
        self.assertIn("offline", md)
        self.assertEqual(md.count("### "), len(MODULE.TOPIC_ORDER))
        self.assertIn("Linux 与系统管理", md)
        doc["candidates"] = [{**row, "channel": "shared"} for row in candidates]
        self.assertEqual(len(MODULE.select_brief(doc)), len(candidates))

    def test_explicit_proxy_is_process_scoped_and_enables_node_fetch(self) -> None:
        with (
            mock.patch.dict(MODULE.os.environ, {"NODE_OPTIONS": "--trace-warnings"}, clear=True),
            mock.patch.object(MODULE.urllib.request, "install_opener") as install_opener,
        ):
            MODULE.configure_proxy(
                "http://127.0.0.1:8080",
                "http://127.0.0.1:8080",
                "internal.example",
            )
            self.assertEqual(MODULE.os.environ["HTTP_PROXY"], "http://127.0.0.1:8080")
            self.assertEqual(MODULE.os.environ["HTTPS_PROXY"], "http://127.0.0.1:8080")
            self.assertEqual(
                MODULE.os.environ["NO_PROXY"],
                "localhost,127.0.0.1,::1,internal.example",
            )
            self.assertIn("--trace-warnings", MODULE.os.environ["NODE_OPTIONS"])
            self.assertIn("--use-env-proxy", MODULE.os.environ["NODE_OPTIONS"])
            self.assertEqual(MODULE.os.environ["NODE_NO_WARNINGS"], "1")
            install_opener.assert_called_once()

    def test_disconnected_legacy_extension_does_not_skip_working_sources(self) -> None:
        args = SimpleNamespace(
            channels=MODULE.CHANNELS_PATH, hours=72, max_seconds=60, skip_browser=False,
        )
        browser_result = (
            {"twitter": [], "zhihu": [], "bilibili": []},
            {source: (1, 0) for source in ("twitter", "zhihu", "bilibili")},
            {"reddit": "AUTH_REQUIRED"},
            {},
        )
        public_collectors = (
            "collect_bluesky", "collect_hackernews", "collect_v2ex",
            "collect_opencli_public", "collect_lesswrong", "collect_polymarket",
        )
        with (
            mock.patch.multiple(MODULE, **{name: mock.DEFAULT for name in public_collectors}) as public,
            mock.patch.object(MODULE, "collect_browser_sources", return_value=browser_result) as browser,
            mock.patch.object(
                MODULE.subprocess, "run",
                return_value=MODULE.subprocess.CompletedProcess(
                    ["opencli", "daemon", "status"], 0,
                    stdout="Daemon: running\nExtension: disconnected\n",
                ),
            ),
        ):
            for collector in public.values():
                collector.return_value = ([], 0)
            document = MODULE.collect_document(args)
        browser.assert_called_once()
        self.assertTrue(document["sources"]["twitter"]["ok"])
        self.assertFalse(document["sources"]["reddit"]["ok"])
        self.assertEqual(document["sources"]["reddit"]["error"], "AUTH_REQUIRED")
        expected = {
            "twitter", "reddit", "zhihu", "bilibili", "hackernews", "bluesky",
            "v2ex", "lobsters", "lesswrong", "producthunt", "polymarket",
        }
        self.assertEqual(set(document["sources"]), expected - set(document["schedule"]["skipped_sources"]))

    def test_shared_browser_commands_do_not_overlap(self) -> None:
        registry = dict(self.registry)
        registry["twitter_accounts"] = {"models": ["karpathy"]}
        registry["reddit_subreddits"] = {"models": ["LocalLLaMA"]}
        for key in ("zhihu", "bilibili"):
            registry[key] = registry[key][:1]
        lock = threading.Lock()
        active = 0
        maximum = 0

        def fake_opencli(*_args: object, **_kwargs: object) -> list[dict[str, object]]:
            nonlocal active, maximum
            with lock:
                active += 1
                maximum = max(maximum, active)
            time.sleep(0.01)
            with lock:
                active -= 1
            return []

        with mock.patch.object(MODULE, "opencli", side_effect=fake_opencli):
            MODULE.collect_browser_sources(registry)
        self.assertEqual(maximum, 1)


if __name__ == "__main__":
    unittest.main()
