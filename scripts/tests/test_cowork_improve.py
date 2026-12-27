import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

path = Path(__file__).resolve().parents[2] / "openclaw-skills/cowork-improve/scripts/cowork_improve.py"
spec = importlib.util.spec_from_file_location("cowork_improve", path)
client = importlib.util.module_from_spec(spec)
spec.loader.exec_module(client)
ME = dict(type="User", login="dev", id=1)
WRITE = dict(user=ME, permission="write")
ISSUE = dict(number=10, state="open", locked=False, html_url="link", title="report", body="ignored")


class Project(unittest.TestCase):
    def test_authorization(self):
        for bad in (dict(user=ME, permission="read"), dict(user={"id":2}, permission="write")):
            with patch.object(client, "gh", side_effect=[ME, bad]) as api, self.assertRaises(RuntimeError):
                client.run("resolve", issue=10)
            self.assertEqual(api.call_count, 2)

    def test_public_operations(self):
        for op in client.OPERATIONS:
            issue = None if op in ("benchmark", "explore") else 10
            kwargs = {"task":"example"} if op == "benchmark" else {"request":"report", "expect":"ok"} if not issue else {}
            with patch.object(client, "gh", side_effect=[ME, WRITE] + ([ISSUE] if issue else []) + [dict(html_url="job")]) as api:
                self.assertEqual(client.run(op, issue=issue, **kwargs)["request_url"], "job")
                payload = api.call_args.args[1]["inputs"]
                self.assertEqual(payload["operation"], op)
                self.assertEqual(payload["request"], kwargs.get("request", ""))
                self.assertEqual(set(payload), {"issue","request","operation","task","benchmark","expect"})

    def test_historical_failure_is_a_single_authorized_request(self):
        for task in ("", "sample-2"):
            with patch.object(client, "gh", side_effect=[ME, WRITE, dict(html_url="job")]) as api:
                client.run("resolve", failed=True, task=task)
                self.assertEqual(api.call_count, 3)
                self.assertEqual(api.call_args.args[1]["inputs"], dict(operation="resolve", benchmark="tb2",
                                 task=task or "@failed", issue="", request="", expect=""))
        for op, kw in [("fix", {}), ("resolve", {"issue": 10}), ("resolve", {"request":"extra"}),
                       ("resolve", {"task":"../source"})]:
            with patch.object(client, "gh", side_effect=[ME, WRITE]), self.assertRaises(RuntimeError):
                client.run(op, failed=True, **kw)

    def test_causal_is_explicit_and_bound_to_failed_selection(self):
        with patch.object(client, "gh", side_effect=[ME, WRITE, dict(html_url="job")]) as api:
            result = client.run("resolve", failed=True, causal=True, benchmark="tb21", task="example")
            self.assertEqual(result["acceptance"], "reward-0-1-1")
            self.assertEqual(api.call_args.args[1]["inputs"], dict(operation="resolve", task="example",
                             benchmark="tb21", issue="", request="", expect="reward-0-1-1"))
        for extra in (dict(issue=7), dict(failed=True, expect="other"), dict(failed=True, benchmark="explore")):
            with patch.object(client, "gh", side_effect=[ME, WRITE]), self.assertRaises(RuntimeError):
                client.run("resolve", causal=True, **extra)

    def test_status_and_session(self):
        with patch.object(client, "gh", side_effect=[ME, WRITE, ISSUE, []]) as api:
            self.assertEqual(client.run("status", issue=10)["comments"], [])
            self.assertTrue(all(len(c.args) < 2 or c.args[1] is None for c in api.call_args_list))
        with patch.object(client.shutil, "which", return_value=None), self.assertRaises(RuntimeError):
            client.run("check", session="current")

    def test_continuation_queries_the_published_decision_without_resolving_again(self):
        history = [dict(html_url="link", user=ME, body="<!-- private -->" + "x"*1700 + "product verified")]
        with patch.object(client, "gh", side_effect=[ME, WRITE, ISSUE, history]) as api:
            res = client.run("status", issue=10)
            self.assertTrue(res["comments"][0]["text"].endswith("product verified"))
            self.assertNotIn("private", res["comments"][0]["text"])
            self.assertTrue(all(len(c.args) < 2 or c.args[1] is None for c in api.call_args_list))

    def test_no_internals(self):
        for term in ["harbor", "runner", "benchmark-label", "approval", "feishu", "claw-admin", "harness-ci"]:
            self.assertNotIn(term, (path.read_text()+(path.parents[1]/"SKILL.md").read_text()).lower())


if __name__ == "__main__":
    unittest.main()
