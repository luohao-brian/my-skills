#!/usr/bin/env python3
"""Call the private My Knowledge Wiki MCP server over loopback or SSH."""

from __future__ import annotations

import argparse
import http.client
import json
import math
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import sys
from typing import Any


class QueryError(RuntimeError):
    """A configuration or MCP failure safe to show without credentials."""


def ssh_command(profile: Path, port: int) -> list[str]:
    # Only read the two SSH fields. Never source a shell file or run a remote command.
    fields = {}
    for line in profile.read_text(encoding="utf-8").splitlines():
        name, _, raw = line.partition("=")
        if name in ("SERVER_HOST", "SERVER_SSH_KEY"):
            values = shlex.split(raw)
            if len(values) != 1:
                raise QueryError("invalid MCP SSH profile")
            fields[name] = values[0]
    host = fields.get("SERVER_HOST", "")
    if not re.fullmatch(r"(?:[a-zA-Z0-9_][a-zA-Z0-9_.-]*@)?[a-zA-Z0-9][a-zA-Z0-9.-]*", host):
        raise QueryError("invalid MCP SSH host")
    cmd = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
           "-o", "ForwardAgent=no", "-o", "ConnectTimeout=8"]
    if fields.get("SERVER_SSH_KEY"):
        key = Path(fields["SERVER_SSH_KEY"]).expanduser()
        if not key.is_absolute() or not key.is_file():
            raise QueryError("MCP SSH identity unavailable")
        cmd.extend(["-i", str(key), "-o", "IdentitiesOnly=yes"])
    return [*cmd, "-W", f"127.0.0.1:{port}", "--", host]


class WikiMCP:
    """One stateless tools/call request. No public URL, redirects or REST fallback."""

    def __init__(self, timeout: float, port: int = 8080, profile: Path | None = None):
        self.timeout, self.port, self.profile = timeout, port, profile

    def call(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        message = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": name, "arguments": args}}
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=self.timeout)
        tunnel = None
        try:
            if self.profile is not None:
                cmd = ssh_command(self.profile, self.port)
                connection.sock, child = socket.socketpair()
                with child:
                    connection.sock.settimeout(self.timeout)
                    tunnel = subprocess.Popen(cmd, stdin=child, stdout=child, stderr=subprocess.DEVNULL)
            connection.request("POST", "/mcp", json.dumps(message, ensure_ascii=False).encode(), {
                "Content-Type": "application/json", "Accept": "application/json",
                "MCP-Protocol-Version": "2026-07-28", "Connection": "close",
            })
            response = connection.getresponse()
            raw = response.read()
        except (OSError, http.client.HTTPException) as exc:
            raise QueryError(f"MCP transport failed ({type(exc).__name__})") from None
        finally:
            connection.close()
            if tunnel is not None:
                try:
                    tunnel.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    tunnel.kill()
                    tunnel.wait()
        try:
            reply = json.loads(raw)
        except (ValueError, UnicodeError):
            raise QueryError(f"MCP HTTP {response.status}: expected JSON-RPC") from None
        if not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0":
            raise QueryError("invalid MCP response")
        error = reply.get("error")
        if isinstance(error, dict):
            raise QueryError(f"MCP HTTP {response.status} ({error.get('code')}): {str(error.get('message', ''))[:300]}")
        result = reply.get("result")
        if response.status != 200 or reply.get("id") != 1 or not isinstance(result, dict) or result.get("isError"):
            raise QueryError(f"MCP {name} failed (HTTP {response.status})")
        data = result.get("structuredContent")
        if not isinstance(data, dict):
            raise QueryError("MCP response missing structuredContent")
        return data


def positive_int(minimum: int, maximum: int):
    def parse(value: str) -> int:
        number = int(value)
        if number < minimum or number > maximum:
            raise argparse.ArgumentTypeError(f"must be between {minimum} and {maximum}")
        return number
    return parse


def query_text(value: str) -> str:
    if not 1 <= len(value.strip()) <= 512:
        raise argparse.ArgumentTypeError("must contain 1 to 512 characters")
    return value.strip()


def add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--timeout", type=float, default=110.0, help="request timeout in seconds")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Query My Knowledge Wiki through private MCP tools")
    subparsers = parser.add_subparsers(dest="command", required=True)

    query = subparsers.add_parser("query", help="answer a question with source citations")
    query.add_argument("question", type=query_text)
    query.add_argument("--retrieval-mode", choices=("hybrid", "graph_hybrid"), default="graph_hybrid")
    query.add_argument("--max-citations", type=positive_int(1, 12), default=8)
    add_common(query)

    for name, help_text in (("retrieve", "return full matching sections"), ("search", "return matching articles and excerpts")):
        command = subparsers.add_parser(name, help=help_text)
        command.add_argument("text", type=query_text)
        command.add_argument("--mode", choices=("keyword", "semantic", "vector", "hybrid"), default="hybrid")
        command.add_argument("--limit", type=positive_int(1, 20 if name == "retrieve" else 50), default=10)
        if name == "retrieve":
            command.add_argument("--sections-per-article", type=positive_int(1, 8), default=3)
        add_common(command)

    learning = subparsers.add_parser("learning", help="return one concept's cross-domain knowledge structure and articles")
    learning.add_argument("concept")
    learning.add_argument("--node-limit", type=positive_int(1, 100), default=40)
    add_common(learning)

    ontology = subparsers.add_parser("ontology", help="read the canonical ontology graph")
    ontology.add_argument("--domain-id", default="")
    ontology.add_argument("--node-limit", type=positive_int(1, 100), default=100)
    ontology.add_argument("--full", action="store_true", help="request the complete selected domain view")
    add_common(ontology)

    article = subparsers.add_parser("article", help="read one indexed article")
    article.add_argument("article_id")
    add_common(article)

    binding = subparsers.add_parser("binding", help="read one article's Ontology bindings and Leaf evidence")
    binding.add_argument("article_id")
    add_common(binding)

    graph = subparsers.add_parser("graph", help="read one article's evidence graph")
    graph.add_argument("article_id")
    graph.add_argument("--no-sources", action="store_true", help="omit relationship source Leaves")
    add_common(graph)
    return parser


def execute(args: argparse.Namespace, client: WikiMCP) -> dict[str, Any]:
    fields = vars(args).copy()
    command = fields.pop("command")
    fields.pop("timeout")
    if command in {"search", "retrieve"}:
        fields["query"] = fields.pop("text")
    if command == "graph":
        fields["include_sources"] = not fields.pop("no_sources")
    if command == "ontology" and not fields["domain_id"]:
        del fields["domain_id"]
    return client.call("wiki_" + command, fields)


def main() -> int:
    args = build_parser().parse_args()
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        raise QueryError("timeout must be positive and finite")
    profile = Path.home() / ".config/my-knowledge-wiki/server.env"
    # A broken link must fail instead of silently selecting a different knowledge base.
    client = WikiMCP(args.timeout, profile=profile if os.path.lexists(profile) else None)
    result = execute(args, client)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, QueryError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
