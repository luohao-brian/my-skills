"""The authenticated Feishu session and personal repository permission are both required."""
import importlib.util
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

path = Path(__file__).resolve().parents[2] / "openclaw-skills/cowork-improve/scripts/cowork_improve.py"
spec = importlib.util.spec_from_file_location("cowork_improve", path)
relay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(relay)


@patch.object(relay, "MANAGED", True)
class Ingress(unittest.TestCase):
    def test_main_runs_bind_merge_and_workflow(self):
        repo = dict(full_name=relay.REPO)
        run = dict(id=5, head_sha="a"*40, head_branch="main", event="push", status="completed",
                   path=".github/workflows/harness-ci.yml", repository=repo, head_repository=repo,
                   run_attempt=1, conclusion="success", html_url="url")
        rows = [run, dict(run, head_sha="b"*40), dict(run, head_branch="fix/foo"),
                dict(run, path="other.yml"), dict(run, event="pull_request")]
        with patch.object(relay, "gh", return_value={"workflow_runs": rows}) as gh:
            self.assertEqual([r["id"] for r in relay.runs("main", run["head_sha"])], [5])
            self.assertIn("head_sha=" + run["head_sha"], gh.call_args.args[0])
            with self.assertRaises(RuntimeError):
                relay.runs("main", "short")

    def test_no_central_fallback(self):
        for key in ("GH_CONFIG_DIR", "GH_TOKEN", "GITHUB_TOKEN"):
            with self.subTest(key=key), patch.dict(os.environ, {key: ""}, clear=True):
                with self.assertRaises(RuntimeError):
                    relay.github_env()
        with patch.dict(os.environ, dict(GH_CONFIG_DIR="/empty", GITHUB_PERSONAL_ACCESS_TOKEN="unused"), clear=True):
            env = relay.github_env()
            self.assertNotIn("GH_TOKEN", env)
            self.assertNotIn("GITHUB_PERSONAL_ACCESS_TOKEN", env)

    def test_wrong_dm_stops_before_github(self):
        with patch.dict(os.environ, {"HERMES_SESSION_ID": "current"}), patch.object(relay, "gh") as call:
            with self.assertRaises(RuntimeError):
                relay.run("dispatch", 1, 2, "other")
            call.assert_not_called()

    def test_missing_login_cannot_dispatch(self):
        with patch.dict(os.environ, {"GH_CONFIG_DIR": "/empty"}, clear=True), patch.object(Path, "is_file", return_value=True), \
             patch.object(subprocess, "run", side_effect=[subprocess.CompletedProcess([], 0),
                                                        subprocess.CompletedProcess([], 4)]) as run:
            with self.assertRaisesRegex(RuntimeError, "GitHub request failed"):
                relay.run("submit", session="current", request="resolve this")
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args.args[0], ["/usr/bin/gh", "api", "--hostname", "github.com", "user"])

    def test_read_only_collaborator_cannot_dispatch(self):
        user = dict(id=7, login="reader", type="User")
        with patch.dict(os.environ, {}, clear=True), patch.object(Path, "is_file", return_value=True), \
             patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)), \
             patch.object(relay, "gh", side_effect=[user, dict(user=user, permission="read")]) as gh:
            with self.assertRaisesRegex(RuntimeError, "write collaborator"):
                relay.run("submit", session="current", request="resolve this")
            self.assertEqual(gh.call_count, 2)


class Submission(unittest.TestCase):
    def test_natural_request_binds_issue_and_is_idempotent(self):
        user = dict(login="owner", id=22, type="User")
        posts, issues, replies, refs = [], [], [], []

        def api(path, data=None):
            if data is not None:
                posts.append(path)
                if path == "issues":
                    issues.append(dict(number=17, html_url="link", state="open", locked=False, user=user, **data))
                    return issues[0]
                if path == "issues/17/comments":
                    replies.append(dict(id=8, user=user, issue_url=f"https://api.github.com/repos/{relay.REPO}/issues/17",
                                        created_at=1, updated_at=1, **data))
                    return replies[0]
                if path == "git/refs":
                    refs.append(data)
                    return {"object": data}
                self.fail(path)
            if path.startswith("issues?"):
                return issues
            if path.startswith("git/matching-refs"):
                return refs
            return {"@me": user, "issues/17": issues and issues[0], "issues/17/comments?per_page=100": replies,
                    "issues/comments/8": replies and replies[0], "commits/main": {"sha": "f"*40},
                    "collaborators/owner/permission": dict(user=user, permission="write")}[path]

        with patch.object(relay, "MANAGED", False), patch.object(relay, "gh", side_effect=api), \
             patch.object(relay, "runs", return_value=[]):
            for created in (True, False):
                result = relay.run("submit", request="修复分组后无法保留名称的问题")
                self.assertEqual((result["issue"], result["approval"], result["mode"], result["created"]),
                                 (17, 8, "resolve", created))
            self.assertEqual(posts, ["issues", "issues/17/comments", "git/refs"])
            self.assertIn('"kind": "request"', replies[0]["body"])
            issues[0]["title"] = "changed"
            with self.assertRaisesRegex(RuntimeError, "expired"):
                relay.run("dispatch", 17, 8)

    def test_verify_and_candidate_do_not_reuse_or_escalate_one_another(self):
        me = dict(id=9, login="member", type="User")
        item = dict(number=23, title="Existing issue", body="body", state="open", locked=False, html_url="issue")
        replies, refs = [], []

        def api(path, data=None):
            if path == "issues/23/comments":
                replies.append(dict(id=len(replies)+1, body=data["body"], updated_at=1, created_at=1,
                                    user=me, issue_url=f"https://api.github.com/repos/{relay.REPO}/issues/23"))
                return replies[-1]
            if path == "git/refs":
                refs.append(data)
                return dict(object=data)
            if path.startswith("git/matching-refs/"):
                return refs
            if path.startswith("issues/comments/"):
                return replies[int(path.split("/")[-1])-1]
            return {"@me": me, "issues/23": item, "commits/main": dict(sha="a"*40),
                    "issues/23/comments?per_page=100": replies,
                    "collaborators/member/permission": dict(user=me, permission="write")}[path]

        with patch.object(relay, "MANAGED", False), patch.object(relay, "gh", side_effect=api), \
                patch.object(relay, "runs", return_value=[]):
            for command, approval in (("verify", 1), ("fix", 2), ("verify", 1), ("fix", 2), ("submit", 3)):
                result = relay.run(command, issue=23, request="Check existing issue")
                self.assertEqual((result["mode"], result["approval"]),
                                 ("resolve" if command == "submit" else command, approval))
            self.assertEqual(len(refs), 3)
            self.assertEqual(len(replies), 3)
            for command in ("verify", "fix"):
                with self.assertRaises(RuntimeError):
                    relay.run(command, request="Missing issue")

    def test_denied_actor_never_dispatches_a_verification_or_repair(self):
        user = dict(id=9, login="member", type="User")
        for command in ("verify", "fix", "submit"):
            with patch.object(relay, "MANAGED", False), patch.object(relay, "gh", side_effect=[
                    user, dict(user=user, permission="read")]) as api, self.assertRaises(RuntimeError):
                relay.run(command, issue=17, request="Check this issue")
            self.assertEqual(api.call_count, 2)

    def test_status_discovers_the_unique_label_without_writing_or_dispatching(self):
        me = dict(id=9, login="member", type="User")
        item = dict(number=23, title="Benchmark", body="<!-- harbor-benchmark:" + "a"*64 + " -->\n"
                    "- 批次 `tb-1`，试次 `task__abc`。\n", state="open", html_url="issue")
        rows = {"@me": me, "collaborators/member/permission": dict(user=me, permission="write"),
                "issues/23": item, "issues/23/comments?per_page=100": []}
        with patch.object(relay, "MANAGED", False), patch.object(relay, "gh", side_effect=rows.__getitem__):
            self.assertEqual(relay.run("status", issue=23)["benchmark"]["label"], "tb-1")
            for label in (None, "other"):
                with self.assertRaises(RuntimeError):
                    relay.run("fix", issue=23, request="修复启动器问题", benchmark_label=label)
            item["body"] += "- 批次 `tb-2`，试次 `task__abc`。"
            with self.assertRaises(RuntimeError):
                relay.run("status", issue=23)

    def test_benchmark_binding_checks_issue_evidence_and_scope(self):
        doc = dict(body="<!-- harbor-benchmark:" + "a"*64 + " -->\n- 批次 `tb-1`，试次 `task__abc`\n"
                        "附加独立回归 `terminal-foreground`。")
        self.assertEqual(relay.benchmark_binding(doc, "tb-1"),
                         dict(label="tb-1", evidence="a"*64, regression="terminal-foreground"))
        for label in ("tb-2", "../tb-1", "tb-1; echo"):
            with self.assertRaises(RuntimeError):
                relay.benchmark_binding(doc, label)
        with self.assertRaises(RuntimeError):
            relay.benchmark_binding(dict(body="untrusted"), "tb-1")

    def test_existing_issue_does_not_recreate_or_publish_a_closing_title(self):
        with patch.object(relay, "gh") as gh:
            number, case = relay.new_request(dict(id=8), "请直接修复 Issue #19 的显示错误", None, 19)
            self.assertEqual(number, 19)
            self.assertNotIn("#", case["title"])
            self.assertIn("#19", case["description"])
            with self.assertRaises(RuntimeError):
                relay.new_request(dict(id=8), "请修复已有问题", "closes #812", 19)
            gh.assert_not_called()

    def test_invalid_input_never_creates_issue(self):
        with patch.object(relay, "gh") as gh:
            for request in ["", "abc", "a"*1801, "my token=secret", "<!-- note -->"]:
                with self.assertRaises(RuntimeError):
                    relay.new_request({}, request, None, None)
            gh.assert_not_called()


if __name__ == "__main__":
    unittest.main()
