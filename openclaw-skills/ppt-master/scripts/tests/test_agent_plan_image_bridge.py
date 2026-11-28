"""Agent Plan image routing remains separate from upstream Ark and LAS keys."""

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import image_gen  # noqa: E402
from image_backends import backend_volcengine as backend  # noqa: E402


class AgentPlanImageBridgeTests(unittest.TestCase):
    def test_one_plan_key_selects_plan_and_seedream_pro(self) -> None:
        with patch.dict(os.environ, {"ARK_AGENT_PLAN_API_KEY": "dummy"}, clear=True):
            _module, name = image_gen._resolve_backend()
            self.assertEqual(name, "volcengine")
            with patch.object(backend, "_generate_image", return_value="image.png") as generate:
                self.assertEqual(backend.generate("test", max_retries=0), "image.png")
        call = generate.call_args.kwargs
        self.assertEqual(call["api_key"], "dummy")
        self.assertEqual(call["base_url"], backend.PLAN_ENDPOINT)
        self.assertEqual(call["model"], backend.PLAN_DEFAULT_MODEL)

    def test_explicit_ark_endpoint_uses_ark_key(self) -> None:
        env = {
            "ARK_AGENT_PLAN_API_KEY": "plan-dummy",
            "ARK_API_KEY": "ark-dummy",
            "VOLCENGINE_BASE_URL": "https://ark.cn-beijing.volces.com/api/v3",
        }
        with patch.dict(os.environ, env, clear=True):
            with patch.object(backend, "_generate_image", return_value="image.png") as generate:
                backend.generate("test", max_retries=0)
        call = generate.call_args.kwargs
        self.assertEqual(call["api_key"], "ark-dummy")
        self.assertEqual(call["model"], backend.DEFAULT_MODEL)
        self.assertEqual(backend._resolve_url(call["base_url"]), backend.ARK_ENDPOINT)

    def test_plan_endpoint_requires_plan_key_and_normalizes_old_alias(self) -> None:
        with patch.dict(os.environ, {"ARK_API_KEY": "ark-dummy", "VOLCENGINE_BASE_URL": backend.PLAN_ENDPOINT}, clear=True):
            with self.assertRaisesRegex(ValueError, "ARK_AGENT_PLAN_API_KEY"):
                backend.generate("test", max_retries=0)
        env = {"ARK_AGENT_PLAN_API_KEY": "plan-dummy", "VOLCENGINE_MODEL": "doubao-seedream-5-0-pro"}
        with patch.dict(os.environ, env, clear=True):
            with patch.object(backend, "_generate_image", return_value="image.png") as generate:
                backend.generate("test", max_retries=0)
        self.assertEqual(generate.call_args.kwargs["model"], backend.PLAN_DEFAULT_MODEL)
        self.assertEqual(backend._resolve_url(backend.PLAN_ENDPOINT.rsplit("/images/generations", 1)[0]), backend.PLAN_ENDPOINT)


if __name__ == "__main__":
    unittest.main()
