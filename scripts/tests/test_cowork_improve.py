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
                relay.run("dispatch", 1, 2, "current")
            self.assertEqual(run.call_count, 2)
            self.assertEqual(run.call_args.args[0], ["/usr/bin/gh", "api", "--hostname", "github.com", "user"])

    def test_read_only_collaborator_cannot_dispatch(self):
        user = dict(id=7, login="reader", type="User")
        with patch.dict(os.environ, {}, clear=True), patch.object(Path, "is_file", return_value=True), \
             patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)), \
             patch.object(relay, "gh", side_effect=[user, dict(user=user, permission="read")]) as gh:
            with self.assertRaisesRegex(RuntimeError, "write collaborator"):
                relay.run("dispatch", 1, 2, "current")
            self.assertEqual(gh.call_count, 2)


if __name__ == "__main__":
    unittest.main()
