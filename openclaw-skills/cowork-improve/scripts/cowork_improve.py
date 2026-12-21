"""GitHub-only relay. This client cannot approve cases or supply model instructions."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys

REPO = "luohao-brian/my-cowork"
PREFIX = "Cowork Improve v1\n\n```json\n"
GATEWAY = Path("/root/.codex-claw-admin")
MANAGED = sys.platform == "linux" and os.geteuid() == 0 and GATEWAY.is_dir()


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def github_env():
    env = dict(os.environ, GH_PROMPT_DISABLED="1")
    if MANAGED:
        env.pop("GITHUB_PERSONAL_ACCESS_TOKEN", None)
        # Explicit isolation always wins, including an intentionally empty GH_CONFIG_DIR.
        explicit = [env[k] for k in ("GH_CONFIG_DIR", "GH_TOKEN", "GITHUB_TOKEN") if k in env]
        require(all(v.strip() for v in explicit), "Empty GitHub login override")
        if not explicit:
            config = GATEWAY / "env"
            require(config.is_file() and not config.is_symlink() and config.stat().st_uid == 0
                    and not config.stat().st_mode & 0o077, "Insecure managed GitHub configuration")
            values = [shlex.split(line.partition("=")[2]) for line in config.read_text().splitlines()
                      if line.startswith("export GITHUB_PERSONAL_ACCESS_TOKEN=")]
            require(len(values) == 1 and len(values[0]) == 1 and values[0][0], "Missing managed GitHub login")
            env["GH_TOKEN"] = values[0][0]
    return env


def gh(path, body=None):
    cmd = ["/usr/bin/gh" if MANAGED else "gh", "api", "--hostname", "github.com",
           "user" if path == "@me" else f"repos/{REPO}/{path}"]
    if body is not None:
        cmd.extend(["--method", "POST", "--input", "-"])
    p = subprocess.run(cmd, input=json.dumps(body).encode() if body else b"", capture_output=True,
                       timeout=35, env=github_env())
    require(p.returncode == 0, "GitHub request failed. Check gh login and repository permission.")
    return json.loads(p.stdout)


def permitted(user):
    login = user["login"]
    require(user.get("type") == "User" and re.fullmatch("[a-zA-Z0-9-]{1,39}", login), "human actor required")
    current = gh(f"collaborators/{login}/permission")
    require(current["user"]["id"] == user["id"] and current["permission"] in ("admin", "write", "maintain"),
            "Cowork write collaborator required")
    return login


def runs(branch, sha=None):
    query = "actions/workflows/harness-ci.yml/runs?event=push&per_page=10&branch=" + branch
    if sha:
        require(re.fullmatch(r"[0-9a-f]{40}", sha), "Invalid merge SHA")
        query += "&head_sha=" + sha
    records = gh(query)["workflow_runs"]
    return [{k: r[k] for k in ("id", "run_attempt", "head_sha", "status", "conclusion", "html_url")}
            for r in records if r["head_branch"] == branch and (not sha or r["head_sha"] == sha)
            and r["repository"]["full_name"] == REPO and r["head_repository"]["full_name"] == REPO
            and r["event"] == "push" and r["path"] == ".github/workflows/harness-ci.yml"]


def run(command, issue=None, approval=None, session=None):
    # A server login alone must not authorize requests from other chats.
    if MANAGED:
        hook = GATEWAY / "lib/host/cowork_feishu.py"
        active = os.getenv("HERMES_SESSION_ID") or session
        require(active and (not session or session == active) and hook.is_file()
                and subprocess.run([sys.executable, "-IB", hook, active], capture_output=True, timeout=10).returncode == 0,
                "Current authorized Feishu DM required")
    me = gh("@me")
    actor = permitted(me)
    if command == "check":
        return {"repository": REPO, "login": actor, "allowed": True}
    require(type(issue) is int and issue > 0, "positive --issue required")
    item = gh(f"issues/{issue}")
    require(item["number"] == issue and "pull_request" not in item, "unexpected issue")
    result = dict(issue=issue, title=item["title"], url=item["html_url"], state=item["state"], login=actor)
    if command == "status" and approval is None:
        return result
    require(type(approval) is int and approval > 0, "positive --approval required")
    reply = gh(f"issues/comments/{approval}")
    require(reply["id"] == approval and reply["issue_url"] == f"https://api.github.com/repos/{REPO}/issues/{issue}"
            and reply["updated_at"] == reply["created_at"], "approval changed or belongs to a different issue")
    approver = permitted(reply["user"])
    body = reply["body"]
    require(body.startswith(PREFIX) and body.endswith("\n```"), "invalid approval")
    doc = json.loads(body[len(PREFIX):-4])
    require(doc["version"] == 1 and doc["issue"] == issue and doc["mode"] in ("compare", "fix", "resolve"), "bad approval")
    require(me["id"] == reply["user"]["id"], "dispatch requires the approving GitHub identity")
    key = hashlib.sha256(body.encode()).hexdigest()[:16]
    branch = f"fix/issue-{issue}-hb-{approval}-{key}"
    result.update(approval=approval, approver=approver, mode=doc["mode"], branch=branch,
                  runs=runs(branch))
    if command == "status" or result["runs"]:
        replies = gh(f"issues/{issue}/comments?per_page=100")
        marker = f"<!-- harbor-improve:{approval} -->"
        result["reports"] = [c["html_url"] for c in replies if c["body"].startswith(marker)
                             and c["user"]["id"] == me["id"]]
        prs = gh("pulls?state=all&base=main&head=luohao-brian:" + branch)
        result["pulls"] = [{k: p[k] for k in ("number", "html_url", "state", "merged_at", "merge_commit_sha")}
                           for p in prs if p["head"]["ref"] == branch and p["head"]["repo"]
                           and p["head"]["repo"]["full_name"] == REPO
                           and (p.get("body") or "").startswith(f"<!-- harbor-pr:{approval} -->")]
        # GitHub also returns a temporary test merge for open PRs.
        for pr in result["pulls"]:
            if not pr["merged_at"]:
                pr["merge_commit_sha"] = None
        merged = [p["merge_commit_sha"] for p in result["pulls"] if p["merged_at"]]
        require(len(merged) <= 1, "Ambiguous merged PR")
        result["main_runs"] = runs("main", merged[0]) if merged else []
        return result
    require(command == "dispatch", "unknown command")
    live = json.dumps([issue, item["title"], item["body"]], separators=(",", ":"), ensure_ascii=False)
    require(item["state"] == "open" and not item["locked"] and hashlib.sha256(live.encode()).hexdigest()
            == doc["issue_hash"] and gh("commits/main")["sha"] == doc["base"], "approval expired")
    refs = gh("git/matching-refs/heads/" + branch)
    if not any(r["ref"] == "refs/heads/" + branch for r in refs):
        row = gh("git/refs", {"ref": "refs/heads/" + branch, "sha": doc["base"]})
        require(row["object"]["sha"] == doc["base"], "ref mismatch")
        result["created"] = True
    else:
        result["created"] = False
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=("check", "dispatch", "status"))
    p.add_argument("--issue", type=int)
    p.add_argument("--approval", type=int)
    p.add_argument("--session", help="Current Hermes session ID on a managed Feishu gateway")
    args = p.parse_args()
    try:
        print(json.dumps(run(**vars(args))))
    except (RuntimeError, OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
        sys.exit(str(exc) if isinstance(exc, RuntimeError) else "Cannot verify GitHub identity or request")


if __name__ == "__main__":
    main()
