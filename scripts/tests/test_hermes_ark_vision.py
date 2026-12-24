"""Exercise the plugin in isolation, without importing a Hermes installation."""

import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch


PLUGIN = Path(__file__).resolve().parents[2] / "hermes-plugins/hermes-ark-plugin"


class ArkVisionTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.schema = {"description": "host", "parameters": {
            "properties": {"region": {"type": "array"}}, "required": ["image_url", "question"]}}
        self.resolve = AsyncMock(return_value=SimpleNamespace(data=b"image", mime="image/png"))
        self.post = Mock(return_value=Mock(status_code=200))
        self.backend = Mock(return_value="ark-agent-plan")
        self.duplicate = Mock(side_effect=lambda ref, region: ref == "attached" and region is None)
        self.stop = Mock(return_value=False)
        modules = {
            "tools.vision_tools": SimpleNamespace(VISION_ANALYZE_SCHEMA=self.schema),
            "tools.context": SimpleNamespace(is_interrupted=self.stop),
            "tools.vision_tools_history_budget": SimpleNamespace(native_turn_duplicate=self.duplicate),
            "tools.image_source": SimpleNamespace(ResolveContext=SimpleNamespace, resolve_image_source=self.resolve),
            "test_ark.common.config": SimpleNamespace(
                section=lambda name: {}, section_backend=self.backend,
                ark_base_url=lambda name: "endpoint", timeout_seconds=lambda *a: 90),
            "test_ark.common.auth": SimpleNamespace(require_api_key=lambda name: "fixture"),
            "test_ark.common.client": SimpleNamespace(
                bytes_to_data_url=lambda data, mime: data.decode(), extract_chat_text=lambda body: "review",
                post_json=self.post, response_error=lambda response: "error"),
        }
        self.enterContext(patch.dict(sys.modules, modules))
        spec = importlib.util.spec_from_file_location("test_ark.tools.vision", PLUGIN / "tools/vision_analyze.py")
        self.vision = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.vision)

    async def run_tool(self, ref="attached", **args):
        request = {"image_url": ref, "question": "describe", **args}
        return json.loads(await self.vision.ark_vision_analyze(request, task_id="check"))

    def test_public_schema_is_not_mutated(self):
        schema = self.vision.vision_schema()
        self.assertIn("Ark Agent Plan", schema["description"])
        self.assertEqual(schema["parameters"]["properties"]["independent_review"]["type"], "boolean")
        self.assertEqual(schema["parameters"]["required"], ["image_url", "question"])
        self.assertNotIn("independent_review", self.schema["parameters"]["properties"])
        self.assertEqual(self.schema["description"], "host")
        self.backend.return_value = "ark-api"
        self.assertIn("Ark API", self.vision.vision_schema()["description"])

    async def test_duplicate_receipt_precedes_io_and_requires_strict_opt_in(self):
        for opts in ({}, {"independent_review": False}, {"independent_review": "true"}):
            result = await self.run_tool(**opts)
            self.assertTrue(result["already_in_context"])
            self.assertFalse(result["external_review_performed"])
            self.assertNotIn("analysis", result)
        self.resolve.assert_not_called()
        self.post.assert_not_called()

    async def test_independent_review_and_other_sources_still_use_the_resolver(self):
        result = await self.run_tool(independent_review=True)
        self.assertTrue(result["external_review_performed"])
        self.assertEqual(result["backend"], "ark-agent-plan")
        self.assertEqual(self.resolve.call_args.args[1].task_id, "check")
        self.assertEqual((await self.run_tool("other"))["analysis"], "review")
        self.duplicate.side_effect = None
        self.duplicate.return_value = None
        self.assertEqual((await self.run_tool())["analysis"], "review")
        self.vision.native_turn_duplicate = None
        self.assertEqual((await self.run_tool())["analysis"], "review")
        self.assertEqual(self.post.call_count, 4)

    async def test_crop_only_bypasses_dedup_for_valid_coordinates(self):
        with patch.object(self.vision, "_crop", return_value=(b"cropped", "image/jpeg")) as crop:
            result = await self.run_tool(region=[1, 2, 3, 4])
            self.assertTrue(result["external_review_performed"])
            crop.assert_called_once_with(b"image", [1, 2, 3, 4])
            self.assertEqual(self.post.call_args.args[3]["messages"][0]["content"][0]["image_url"]["url"], "cropped")
        for bad in ([], [1, 2, 3, True], "crop"):
            self.assertFalse((await self.run_tool(region=bad))["success"])
        self.resolve.assert_awaited_once()
        self.post.assert_called_once()

    async def test_interruption_and_input_errors_cannot_become_success(self):
        self.stop.return_value = True
        self.assertFalse((await self.run_tool())["success"])
        self.resolve.assert_not_called()
        self.stop.return_value = False
        self.resolve.side_effect = ValueError("blocked")
        self.assertFalse((await self.run_tool(independent_review=True))["success"])
        self.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
