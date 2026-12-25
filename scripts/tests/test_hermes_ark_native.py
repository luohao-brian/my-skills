"""Exercise only the plugin's pure, host-independent registration contract."""
from pathlib import Path
import runpy
from types import SimpleNamespace
import unittest

NATIVE = runpy.run_path(str(Path(__file__).resolve().parents[2] / "hermes-plugins/hermes-ark-plugin/native.py"))


class NativeTests(unittest.TestCase):
    def test_scope_is_stable_and_ignores_dynamic_session_data(self):
        hooks = []
        ctx = SimpleNamespace(register_system_prompt_section=lambda *a, **kw: hooks.append((a, kw)))
        NATIVE["register_native"](ctx)
        ((name, render), options), = hooks
        self.assertEqual(name, "ark.native-first")
        self.assertEqual(options["position"], "after_memory")
        body = render({"platform": "weixin"})
        self.assertLessEqual(len(body), options["max_chars"])
        for term in ("low-risk", "financial", "explicit", "independent_review=true", "approvals", "run_steps", "program"):
            self.assertIn(term, body)
        for channel in ("feishu", "weixin", "telegram"):
            self.assertEqual(render({"platform": channel, "cwd": "private", "session_id": "dynamic"}), body)
        for channel in ("cron", "cli", "api_server", None):
            self.assertFalse(render({"platform": channel}))

    def test_older_hosts_keep_registering_providers(self):
        NATIVE["register_native"](SimpleNamespace())


if __name__ == "__main__":
    unittest.main()
