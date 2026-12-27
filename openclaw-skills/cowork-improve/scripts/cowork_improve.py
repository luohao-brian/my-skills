"""Authenticated client of Cowork's public project operations."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

REPO = "luohao-brian/my-cowork"
OPERATIONS = ("benchmark", "explore", "verify", "fix", "resolve")


def require(ok, msg):
    if not ok:
        raise RuntimeError(msg)


def gh(path, payload=None, session=None):
    env = dict(os.environ, GH_PROMPT_DISABLED="1")
    if session:
        env["COWORK_SESSION_ID"] = session
    adapter = shutil.which("cowork-gh")
    require(adapter or not session, "Session access unavailable")
    cmd = [adapter or "gh", "api", "--hostname", "github.com", path]
    if payload is not None:
        cmd.extend(["--method", "POST", "--input", "-"])
    result = subprocess.run(cmd, input=json.dumps(payload).encode() if payload else b"", env=env,
                            capture_output=True, timeout=60)
    require(result.returncode == 0, "GitHub access denied or unavailable")
    return json.loads(result.stdout or b"{}")


def run(command, *, issue=None, request="", task="", benchmark="tb2", expect="", session=None, failed=False,
        causal=False):
    def call(path, data=None):
        return gh("repos/" + REPO + "/" + path, data, session)
    actor = gh("user", session=session)
    login = actor.get("login", "")
    require(actor.get("type") == "User" and re.fullmatch("[a-zA-Z0-9-]{1,39}", login), "Personal login required")
    perm = call(f"collaborators/{login}/permission")
    require(perm["user"]["id"] == actor["id"] and perm["permission"] in ("admin", "maintain", "write"),
            "Cowork write collaborator required")
    result = dict(actor=login, repository=REPO, operation=command)
    require(not causal or failed and benchmark != "explore", "Use --causal with resolve --failed on a benchmark")
    if failed:
        require(command == "resolve" and issue is None and not request and not expect
                and re.fullmatch("[a-z][a-z0-9-]{0,47}", benchmark)
                and (not task or re.fullmatch("[A-Za-z0-9][A-Za-z0-9_.-]{0,84}", task)),
                "Choose one historical failure or use automatic selection")
        task = task or "@failed"
        if causal:
            expect = "reward-0-1-1"
            result["acceptance"] = expect
    else:
        require(not task or command == "benchmark" and task != "@failed", "Unexpected task selector")
    if command == "check":
        return result
    require(issue is None or type(issue) is int and 0 < issue < 10**10, "Invalid Issue")
    if issue:
        item = call(f"issues/{issue}")
        require(item["number"] == issue and "pull_request" not in item, "Issue required")
        result.update(issue=issue, url=item["html_url"], title=item["title"], state=item["state"])
        if command == "status":
            history = call(f"issues/{issue}/comments?per_page=100")
            result.update(comments=[dict(url=r["html_url"], author=r["user"]["login"],
                                         text=re.sub(r"<!--.*?-->", "", r["body"], flags=re.S).strip()[:4096])
                                    for r in history[-4:] if "```json" not in r["body"]])
            return result
        require(item["state"] == "open" and not item["locked"], "Open Issue required")
    require(command in OPERATIONS, "Choose an operation")
    if command in ("benchmark", "explore"):
        require(not issue and ((command == "benchmark" and task) or
                (command == "explore" and request.strip() and expect.strip())), "Supply task or observable outcome")
    elif not failed:
        require(issue or len(request.strip()) >= 5, "Issue or report required")
    require(len(request) <= 1800 and len(expect) <= 2048 and
            not re.search(r"(?i)gh[pousr]_|github_pat_|bearer\s|(?:api.key|password|secret)\s*[:=]", request+expect),
            "Use a short, non-sensitive report")
    inputs = dict(operation=command, issue=str(issue or ""), request=request, benchmark=benchmark, task=task, expect=expect)
    reply = call("actions/workflows/cowork-improve.yml/dispatches", dict(ref="main", inputs=inputs, return_run_details=True))
    return dict(result, submitted=True, request_url=reply.get("html_url") or
                f"https://github.com/{REPO}/actions/workflows/cowork-improve.yml")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("check", "status", *OPERATIONS))
    parser.add_argument("--issue", type=int)
    parser.add_argument("--failed", action="store_true", help="Resolve one previously observed paired failure")
    parser.add_argument("--causal", action="store_true", help="Require direct cause and official scores 0, 1, 1")
    parser.add_argument("--session")
    for key in ("request", "task", "benchmark", "expect"):
        parser.add_argument("--" + key, default="tb2" if key == "benchmark" else "")
    try:
        print(json.dumps(run(**vars(parser.parse_args())), ensure_ascii=False))
    except RuntimeError as error:
        sys.exit(str(error))
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        sys.exit("Cannot confirm project response. Check status before retrying.")


if __name__ == "__main__":
    main()
