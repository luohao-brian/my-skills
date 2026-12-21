"""Submit a bounded, authenticated request. Harbor generates and verifies the Case."""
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


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def new_request(me, request, title, number):
    request = (request or "").strip()
    if not title:
        title = next((s.strip() for s in request.splitlines() if len(s.strip()) >= 4), "修复 Cowork 产品问题")
        title = re.sub(r"https?://\S+|[#@]", "", title)[:80]
    title = title.strip()
    require(5 <= len(request) <= 1800 and 4 <= len(title) <= 120 and not re.search(r"[\r\n#@]|https?://", title)
            and not re.search(r"```|<!--|[\x00-\x08\x0b-\x1f]|gh[pousr]_|github_pat_|sk-[A-Za-z0-9]{12}|"
                              r"(?i:bearer\s+\S+|(?:password|token|api[_-]?key)\s*[:=])", title + request),
            "Provide a short plain-text description without credentials or embedded markup")
    key = fingerprint([REPO, me["id"], number, request])
    marker = f"<!-- cowork-request:{key} -->"
    if number is None:
        page = gh(f"issues?state=all&creator={me['login']}&sort=created&direction=desc&per_page=100")
        matches = [x for x in page if "pull_request" not in x and x["user"]["id"] == me["id"]
                   and (x["body"] or "").startswith(marker)]
        require(len(matches) <= 1, "Ambiguous request")
        item = matches[0] if matches else gh("issues", dict(title=title, body=marker + "\n\n" + request))
        require(item["user"]["id"] == me["id"] and item["body"] == marker + "\n\n" + request,
                "Created issue content changed")
        number = item["number"]
        title = item["title"]
    case = dict(id="request-" + key[:16], kind="request", title=title, description=request)
    require(len(json.dumps(case, ensure_ascii=False).encode()) <= 12000, "Request too large")
    return number, case


def find_record(issue, me, case=None, mode=None, base=None):
    replies = gh(f"issues/{issue}/comments?per_page=100")
    require(len(replies) < 100, "Cannot determine latest request safely")
    for c in reversed(replies):
        body = c["body"]
        if c["user"]["id"] != me["id"] or not body.startswith(PREFIX) or not body.endswith("\n```"):
            continue
        doc = json.loads(body[len(PREFIX):-4])
        if mode and (doc.get("mode") == "verify") != (mode == "verify"):
            continue
        if case is None:
            return c["id"]
        if doc.get("mode") == mode and doc.get("base") == base and doc.get("case", {}).get("id") == case["id"]:
            require((doc["case"].get("kind") == "request"
                    and doc["case"].get("description") == case["description"]), "Request changed")
            return c["id"]


def benchmark_binding(item, label):
    body = item.get("body") or ""
    match = re.match(r"^<!-- harbor-benchmark:([0-9a-f]{64}) -->\n", body)
    require(match and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,84}", label or "")
            and f"- 批次 `{label}`，试次 " in body, "Benchmark label and Issue evidence must match")
    extra = "terminal-foreground" if "\n附加独立回归 `terminal-foreground`。" in body else None
    return dict(label=label, evidence=match[1], regression=extra)


def run(command, issue=None, approval=None, session=None, request=None, title=None, benchmark_label=None):
    # A server login alone must not authorize requests from other chats.
    if MANAGED:
        hook = GATEWAY / "lib/host/cowork_feishu.py"
        active = os.getenv("HERMES_SESSION_ID") or session
        require(active and (not session or session == active) and hook.is_file()
                and subprocess.run([sys.executable, "-IB", hook, active], capture_output=True, timeout=10).returncode == 0,
                "Current authorized Feishu DM required")
    me = gh("@me")
    actor = permitted(me)
    require(benchmark_label is None or (command in ("verify", "fix", "submit") and issue is not None),
            "Benchmark replay requires an existing Issue and an explicit action")
    if command == "check":
        return {"repository": REPO, "login": actor, "allowed": True}
    mode = {"submit": "resolve", "verify": "verify", "fix": "fix"}.get(command)
    if mode:
        require(approval is None and ((mode == "resolve" and issue is None) or type(issue) is int and issue > 0),
                "verify and fix require an existing Issue, submit accepts an optional Issue")
        issue, case = new_request(me, request, title, issue)
    require(type(issue) is int and issue > 0, "positive --issue required")
    item = gh(f"issues/{issue}")
    require(item["number"] == issue and "pull_request" not in item, "unexpected issue")
    result = dict(issue=issue, title=item["title"], url=item["html_url"], state=item["state"], login=actor)
    body_text = item.get("body") or ""
    if body_text.startswith("<!-- harbor-benchmark:"):
        labels = re.findall(r"(?m)^- 批次 `([a-zA-Z0-9][a-zA-Z0-9._-]{0,84})`，试次 `[a-zA-Z0-9._-]+`。?$", body_text)
        require(len(labels) == 1, "Missing or ambiguous benchmark label")
        result["benchmark"] = benchmark_binding(item, labels[0])
    if mode:
        require(benchmark_label == (result.get("benchmark") or {}).get("label"),
                "Supply the matching --benchmark-label for benchmark Issues")
        if "benchmark" in result:
            case["benchmark"] = result["benchmark"]
            case["id"] = "bench-" + fingerprint(case)[:16]
        base = gh("commits/main")["sha"]
        approval = find_record(issue, me, case, mode, base)
        if not approval:
            require(item["state"] == "open" and not item["locked"], "Open issue required")
            doc = dict(case=case, issue=issue, mode=mode, version=1, base=base,
                       issue_hash=fingerprint([issue, item["title"], item["body"]]))
            body = PREFIX + json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n```"
            saved = gh(f"issues/{issue}/comments", {"body": body})
            require(saved["body"] == body and saved["user"]["id"] == me["id"], "Request readback mismatch")
            approval = saved["id"]
        else:
            require(mode == "verify" or approval == find_record(issue, me, mode=mode),
                    "A newer request supersedes this one")
        command = "dispatch"
    elif command == "status" and approval is None:
        approval = find_record(issue, me)
        if not approval:
            return result
    require(type(approval) is int and approval > 0, "positive --approval required")
    reply = gh(f"issues/comments/{approval}")
    require(reply["id"] == approval and reply["issue_url"] == f"https://api.github.com/repos/{REPO}/issues/{issue}"
            and reply["updated_at"] == reply["created_at"], "approval changed or belongs to a different issue")
    approver = permitted(reply["user"])
    body = reply["body"]
    require(body.startswith(PREFIX) and body.endswith("\n```"), "invalid approval")
    doc = json.loads(body[len(PREFIX):-4])
    require(doc["version"] == 1 and doc["issue"] == issue and doc["mode"] in ("compare", "verify", "fix", "resolve"), "bad approval")
    if mode:
        require(doc["mode"] == mode and doc["case"] == case and doc["base"] == base, "Wrong request scope")
    require(me["id"] == reply["user"]["id"], "dispatch requires the approving GitHub identity")
    key = hashlib.sha256(body.encode()).hexdigest()[:16]
    branch = f"fix/issue-{issue}-hb-{approval}-{key}"
    result.update(approval=approval, approver=approver, mode=doc["mode"], branch=branch,
                  runs=runs(branch))
    if command == "status" or result["runs"]:
        replies = gh(f"issues/{issue}/comments?per_page=100")
        marker = f"<!-- harbor-improve:{approval} -->"
        result["reports"] = [c["html_url"] for c in replies if c["body"].startswith(marker)
                             and c["user"]["login"] in (actor, REPO.split("/")[0])]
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
    p.add_argument("command", choices=("check", "submit", "verify", "fix", "dispatch", "status"))
    p.add_argument("--request")
    p.add_argument("--benchmark-label", help="Original verified Harbor job label for a benchmark Issue")
    p.add_argument("--title")
    p.add_argument("--issue", type=int)
    p.add_argument("--approval", type=int)
    p.add_argument("--session", help="Current Hermes session ID on a managed Feishu gateway")
    args = p.parse_args()
    try:
        print(json.dumps(run(**vars(args)), ensure_ascii=False))
    except (RuntimeError, OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
        sys.exit(str(exc) if isinstance(exc, RuntimeError) else "Cannot verify GitHub identity or request")


if __name__ == "__main__":
    main()
