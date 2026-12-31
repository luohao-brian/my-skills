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
import camera
import capture
import compose
import director
import inspect_take
import motion_model
import motion_review
import observations
import plan
import portable
import sound
import visual_review
from PIL import Image


class LocalToolsCase(unittest.TestCase):
    def test_python_requirements_match_the_skill_installers(self):
        header = (K / "SKILL.md").read_text().split("\n---\n", 1)[0]
        metadata = next(s for s in header.splitlines() if s.startswith("metadata: "))
        settings = json.loads(metadata.removeprefix("metadata: "))["openclaw"]
        packages = {i["package"] for i in settings["install"] if i["kind"] == "uv"}
        self.assertEqual(
            set((K / "requirements.txt").read_text().splitlines()), packages
        )

    def test_local_recorder_failure_does_not_select_another_desktop(self):
        with (
            patch.object(capture.sp, "Popen", side_effect=FileNotFoundError) as start,
            self.assertRaises(FileNotFoundError),
        ):
            capture.Recorder()
        start.assert_called_once_with(
            ["recordly", "serve"], stdin=capture.sp.PIPE, stdout=capture.sp.PIPE
        )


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

    def test_native_capture_snapshots_project_for_portable_ingest(self):
        source = Path("recording.mp4")
        source.write_bytes(b"video")
        Path("recording.mp4.cursor.json").write_text('[{"cursorVisible":true}]')
        Path("Projects").mkdir()
        project = Path("Projects/capture.recordly")
        project.write_text(json.dumps({"videoPath": str(source), "editor": {}}))
        take = {
            "name": project.name,
            "state": "completed",
            "videoPath": str(source),
            "revision": inspect_take.sha(project),
        }
        with patch.object(capture, "Recorder") as recorder:
            recorder.return_value.call.side_effect = [
                [{"id": "w", "pid": 7, "title": "Demo"}],
                {"recordingId": "k"},
                {"state": "recording"},
                take,
            ]
            with capture.capture("copy", "test", "w", 7, "Demo"):
                pass
        project.unlink()
        source.unlink()
        prefix = portable.transferred("copy")
        self.assertEqual(Path(prefix + ".mp4").read_bytes(), b"video")
        self.assertFalse(Path(prefix + ".mp4").samefile("copy.mp4"))

    def test_transferred_take(self):
        self.assertEqual(portable.transferred("local"), "local")
        original = "guest/recording.mp4"
        project = Path("take.recordly")
        project.write_text(
            json.dumps({"videoPath": original, "editor": {"showCursor": True}})
        )
        Path("take.take.json").write_text(
            json.dumps(
                {
                    "state": "completed",
                    "revision": inspect_take.sha(project),
                    "videoPath": original,
                }
            )
        )
        Path("take.mp4").write_bytes(b"video")
        track = Path("take.cursor.json")
        points = [
            {"timeMs": i, "cx": 0.2, "cy": 0.6, "interactionType": k}
            for i, k in enumerate(["move", "click", "mouseup"])
        ]
        track.write_text(json.dumps({"version": 2, "samples": points}))
        prefix = portable.transferred("take")
        self.assertEqual(portable.transferred("take"), prefix)
        self.assertEqual(inspect_take.read(track)["samples"], points)
        local = inspect_take.read(Path(prefix + ".take.json"))
        self.assertEqual(
            inspect_take.read(Path("take.take.json"))["videoPath"], original
        )
        self.assertEqual(Path(local["videoPath"]).read_bytes(), b"video")
        self.assertEqual(
            inspect_take.read(Path(prefix + ".cursor.json")),
            [dict(q, cursorVisible=True) for q in points],
        )
        track.write_text(json.dumps({"version": 2, "samples": points[:-1]}))
        with self.assertRaisesRegex(ValueError, "changed sources"):
            portable.transferred("take")
        track.write_text(json.dumps([dict(points[0], cursorVisible=False), points[1]]))
        with self.assertRaisesRegex(ValueError, "visibility"):
            portable.transferred("take")
        track.write_text(json.dumps({"version": 3, "samples": points}))
        with self.assertRaisesRegex(ValueError, "telemetry version"):
            portable.transferred("take")
        project.write_text("{}")
        with self.assertRaisesRegex(ValueError, "project revision"):
            portable.transferred("take")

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

    def test_detect_page_with_click_strip(self):
        frame = Image.new("RGB", (480, 240), "white")
        frame.paste("navy", (110, 20, 430, 200))
        rows = [{"box": [130, 45, 200, 20]}]
        self.assertEqual(director.page_geometry(frame, rows), [110, 20, 320, 180])
        self.assertEqual(
            director.page_geometry(frame, rows, [37, 60]), [0, 20, 430, 180]
        )
        with self.assertRaises(ValueError):
            director.page_geometry(frame, rows, [37, 5])

    def test_reject_blank_or_thumbnail_page(self):
        frame = Image.new("RGB", (480, 240), "white")
        rows = [{"box": [5, 30, 20, 18]}]
        with self.assertRaises(ValueError):
            director.page_geometry(frame, rows)
        frame.paste("navy", (110, 20, 430, 200))
        with self.assertRaises(ValueError):
            director.page_geometry(frame, rows)

    def test_panel_boundary_and_post_click_hold(self):
        label = {"text": "ready", "box": [105, 100, 60, 20]}
        below = {"text": "next", "box": [110, 138, 120, 20]}
        f = {"pts": 1100, "rows": [label, below], "blocked": False}
        e = {"up": 200, "point": [120, 105], "frames": [f, dict(f, pts=1800, rows=[])]}
        s = {"role": "action", "anchor": "ready", "quote": ["ready"]}
        crop = director.frame_panel([label], e, f, [640, 360], "action")
        self.assertTrue(120 <= crop[1] + crop[3] < 138)
        self.assertEqual(director.hold_until_change(s, e, f, crop), 1100)
        e["up"] = 930
        self.assertIsNone(director.hold_until_change(s, e, f, crop))

    def test_fit_lead_to_narration(self):
        q = {
            "id": "input",
            "lines": [["test", "test"]],
            "take": "sample",
            "index": 0,
            "motion": True,
            "fitLead": True,
            "lead": 1.0,
            "evidence": {"pts": 4700},
        }
        e = {"down": 2000, "index": 0}
        timing = {"captions": [[0, 109, "test"]]}
        with patch.object(plan, "source", return_value=(None, {"duration": 6500}, [e])):
            row = plan.make_plan([q], timing, 109)[0]
            self.assertEqual(row["actualLeadFrames"], 10)
            self.assertEqual(row["sourceFirst"] + row["cues"][0]["frame"], 60)
            with self.assertRaisesRegex(ValueError, "Allow more time"):
                plan.make_plan([q], timing, 95)
            with self.assertRaisesRegex(ValueError, "Evidence outside"):
                plan.make_plan([dict(q, fitLead=False)], timing, 109)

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


class EditorialCase(unittest.TestCase):
    def setUp(self):
        self.s = {
            "id": "trial",
            "title": "目标金额",
            "role": "answer",
            "quote": ["目标1800元", "等待确认"],
            "anchor": "目标1800元",
            "spoken": "等待确认。",
            "caption": "等待确认",
        }
        self.intent = {
            "project": "show",
            "title": "演示",
            "premise": "复核",
            "duration": 12,
            "outro": 0,
            "scenes": [self.s],
        }
        self.rows = [
            {"text": t, "box": b}
            for t, b in [
                ("目标1800元", [400, 430, 150, 30]),
                ("等待确认", [400, 470, 140, 30]),
            ]
        ]
        self.frames = [
            {
                "tag": str(i),
                "pts": i * 800,
                "hash": "fake",
                "rows": self.rows if i >= 2 else [],
                "pending": i == 1,
                "blocked": False,
                "receipt": "",
            }
            for i in range(4)
        ]
        self.e = {
            "ref": "a" * 14,
            "kind": "response_candidate",
            "index": 0,
            "frames": self.frames,
            "point": [103, 200],
            "down": 999,
            "up": 1140,
        }
        self.d = {
            "name": "trial",
            "video": "video",
            "size": [1200, 800],
            "events": [self.e],
        }

    def test_auto_locates(self):
        cfg, trace = director.compile_intent(self.intent, [self.d])
        shot = cfg["shots"][0]
        self.assertEqual(shot["take"], "trial")
        self.assertTrue(all(n % 2 == 0 for n in shot["crop"]))
        self.assertEqual(trace[0]["pts"], 2400)
        self.assertLessEqual(shot["crop"][0], 400)
        self.assertGreaterEqual(shot["crop"][0] + shot["crop"][2], 550)

    def test_no_editor_coordinates_or_manual_bypass(self):
        for key in ("verified", "take", "crop", "index", "sample", "isolate"):
            with self.assertRaises(ValueError):
                director.validate_intent(
                    dict(self.intent, scenes=[dict(self.s, **{key: "bad"})])
                )

    def test_denies_duplicate_evidence(self):
        with self.assertRaisesRegex(ValueError, "2 eligible"):
            director.compile_intent(self.intent, [self.d, self.d])

    def test_click_in_unchanged_window_requires_same_label_on_pressed_row(self):
        q = dict(self.s, role="click")
        self.frames[0]["rows"] = self.rows
        self.assertIsNone(director.pick(q, self.e))
        self.e["point"] = [710, 445]
        self.assertIsNotNone(director.pick(q, self.e))
        self.assertIsNone(director.pick(dict(q, role="action"), self.e))
        self.frames[0]["rows"] = self.rows * 2
        self.assertIsNone(director.pick(q, self.e))
        self.frames[0]["rows"] = []
        self.assertIsNone(director.pick(q, self.e))

    def test_black_bars_do_not_remove_label_or_unalign_pixels(self):
        im = Image.new("RGB", (140, 100))
        im.paste("white", (15, 0, 137, 100))
        panel = [2, 10, 136, 80]
        rows = [{"box": [20, 20, 110, 44]}]
        self.assertTrue(director.touches_edge(panel, im.size))
        self.assertEqual(director.trim_bars(im, panel, rows), [16, 10, 120, 80])
        rows[0]["box"][0] = 12
        self.assertEqual(director.trim_bars(im, panel, rows), panel)

    def test_only_distinct_submit_cluster(self):
        q = dict(self.s, role="submit")
        repeated = {"text": self.rows[0]["text"], "box": [450, 60, 90, 30]}
        self.assertEqual(director.group(q, [repeated, *self.rows])[0], self.rows[0])
        repeated["box"][1] = 415
        self.assertEqual(director.group(q, [repeated, *self.rows]), [])

    def test_clipped_observation_is_not_proof(self):
        q = {"s": "已完成", "x": -0.002, "y": 0.1, "w": 0.2, "h": 0.05}
        good = {**q, "s": "处理中", "x": 0.25}
        rows = observations.blocks([q, good], 3840, 2160)
        self.assertEqual([r["text"] for r in rows], ["处理中"])

    def test_no_stale_reply(self):
        self.frames[0]["rows"] = self.rows
        self.assertIsNone(director.pick(self.s, self.e))

    def test_no_pending_reply(self):
        self.frames[-1]["pending"] = True
        self.assertIsNone(director.pick(self.s, self.e))

    def test_no_cross_row(self):
        self.assertFalse(director.same_row(self.rows, self.s["quote"]))
        self.rows[1]["box"] = [670, 430, 140, 30]
        self.assertEqual(len(director.same_row(self.rows, self.s["quote"])), 2)

    def test_numeric_boundaries(self):
        self.assertFalse(observations.match("11800元", "1800"))
        self.assertFalse(observations.match("1800.25元", "1800"))
        self.assertTrue(observations.match("1,800元", "1800"))

    def test_draft_not_executed(self):
        self.s["caption"] = "对方已同意，已成交"
        with self.assertRaisesRegex(ValueError, "receipt review"):
            director.validate_intent(self.intent)

    def test_unchanged_receipt(self):
        self.e["kind"] = "unchanged_receipt"
        self.assertIsNone(director.pick(dict(self.s, role="receipt"), self.e))

    def test_no_caption_leakage(self):
        overlay = [
            {"text": "目标1800元", "box": [700, 1990, 600, 80]},
            {"text": "等待确认", "box": [400, 90, 510, 170]},
        ]
        result = visual_review.inspect(
            overlay, {"layout": "proof", "title": "等待确认"}, self.s, "目标1800元"
        )
        self.assertTrue(result["caption"])
        self.assertEqual(result["missing"], self.s["quote"])

    def test_fallback_removes_only_zoom(self):
        cfg = {"shots": [{"id": "trial", "focus": [0.5, 0.5, 2]}]}
        trace = [{"id": "trial", "mark": [4, 4, 40, 60]}]
        bad = {"shots": [{"id": "trial", "missing": ["条件"], "privacy": False}]}
        self.assertEqual(visual_review.repair(cfg, trace, bad), ["trial"])
        self.assertNotIn("focus", cfg["shots"][0])
        self.assertIn("mark", cfg["shots"][0])
        self.assertFalse(visual_review.repair(cfg, trace, bad))

    def test_full_window_is_explicit(self):
        self.s.update(camera="window")
        cfg, trace = director.compile_intent(self.intent, [self.d])
        shot = cfg["shots"][0]
        self.assertEqual(shot["crop"], [0, 0, *self.d["size"]])
        self.assertEqual(shot["crop"], trace[0]["crop"])
        self.assertEqual((shot["layout"], camera.animate(shot, 1)), ("workspace", ""))
        self.s.update(camera="follow")
        with self.assertRaises(ValueError):
            director.compile_intent(self.intent, [self.d])
        self.s.update(role="action", emphasis="detail")
        with self.assertRaises(ValueError):
            director.compile_intent(self.intent, [self.d])

    def test_fit_preserves_the_result_at_both_edges(self):
        for x, y in [(0, 0), (1130, 770), (600, 400)]:
            z, left, top = camera.fit(self.d["size"], [{"box": [x, y, 70, 30]}])
            self.assertTrue(1 < z <= 2.05)
            self.assertTrue(0 <= left <= x and x + 70 <= left + 1200 / z <= 1200)
            self.assertTrue(0 <= top <= y and y + 30 <= top + 800 / z <= 800)

    def test_fixed_link_does_not_cover_evidence(self):
        scene = dict(self.s, camera="window")
        f = {
            "rows": [
                {"text": "https://example.com/doc", "box": [410, 430, 120, 25]},
                {"text": "a/b", "box": [410, 460, 50, 22]},
            ]
        }
        self.assertEqual(len(camera.links(f, self.d["size"])), 1)
        self.assertGreaterEqual(sum(camera.links(f, self.d["size"])[0][1::2]), 482)
        with self.assertRaises(ValueError):
            camera.configure(scene, self.d, self.e, f, self.rows)

    def test_click_uses_native_path_and_never_moves_the_frame_before_press(self):
        event = {"down": 1000, "x": 600, "y": 400}
        points = [
            {"cx": 0.5, "cy": 0.5, "timeMs": ms, "cursorVisible": ms != 900}
            for ms in (0, 900, 1000, 1100)
        ]
        with self.assertRaises(ValueError):
            camera.track(points[:-2], event, 0, 30, self.d["size"])
        self.assertEqual(
            camera.track(points, event, 0, 30, self.d["size"]),
            [[0, 600, 400], [30, 600, 400]],
        )
        for length, expect in [(95, []), (120, [36, 57, 98, 117])]:
            shot = {
                "id": "trial",
                "first": 100,
                "stop": 100 + length,
                "sourceFirst": 0,
                "take": "trial",
                "cues": [{"frame": 130}],
                "motion": True,
                "crop": [0, 0, 1200, 800],
                "camera": {"mode": "follow", "target": [2, 0, 0]},
            }
            with patch("camera.read", return_value=points):
                camera.schedule(shot, event)
            self.assertEqual(shot["camera"]["moves"], expect)
            motion = camera.animate(shot, 1)
            self.assertNotIn(".guide", motion)
            self.assertNotIn("opacity", motion)
            self.assertEqual(motion.count("pan("), 2 if expect else 0)
            if expect:
                self.assertIn("pan(1.200000,", motion)

    def test_follow_can_restore_window_without_changing_click_or_mask(self):
        shot = {
            "id": "trial",
            "camera": {"mode": "follow"},
            "masks": [[2, 2, 4, 4]],
            "index": 7,
        }
        trace = [{"id": "trial"}]
        bad = {"id": "trial", "missing": ["条件"], "privacy": True}

        def repair():
            return visual_review.repair({"shots": [shot]}, trace, {"shots": [bad]})

        self.assertFalse(repair())
        bad["privacy"] = False
        self.assertEqual(repair(), ["trial"])
        self.assertFalse(repair())
        self.assertEqual(
            (shot["index"], shot["masks"], shot["camera"]["mode"]),
            (7, [[2, 2, 4, 4]], "window"),
        )

    def test_retain_unmanaged_file(self):
        with tempfile.TemporaryDirectory() as path:
            root = Path.cwd()
            try:
                os.chdir(path)
                Path("project.json").write_text("old")
                with self.assertRaisesRegex(ValueError, "Preserve"):
                    director.write_project({})
                self.assertEqual(Path("project.json").read_text(), "old")
            finally:
                os.chdir(root)


class MotionReviewCase(unittest.TestCase):
    def setUp(self):
        self.s = {
            "id": "submit",
            "motion": True,
            "first": 0,
            "stop": 135,
            "sourceFirst": 0,
            "evidence": {"pts": 3400},
            "cues": [{"frame": 46}],
            "camera": {
                "mode": "follow",
                "target": [2, 0, 0],
                "path": [[n, 0 if n < 22 else n * 5, n // 30] for n in range(47)],
                "moves": [52, 73, 110, 132],
            },
        }
        self.good = {"ms": 0, "correlation": 0.9}
        self.facts = {
            "samples": 47,
            "clickFrame": 46,
            "cursor": {
                "tipTrace": [[n, 3, 0, 0.86, 0.01] for n in range(47)],
                "ringTrace": [[48, 1], [47, 0.9]],
                "consecutive": 0,
            },
            "zoom": [
                {
                    "span": [52, 73],
                    "tracked": 20,
                    "ratio": 1.8,
                    "reverse": 0,
                    "peak": 0.14,
                }
            ],
            "audio": {
                "mix": self.good,
                "voice": self.good,
                "effect": self.good,
                "effectOnsetMs": 0,
            },
            "caption": {"observed": [1, 108], "expected": [1, 108], "missing": 0},
        }
        self.answer = {
            "frame": 46,
            "reason": "正常",
            "pointer": "ok",
            "click": "ok",
            "zoom": "ok",
            "sync": "ok",
        }

    def test_model_is_bound_to_actual_clip_not_an_edit_script(self):
        for update in [
            {"frame": 135},
            {"frame": False},
            {"pointer": "replace_file"},
            {"args": []},
            {"reason": ""},
        ]:
            with self.assertRaises(ValueError):
                motion_model.validate(self.answer | update, self.s)
        with tempfile.TemporaryDirectory() as d:
            clip = Path(d) / "clip.mp4"
            clip.write_bytes(b"before")
            old = motion_model.identity(clip, "check")
            self.assertNotEqual(old, motion_model.identity(clip, "another event"))
            clip.write_bytes(b"after")
            self.assertNotEqual(old, motion_model.identity(clip, "check"))

    def test_no_external_call_without_explicit_adapter_and_sharing(self):
        from argparse import Namespace

        for v, allowed in [(None, True), (Path("vision.py"), False)]:
            with self.assertRaisesRegex(ValueError, "Sharing"):
                motion_review.review_motion(
                    {}, Namespace(vision=v, share_clips=allowed)
                )
        r = motion_review.assess(self.s, self.facts, None, True)
        self.assertIn("vision-pending", r["issues"])

    def test_detect_split_even_when_visual_reviewer_misses_it(self):
        self.facts["cursor"]["consecutive"] = 3
        self.assertIn(
            "native-pointer",
            motion_review.assess(self.s, self.facts, self.answer, True)["edits"],
        )

    def test_post_click_feedback_is_not_a_second_pointer(self):
        self.answer.update(pointer="split")
        r = motion_review.assess(self.s, self.facts, self.answer, True)
        self.assertEqual(r["conflicts"], ["normal-post-click-ripple"])
        self.assertNotIn("native-pointer", r["edits"])
        self.answer.update(frame=33)
        self.assertIn(
            "pointer-split",
            motion_review.assess(self.s, self.facts, self.answer, True)["issues"],
        )

    def test_trim_only_idle_time_to_keep_reading_window(self):
        r = motion_review.assess(self.s, self.facts, self.answer, True)
        self.assertEqual(r["readFrames"], 8)
        shot = {
            "camera": {"mode": "follow"},
            "lead": 1.55,
            "index": 3,
            "masks": [[1, 2, 15, 10]],
        }
        motion_review.revised(shot, self.s, r)
        self.assertEqual(shot["lead"], 1)
        self.assertTrue(shot["camera"]["gentle"])
        self.assertEqual(shot["masks"], [[1, 2, 15, 10]])
        self.s["camera"]["path"][3][1] = 30
        motion_review.revised(shot, self.s, r)
        self.assertEqual(shot["camera"]["mode"], "window")

    def test_lost_context_reverts_to_full_window(self):
        self.answer.update(zoom="lost_context")
        r = motion_review.assess(self.s, self.facts, self.answer, True)
        shot = {"camera": {"mode": "follow"}, "lead": 1.45}
        motion_review.revised(shot, self.s, r)
        self.assertEqual(shot, {"camera": {"mode": "window"}, "lead": 1.45})

    def test_unverifiable_click_and_speech_cannot_pass(self):
        self.facts["cursor"]["ringTrace"] = []
        self.facts["audio"]["voice"] = None
        self.facts["caption"]["missing"] = 4
        self.facts["audio"]["effect"] = {"ms": 85, "correlation": 0.92}
        r = motion_review.assess(self.s, self.facts, self.answer, True)
        self.assertTrue(
            {
                "click-unconfirmed",
                "voice-unresolved",
                "caption-timing",
                "effect-lag",
            }.issubset(r["issues"])
        )

    def test_audio_correlation_and_drift(self):
        import numpy as np
        from motion_metrics import offset

        wave = np.random.default_rng(9).normal(size=42000)
        measured = offset(np.pad(wave, (7200, 0)), wave, 5000, 26000)
        self.assertEqual(measured["ms"], 150.0)
        self.assertIsNone(offset(wave, np.zeros_like(wave), 5000, 26000))
        row = {"measured": {"audio": {"voice": measured, "mix": measured}}}
        self.assertEqual(motion_review.uniform_delay([row, row]), 150)
        self.assertIsNone(motion_review.uniform_delay([row, {"measured": self.facts}]))

    def test_source_movement_and_abrupt_visual_jump(self):
        from motion_metrics import continuity

        trace = {"tipTrace": [[n, 0, 2, 0.9, 0] for n in range(15)]}
        raw = {n: [n * 3, 0] for n in range(15)}
        self.assertFalse(continuity(trace, raw, 14)["outliers"])
        trace["tipTrace"][9][1] = 100
        self.assertEqual(continuity(trace, raw, 14)["outliers"], [9, 10])

    def test_tiny_clip_does_not_invent_a_ring(self):
        import numpy as np
        from motion_metrics import detect_pointer, guide_pixels

        tile = np.zeros((128, 128, 3), np.uint8)
        self.assertEqual(guide_pixels(tile, 130), 0)
        self.assertIsNone(detect_pointer(tile, 5))
        import cv2

        cv2.circle(tile, (64, 64), 29, (246, 100, 60), 3)
        self.assertGreater(guide_pixels(tile, 29), 0.8)

    def test_weak_flow_does_not_pass_as_smooth_zoom(self):
        self.facts["zoom"][0].update(tracked=3)
        self.assertIn(
            "zoom-unresolved",
            motion_review.assess(self.s, self.facts, self.answer, True)["issues"],
        )
        self.facts["zoom"][0].update(tracked=20, reverse=4)
        self.assertIn(
            "zoom-direction",
            motion_review.assess(self.s, self.facts, self.answer, True)["issues"],
        )


if __name__ == "__main__":
    unittest.main()
