from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "openclaw-skills/my-knowledge-wiki/scripts/knowledge_query.py"
SPEC = importlib.util.spec_from_file_location("knowledge_query_skill", SCRIPT)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"cannot load {SCRIPT}")
KNOWLEDGE_QUERY = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = KNOWLEDGE_QUERY
SPEC.loader.exec_module(KNOWLEDGE_QUERY)


class RecordingHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        self.server.events.append((self.path, self.headers, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
        body = json.dumps(self.server.reply).encode()
        self.send_response(self.server.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class KnowledgeQuerySkillTests(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), RecordingHandler)
        self.server.events = []
        self.server.reply = {"jsonrpc": "2.0", "id": 1, "result": {
            "structuredContent": {"request_id": "test", "warnings": ["retained"]}}}
        self.server.status = 200
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.client = KNOWLEDGE_QUERY.WikiMCP(2, port=self.server.server_port)

    def test_all_commands_issue_one_mcp_call_without_backend_credentials(self):
        cases = [
            (["query", "推导"], {"question": "推导", "retrieval_mode": "graph_hybrid", "max_citations": 8}),
            (["retrieve", "DDPM"], {"query": "DDPM", "mode": "hybrid", "limit": 10, "sections_per_article": 3}),
            (["search", "DDPM", "--mode", "keyword"], {"query": "DDPM", "mode": "keyword", "limit": 10}),
            (["learning", "DDPM"], {"concept": "DDPM", "node_limit": 40}),
            (["ontology", "--domain-id", "math", "--full"], {"domain_id": "math", "node_limit": 100, "full": True}),
            (["article", "article-1"], {"article_id": "article-1"}),
            (["binding", "article-1"], {"article_id": "article-1"}),
            (["graph", "article-1", "--no-sources"], {"article_id": "article-1", "include_sources": False}),
        ]
        with patch.dict(KNOWLEDGE_QUERY.os.environ, {"MY_KNOWLEDGE_WIKI_API_KEY": "unused",
                        "MY_KNOWLEDGE_WIKI_API_URL": "https://example.invalid"}):
            for argv, expected in cases:
                with self.subTest(argv=argv):
                    out = KNOWLEDGE_QUERY.execute(KNOWLEDGE_QUERY.build_parser().parse_args(argv), self.client)
                    self.assertEqual(out, self.server.reply["result"]["structuredContent"])
                    path, headers, body = self.server.events[-1]
                    self.assertEqual(path, "/mcp")
                    self.assertIsNone(headers.get("Authorization"))
                    self.assertEqual(body["method"], "tools/call")
                    self.assertEqual(body["params"], {"name": "wiki_" + argv[0], "arguments": expected})
        self.assertEqual(len(self.server.events), len(cases))

    def test_cli_enforces_api_limits_and_waits_for_generation(self):
        parser = KNOWLEDGE_QUERY.build_parser()
        self.assertGreater(parser.parse_args(["query", "DDPM"]).timeout, 100)
        for argv in (
            ["query", "DDPM", "--retrieval-mode", "keyword"],
            ["query", "DDPM", "--max-citations", "13"],
            ["search", "DDPM", "--limit", "51"],
            ["retrieve", "DDPM", "--limit", "21"],
            ["retrieve", "DDPM", "--sections-per-article", "9"],
            ["retrieve", "x" * 513],
        ):
            with self.subTest(argv=argv), patch("sys.stderr"), self.assertRaises(SystemExit):
                parser.parse_args(argv)
        self.assertFalse(self.server.events)

    def test_transport_and_tool_failures_never_fall_back_to_rest(self):
        for code, reply in [
            (502, {"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "message": "backend unavailable"}}),
            (200, {"jsonrpc": "2.0", "id": 1, "result": {"isError": True}}),
            (200, {"jsonrpc": "2.0", "id": 2, "result": {"structuredContent": {}}}),
            (200, {"jsonrpc": "2.0", "id": 1, "result": {"content": []}}),
            (302, {"jsonrpc": "2.0", "id": 1, "result": {"structuredContent": {}}}),
        ]:
            self.server.reply = reply
            self.server.status = code
            with self.assertRaises(KNOWLEDGE_QUERY.QueryError):
                self.client.call("wiki_search", {"query": "test"})
        self.assertEqual([event[0] for event in self.server.events], ["/mcp"] * 5)

    def test_ssh_uses_loopback_and_pinned_host_without_sourcing_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile = Path(tmp) / "server.env"
            profile.write_text("SERVER_HOST=reader@example.invalid\nOTHER=$(false)\n")
            cmd = KNOWLEDGE_QUERY.ssh_command(profile, 8080)
            self.assertEqual(cmd[-4:], ["-W", "127.0.0.1:8080", "--", "reader@example.invalid"])
            self.assertIn("StrictHostKeyChecking=yes", cmd)
            self.assertIn("BatchMode=yes", cmd)
            profile.write_text("SERVER_HOST='-oHostName=other'\n")
            with self.assertRaises(KNOWLEDGE_QUERY.QueryError):
                KNOWLEDGE_QUERY.ssh_command(profile, 8080)
            profile.unlink()
            with self.assertRaises(KNOWLEDGE_QUERY.QueryError):
                KNOWLEDGE_QUERY.WikiMCP(1, port=self.server.server_port, profile=profile).call("wiki_ontology", {})
            self.assertFalse(self.server.events)


if __name__ == "__main__":
    unittest.main()
