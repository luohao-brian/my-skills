"""Exercise the skill with synthetic local files. No desktop, cloud or publishing."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

K = Path(__file__).resolve().parents[2] / "openclaw-skills/product-demo-video"
sys.path.insert(0, str(K / "scripts"))
import compose
import inspect_take
import plan
import sound
from PIL import Image


class DemoCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(tmp.name)
        self.d = d = Path("clipy/take01")
        (d / "evidence").mkdir(parents=True)
        self.addCleanup(plan.source.cache_clear)
        self.addCleanup(plan.cursor.cache_clear)
        video = d / "recording.mp4"
        video.write_bytes(b"test only")
        points = [
            {
                "cursorVisible": True,
                "cx": 0.25,
                "cy": 0.5,
                "timeMs": ms,
                "interactionType": k,
            }
            for ms, k in [(1600, "click"), (1650, "mouseup")]
        ]
        edges = [
            {"kind": k, "time_ms": ms, "x": 25, "y": 50}
            for k, ms in [("down", 1600), ("up", 1650)]
        ]
        native = d / "native.cursor.json"
        native.write_text(json.dumps(points))
        (d / "recording.cursor.json").write_text(json.dumps({"events": edges}))
        (d / "conversion.json").write_text(
            json.dumps(
                {
                    "ok": True,
                    "videoRetained": True,
                    "width": 100,
                    "height": 100,
                    "duration": 5000,
                    "sourceCursorSHA256": inspect_take.sha(native),
                    "videoSHA256": inspect_take.sha(video),
                }
            )
        )
        (d / "recording.arec").write_text(
            "spec_version: 1.4\nStatus: Complete\nVideo: [source](recording.mp4)\nInteraction sidecar: [timeline](recording.cursor.json)\n## Interactions\n```json\n"
            + json.dumps(edges[:1])
            + "\n```\n## Key moments\n```json\n[]\n```\n"
        )
        photo = d / "evidence/result.png"
        Image.new("RGB", (100, 100), "white").save(photo)
        photo.with_suffix(".json").write_text("[]")
        f = {"pts": 2000, "file": photo.name, "sha256": inspect_take.sha(photo)}
        (d / "events.json").write_text(
            json.dumps(
                [
                    {
                        "index": 0,
                        "down": 1600,
                        "up": 1650,
                        "x": 25,
                        "y": 50,
                        "samples": [f],
                        "before": f,
                        "stableCandidate": None,
                    }
                ]
            )
        )
        self.row = {
            "id": "viewA",
            "title": "查看记录",
            "take": "take01",
            "motion": True,
            "lead": 1,
            "crop": [0, 0, 100, 100],
            "verified": "Reviewed test frame",
            "lines": [["记录。", "记录"]],
        }

    def test_timestamp_mapping(self):
        item = plan.resolve(self.row)
        shot = plan.make_plan([item], {"captions": [[4, 70, "记录"]]}, 90)[0]
        self.assertEqual(shot["sourceFirst"], 18)
        self.assertEqual(shot["cues"][0]["frame"], 30)
        self.assertEqual(sound.stamp(31), "00:00:01,033")

    def test_tampered_video(self):
        (self.d / "recording.mp4").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Video changed"):
            inspect_take.validate(self.d)

    def test_missing_click(self):
        (self.d / "recording.cursor.json").write_text('{"events":[]}')
        with self.assertRaisesRegex(ValueError, "Event count"):
            inspect_take.validate(self.d)

    def test_wrong_ocr(self):
        with (
            patch.object(plan, "vision", return_value=["stub"]),
            patch.object(plan.sp, "run") as call,
        ):

            def fake(args, **kw):
                args[-1].with_suffix(".json").write_text('[{"s":"待审批"}]')

            call.side_effect = fake
            with self.assertRaisesRegex(ValueError, "0 matches"):
                plan.resolve(dict(self.row, expect=["已通过"]))

    def test_escape(self):
        arec = self.d / "recording.arec"
        arec.write_text(
            arec.read_text().replace("(recording.mp4)", "(../../other.mp4)")
        )
        Path("other.mp4").touch()
        with self.assertRaisesRegex(ValueError, "external AREC"):
            inspect_take.validate(self.d)
        self.assertNotIn("<script>", compose.txt("x<script>"))

    def test_stale_click(self):
        with self.assertRaisesRegex(ValueError, "outside motion"):
            plan.make_plan([plan.resolve(self.row)], {"captions": [[0, 30, "x"]]}, 32)

    def test_no_offscreen_click(self):
        with self.assertRaisesRegex(ValueError, "0 matches"):
            plan.resolve(dict(self.row, crop=[50, 0, 50, 100]))

    def test_input_cannot_force_overrun(self):
        with self.assertRaisesRegex(ValueError, "Insufficient footage"):
            plan.make_plan([plan.resolve(self.row)], {"captions": [[0, 160, "x"]]}, 180)

    def test_missing_evidence(self):
        with self.assertRaisesRegex(ValueError, "visible OCR"):
            plan.resolve(dict(self.row, verified=""))

    def test_unsynced(self):
        f = self.d / "events.json"
        f.write_text(f.read_text().replace("1600", "1555"))
        with self.assertRaisesRegex(ValueError, "Rerun"):
            plan.resolve(self.row)

    def test_checked_image(self):
        (self.d / "evidence" / "result.png").write_bytes(b"substituted")
        with self.assertRaisesRegex(ValueError, "Evidence frame changed"):
            plan.resolve(self.row)

    def test_one_highlight(self):
        with self.assertRaisesRegex(ValueError, "one highlight"):
            plan.resolve(dict(self.row, focus=[0.5, 0.5, 1.1], mark=[1, 2, 3, 4]))

    def test_plan_without_tts(self):
        from demo import draft

        a = plan.resolve(self.row)
        result = draft([dict(a, motion=False), dict(a, id="viewB", motion=False)], 300)
        self.assertEqual(
            [(i["first"], i["stop"]) for i in result], [(0, 150), (150, 300)]
        )

    def test_intent_ambiguity(self):
        # Same phrase is visible after entering text and after sending it.
        from unittest.mock import patch

        events = [
            {
                "index": i,
                "down": 100 + 2 * i,
                "up": 101 + 2 * i,
                "x": 20,
                "y": 30,
                "before": {"token": i == 1},
                "samples": [{"token": True}],
            }
            for i in range(2)
        ]

        def find(d, frames, terms, crop):
            return frames[0] if frames[0]["token"] else None

        with (
            patch.object(
                plan,
                "source",
                return_value=(
                    None,
                    {"width": 100, "height": 100, "videoSHA256": "unit"},
                    events,
                ),
            ),
            patch.object(plan, "find_frame", side_effect=find),
        ):
            with self.assertRaisesRegex(ValueError, "2 matches"):
                plan.resolve(self.row)
            self.assertEqual(plan.resolve(dict(self.row, before=["项目"]))["index"], 1)
            self.assertEqual(plan.resolve(dict(self.row, new=["项目"]))["index"], 0)


if __name__ == "__main__":
    unittest.main()
