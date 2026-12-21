"""GitHub-only relay. This client cannot approve cases or supply model instructions."""
import argparse
import hashlib
import json
import re
import subprocess
import sys

REPO = "luohao-brian/my-cowork"
PREFIX = "Cowork Improve v1\n\n```json\n"


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def gh(path, body=None):
    cmd = ["gh", "api", "--hostname", "github.com", "user" if path == "@me" else f"repos/{REPO}/{path}"]
    if body is not None:
        cmd.extend(["--method", "POST", "--input", "-"])
    p = subprocess.run(cmd, input=json.dumps(body).encode() if body else b"", capture_output=True, timeout=35)
    require(p.returncode == 0, "GitHub request failed. Check gh login and repository permission.")
    return json.loads(p.stdout)


def permitted(user):
    login = user["login"]
    require(user.get("type") == "User" and re.fullmatch("[a-zA-Z0-9-]{1,39}", login), "human actor required")
    current = gh(f"collaborators/{login}/permission")
    require(current["user"]["id"] == user["id"] and current["permission"] in ("admin", "write", "maintain"),
            "Cowork write collaborator required")
    return login


def run(command, issue=None, approval=None):
    actor = permitted(gh("@me"))
    if command == "check":
        return {"repository": REPO, "login": actor, "allowed": True}
    require(type(issue) is int and issue > 0, "positive --issue required")
    item = gh(f"issues/{issue}")
    require(item["number"] == issue and "pull_request" not in item, "unexpected issue")
    result = dict(issue=issue, url=item["html_url"], state=item["state"], login=actor)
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
    require(doc["version"] == 1 and doc["issue"] == issue and doc["mode"] in ("compare", "fix"), "bad approval")
    key = hashlib.sha256(body.encode()).hexdigest()[:16]
    branch = f"fix/issue-{issue}-hb-{approval}-{key}"
    runs = gh("actions/workflows/harness-ci.yml/runs?event=push&per_page=10&branch=" + branch)["workflow_runs"]
    result.update(approval=approval, approver=approver, mode=doc["mode"], branch=branch,
                  runs=[{k: r[k] for k in ("id", "run_attempt", "head_sha", "status", "conclusion", "html_url")}
                        for r in runs if r["head_branch"] == branch])
    if command == "status" or result["runs"]:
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
    args = p.parse_args()
    try:
        print(json.dumps(run(**vars(args))))
    except (RuntimeError, OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
        sys.exit(str(exc) if isinstance(exc, RuntimeError) else "Cannot verify GitHub identity or request")


if __name__ == "__main__":
    main()
