from __future__ import annotations

import base64
from contextlib import redirect_stderr, redirect_stdout
import gzip
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
import urllib.error
from unittest.mock import patch
import wave


ROOT = Path(__file__).resolve().parents[2]


def load_script(name: str, relative_path: str):
    path = ROOT / relative_path
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


IMAGE = load_script("ark_image_gen_protocol", "openclaw-skills/ark-image-gen/scripts/volc_image_gen.py")
VIDEO = load_script("ark_video_gen_protocol", "openclaw-skills/ark-video-gen/scripts/volc_video_gen.py")
STT = load_script("ark_stt_protocol", "openclaw-skills/ark-stt/scripts/volc_stt.py")
TTS = load_script("ark_tts_protocol", "openclaw-skills/ark-tts/scripts/volc_tts.py")
SEED_AUDIO = load_script("ark_seed_audio_protocol", "openclaw-skills/ark-seed-audio/scripts/seed_audio.py")
VISION = load_script("ark_vision_protocol", "openclaw-skills/ark-vision/scripts/vision_analyze.py")
ARK_FILE = load_script("ark_file_protocol", "openclaw-skills/ark-file/scripts/ark_file.py")
SEARCH = load_script("ark_search_protocol", "openclaw-skills/ark-search/scripts/web_search.py")
PLUGIN_CLI = load_script("hermes_ark_plugin_cli", "hermes-plugins/hermes-ark-plugin/cli.py")


class SpeechResponse:
    def __init__(self, events: list[dict], *, status_code: int = 200):
        self.events = events
        self.status_code = status_code
        self.headers = {"X-Tt-Logid": "provider-log"}
        self.closed = False

    def iter_content(self, **_options):
        yield "".join(json.dumps(event, ensure_ascii=False) for event in self.events)

    def iter_lines(self, **_options):
        for event in self.events:
            yield json.dumps(event, ensure_ascii=False).encode()

    @property
    def text(self):
        return json.dumps(self.json(), ensure_ascii=False)

    def json(self):
        return self.events[0]

    def close(self):
        self.closed = True


class ArkSkillProtocolTests(unittest.TestCase):
    def test_seed_audio_prompt_only_and_ordered_voices(self) -> None:
        import re

        source = (ROOT / "openclaw-skills/ark-tts/references/seed-tts-2.0-voices.md").read_text(encoding="utf-8")
        catalog = json.loads((ROOT / "openclaw-skills/ark-seed-audio/references/preset-voices.json").read_text(encoding="utf-8"))
        source_rows = re.findall(r"^\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*`([^`]+)`\s*\|\s*([^|]+?)\s*\|$", source, re.M)
        self.assertEqual(
            catalog["voices"],
            [{"scenario": scenario, "name": name, "id": voice_id, "language": language}
             for scenario, name, voice_id, language in source_rows],
        )
        self.assertEqual(SEED_AUDIO.list_voices("云舟")[0]["id"], "zh_male_m191_uranus_bigtts")
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(SEED_AUDIO.main(["--list-voices", "云舟"]), 0)
        self.assertEqual(json.loads(output.getvalue())["voices"][0]["name"], "云舟 2.0")
        effect = SEED_AUDIO.build_payload("雨夜的脚步声。无人声。", [])
        self.assertEqual(effect, {
            "model": "doubao-seed-audio-1-5-261128",
            "content": [{"type": "text", "text": "雨夜的脚步声。无人声。"}],
        })
        scene = SEED_AUDIO.build_payload(
            "@音频1说第一句，@音频2说第二句。",
            ["zh_female_vv_uranus_bigtts", "file://file-v-example"],
        )
        self.assertEqual(scene["content"][1:], [
            {
                "type": "audio_url",
                "audio_url": {"url": "speaker://zh_female_vv_uranus_bigtts"},
                "role": "reference_audio",
            },
            {"type": "audio_url", "audio_url": {"url": "file://file-v-example"}, "role": "reference_audio"},
        ])
        with self.assertRaisesRegex(ValueError, "unknown voice"):
            SEED_AUDIO.build_payload("一句话", ["./voice.wav"])
        with self.assertRaisesRegex(ValueError, "prompt voice labels"):
            SEED_AUDIO.build_payload(
                "只有@音频1说话", ["zh_female_vv_uranus_bigtts", "zh_male_m191_uranus_bigtts"],
            )
        with patch.dict(os.environ, {"ARK_TTS_X_API_KEY": "tts-only"}, clear=True):
            with self.assertRaisesRegex(ValueError, "ARK_API_KEY"):
                SEED_AUDIO.get_api_key()
        with patch.dict(os.environ, {"ARK_API_KEY": "ark-only"}, clear=True):
            self.assertEqual(SEED_AUDIO.get_api_key(), "ark-only")

    def test_seed_audio_invokes_all_four_tasks_and_saves_artifacts(self) -> None:
        text_item = {"type": "text", "text": "音频制作指令"}
        recording = {"type": "audio_url", "audio_url": {"url": "https://example.com/input.wav"}}
        clip = {"type": "video_url", "video_url": {"url": "https://example.com/input.mov"}}
        audio = {"url": "https://example.com/audio.wav"}
        captions = {"format": "jsonl", "url": "https://example.com/subtitles.jsonl"}
        cases = [
            ("text_to_audio", {"content": [text_item]}, {"audios": [audio]}, ["audio"]),
            (
                "reference_to_audio",
                {
                    "content": [text_item, {**clip, "role": "reference_video"},
                                {**recording, "role": "reference_audio"}],
                    "include": ["video_url", "subtitles.jsonl"],
                },
                {"audios": [audio], "subtitles": [captions], "video_url": "https://example.com/video"},
                ["audio", "subtitle", "video"],
            ),
            (
                "audio_separation",
                {"content": [text_item, {**recording, "role": "separate_audio"}]},
                {"audios": [
                    {**audio, "type": "speaker", "description": "dialogue"},
                    {"url": "https://example.com/effects.wav", "type": "sfx", "description": "effects"},
                ]},
                ["audio", "audio"],
            ),
            (
                "video_dubbing",
                {
                    "content": [{**clip, "role": "dubbing_video"}],
                    "dubbing_config": {
                        "target_language": "zh",
                        "glossaries": [{"source": "ModelArk", "target": "ModelArk"}],
                        "dialogue_enhancement": "medium",
                    },
                    "include": ["subtitles.jsonl", "subtitles_source.srt", "video_url"],
                },
                {
                    "audios": [audio], "subtitles": [captions],
                    "subtitles_source": [{"format": "srt", "url": "https://example.com/source.srt"}],
                    "video_url": "https://example.com/dubbed.mov",
                },
                ["audio", "subtitle", "subtitle", "video"],
            ),
            (
                "video_dubbing",
                {
                    "content": [{**clip, "role": "dubbing_video"}],
                    "dubbing_config": {
                        "target_language": "en",
                        "custom_subtitle": {"format": "srt", "url": "tos://bucket/target.srt"},
                    },
                    "include": ["subtitles.srt", "subtitles_source.srt"],
                },
                {"audios": [audio]},
                ["audio"],
            ),
        ]
        for task, payload, content, kinds in cases:
            with self.subTest(task=task), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                request_file = root / "request.json"
                request_file.write_text(json.dumps(payload), encoding="utf-8")
                reply = {
                    "id": "ark-request", "model": SEED_AUDIO.MODEL, "content": content, "output_format": "wav",
                    "audio_config": {"sample_rate": 44100}, "usage": {"duration_ms": 5000, "final_duration_ms": 3500},
                }
                calls = []

                def fetch(request, *, timeout):
                    calls.append((request, timeout))
                    if isinstance(request, str):
                        return io.BytesIO(request.encode())
                    return io.BytesIO(json.dumps(reply).encode())

                stdout = io.StringIO()
                with patch.dict(os.environ, {"ARK_API_KEY": "ark-only"}, clear=True), \
                        patch.object(SEED_AUDIO.urllib.request, "urlopen", side_effect=fetch), redirect_stdout(stdout):
                    args = ["--request-file", str(request_file), "--output-dir", str(root / "outputs")]
                    if task == "text_to_audio":
                        args = ["音频制作指令", "--output", str(root / "voice.wav")]
                    self.assertEqual(SEED_AUDIO.main(args), 0)
                request, timeout = calls[0]
                self.assertEqual(timeout, 900 if task == "video_dubbing" else 300)
                self.assertEqual(request.full_url, "https://ark.cn-beijing.volces.com/api/v3/contents/generations")
                self.assertEqual(request.get_method(), "POST")
                self.assertEqual(request.get_header("Authorization"), "Bearer ark-only")
                self.assertIsNone(request.get_header("X-api-key"))
                sent = json.loads(request.data)
                self.assertEqual(sent, {
                    **payload, "model": SEED_AUDIO.MODEL, "output_format": "wav", "audio_config": {"sample_rate": 44100},
                })
                result = json.loads(stdout.getvalue())
                self.assertEqual(result["task"], task)
                self.assertEqual(result["request_id"], "ark-request")
                self.assertEqual(result["usage"]["final_duration_ms"], 3500)
                self.assertEqual([item["kind"] for item in result["artifacts"]], kinds)
                for artifact, (url, _) in zip(result["artifacts"], calls[1:], strict=True):
                    self.assertIsInstance(url, str)
                    path = Path(artifact["local_path"])
                    self.assertEqual(path.read_bytes(), url.encode())
                    self.assertEqual(artifact["bytes"], len(url))
                if task == "text_to_audio":
                    self.assertEqual(Path(result["local_path"]), root / "voice.wav")
                if task == "reference_to_audio":
                    self.assertEqual(Path(result["artifacts"][-1]["local_path"]).suffix, ".mov")
                if task == "audio_separation":
                    self.assertIsNone(result["local_path"])
                    self.assertEqual([item["track_type"] for item in result["artifacts"]], ["speaker", "sfx"])
                if task == "video_dubbing" and len(kinds) > 1:
                    self.assertEqual(result["artifacts"][2]["channel"], "source")

    def test_seed_audio_constraints_and_external_subtitle_dubbing(self) -> None:
        text_item = {"type": "text", "text": "生成配音"}
        voice = {
            "type": "audio_url",
            "audio_url": {"url": "speaker://zh_female_vv_uranus_bigtts"},
            "role": "reference_audio",
        }
        image = {"type": "image_url", "image_url": {"url": "https://example.com/portrait.png"}, "role": "reference_image"}
        video = {"type": "video_url", "video_url": {"url": "tos://bucket/source.mp4"}, "role": "reference_video"}
        for references in ([image], [video], [voice] * 6, [video, *([voice] * 6)]):
            payload = {"content": [text_item, *references]}
            self.assertEqual(SEED_AUDIO.prepare_payload(payload, None, None), "reference_to_audio")
        with self.assertRaisesRegex(ValueError, "one image"):
            SEED_AUDIO.prepare_payload({"content": [text_item, image, voice]}, None, None)
        with self.assertRaisesRegex(ValueError, "six audio"):
            SEED_AUDIO.prepare_payload({"content": [text_item, *([voice] * 7)]}, None, None)
        with self.assertRaisesRegex(ValueError, "48000"):
            SEED_AUDIO.prepare_payload({"content": [text_item]}, "ogg_opus", 44100)
        dubbing = {
            "content": [{**video, "role": "dubbing_video"}],
            "dubbing_config": {
                "target_language": "en",
                "custom_subtitle": {"format": "srt", "url": "tos://bucket/captions.srt"},
                "dialogue_enhancement": "high",
            },
            "include": ["subtitles.srt", "subtitles_source.srt"],
        }
        self.assertEqual(SEED_AUDIO.prepare_payload(dubbing, None, None), "video_dubbing")
        with self.assertRaisesRegex(ValueError, "target_language must be zh"):
            SEED_AUDIO.prepare_payload({
                **dubbing, "dubbing_config": {"target_language": "fr"},
            }, None, None)
        with self.assertRaisesRegex(ValueError, "exclusive with glossaries"):
            SEED_AUDIO.prepare_payload({
                **dubbing, "dubbing_config": {**dubbing["dubbing_config"], "glossaries": [{"source": "Ark"}]},
            }, None, None)
        with self.assertRaisesRegex(ValueError, "no text"):
            SEED_AUDIO.prepare_payload({**dubbing, "content": [*dubbing["content"], text_item]}, None, None)

    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is required for SRT audio processing")
    def test_external_srt_mutes_delivery_gaps_and_saves_provider_copy(self) -> None:
        subtitle_url = "https://example.com/subtitles.srt?signature=fixture-signature"
        subtitle = b"1\n00:00:00,200 --> 00:00:00,550\nHello\n"
        waveform = io.BytesIO()
        with wave.open(waveform, "wb") as recording:
            recording.setparams((1, 2, 8000, 8000, "NONE", "not compressed"))
            recording.writeframes(b"\x80\x25" * 8000)
        original = waveform.getvalue()
        reply = {"id": "dubbing-request", "content": {"audios": [{"url": "https://example.com/audio.wav"}]}}
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            request_file = parent / "request.json"
            request_file.write_text(json.dumps({
                "content": [{
                    "type": "video_url", "role": "dubbing_video", "video_url": {"url": "https://example.com/video.mp4"},
                }],
                "dubbing_config": {"target_language": "en"},
            }), encoding="utf-8")
            url_file = parent / "subtitles.url"
            url_file.write_text("env:TEST_SUBTITLE_URL\n", encoding="utf-8")
            output = parent / "dub.wav"
            stdout = io.StringIO()
            with patch.object(SEED_AUDIO.urllib.request, "urlopen", side_effect=[
                    io.BytesIO(subtitle), io.BytesIO(json.dumps(reply).encode()), io.BytesIO(original),
                ]) as urlopen, patch.dict(os.environ, {
                    "ARK_API_KEY": "ark-key", "TEST_SUBTITLE_URL": subtitle_url,
                    "PATH": os.environ.get("PATH", os.defpath),
                }, clear=True), redirect_stdout(stdout):
                self.assertEqual(SEED_AUDIO.main([
                    "--request-file", str(request_file), "--subtitle-url-file", str(url_file),
                    "--mute-outside-srt", "--output", str(output),
                ]), 0)
            self.assertEqual(urlopen.call_args_list[0].args[0], subtitle_url)
            provider_request = urlopen.call_args_list[1].args[0]
            self.assertEqual(json.loads(provider_request.data)["dubbing_config"], {
                "target_language": "en", "custom_subtitle": {"format": "srt", "url": subtitle_url},
            })
            self.assertNotIn(subtitle_url, stdout.getvalue())
            result = json.loads(stdout.getvalue())
            self.assertEqual(result["target_language"], "en")
            self.assertEqual(result["subtitle_audio"], {"mode": "mute_outside_srt", "cues": 1})
            self.assertEqual(Path(result["artifacts"][0]["provider_local_path"]).read_bytes(), original)
            self.assertEqual(result["artifacts"][1]["channel"], "input")
            self.assertEqual(Path(result["artifacts"][1]["local_path"]).read_bytes(), subtitle)
            with wave.open(str(output)) as recording:
                self.assertEqual(recording.getnframes(), 8000)
                samples = recording.readframes(8000)
            self.assertEqual(samples[:3200], b"\0" * 3200)
            self.assertEqual(samples[3200:8800], b"\x80\x25" * 2800)
            self.assertEqual(samples[8800:], b"\0" * (16000 - 8800))

    def test_external_srt_provider_error_redacts_private_url(self) -> None:
        url = "https://example.com/subtitles.srt?signature=fixture-signature"
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            request_file = parent / "request.json"
            request_file.write_text(json.dumps({
                "content": [{
                    "type": "video_url", "role": "dubbing_video", "video_url": {"url": "https://example.com/video.mp4"},
                }],
                "dubbing_config": {"target_language": "zh"},
            }), encoding="utf-8")
            url_file = parent / "subtitles.url"
            url_file.write_text(url, encoding="utf-8")
            stderr = io.StringIO()
            with patch.object(SEED_AUDIO, "generate", side_effect=RuntimeError(f"Ark rejected SRT {url}")), \
                    patch.dict(os.environ, {"ARK_API_KEY": "ark-key"}, clear=True), redirect_stderr(stderr):
                self.assertEqual(SEED_AUDIO.main([
                    "--request-file", str(request_file), "--subtitle-url-file", str(url_file),
                    "--output-dir", str(parent),
                ]), 1)
            self.assertEqual(json.loads(stderr.getvalue())["error"], "Ark rejected SRT [REDACTED]")
            self.assertEqual(set(parent.iterdir()), {request_file, url_file})

    def test_seed_audio_download_failure_preserves_existing_output(self) -> None:
        artifacts = SEED_AUDIO.collect_artifacts({
            "content": {
                "audios": [{"url": "https://example.com/clip.wav"}],
                "subtitles": [{"format": "srt", "url": "https://example.com/captions.srt"}],
            },
        }, "wav", ".mp4")
        denied = urllib.error.HTTPError("https://example.com/captions.srt", 403, "expired", None, None)
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            output = parent / "original.wav"
            output.write_bytes(b"original audio")
            with patch.object(SEED_AUDIO.urllib.request, "urlopen", side_effect=[io.BytesIO(b"new audio"), denied]):
                with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
                    SEED_AUDIO.save_artifacts(artifacts, output, parent, 30)
            self.assertEqual(output.read_bytes(), b"original audio")
            self.assertEqual(list(parent.iterdir()), [output])

    def test_hermes_plugin_manifest_and_default_config(self) -> None:
        manifest = (ROOT / "hermes-plugins/hermes-ark-plugin/plugin.yaml").read_text(encoding="utf-8")
        self.assertIn("manifest_version: 2", manifest)
        self.assertIn("api_version: 1", manifest)
        self.assertIn("- tools.override", manifest)
        self.assertNotIn("requires_env:", manifest)
        self.assertNotIn("transcribe_audio\n", manifest)

        plan = PLUGIN_CLI._default_ark_entry(
            "ARK_AGENT_PLAN_API_KEY", backend="ark-agent-plan",
        )["settings"]
        api = PLUGIN_CLI._default_ark_entry(
            "ARK_AGENT_PLAN_API_KEY", backend="ark-api",
        )["settings"]
        self.assertEqual(plan["video_generate"]["model"], "doubao-seedance-2.0-fast")
        self.assertEqual(api["image_generate"]["api_key"], "${ARK_API_KEY}")
        self.assertEqual(api["text_to_speech"]["api_key"], "${ARK_TTS_X_API_KEY}")

        legacy = {
            "plugins": {
                "enabled": ["ark"],
                "entries": {
                    "ark": {
                        "api_key": "${LEGACY_PLAN_KEY}",
                        "allow_tool_override": True,
                        "image_generate": {"model": "custom-seedream"},
                    },
                },
            },
        }
        saved: list[dict] = []
        with patch.object(PLUGIN_CLI, "_load_raw_config_pair", return_value=(legacy, saved.append)):
            PLUGIN_CLI._write_ark_config(
                api_key_env="ARK_AGENT_PLAN_API_KEY",
                voice=None,
                activate_providers=False,
                overwrite=False,
                backend="ark-agent-plan",
            )
        migrated = saved[0]["plugins"]["entries"]["ark"]
        self.assertTrue(migrated["allow_tool_override"])
        self.assertEqual(migrated["settings"]["image_generate"]["model"], "custom-seedream")
        self.assertEqual(migrated["settings"]["text_to_speech"]["api_key"], "${LEGACY_PLAN_KEY}")

    def test_skill_instructions_map_user_backend_wording(self) -> None:
        for skill_name in ("ark-image-gen", "ark-video-gen", "ark-tts", "ark-stt", "ark-vision"):
            text = (ROOT / "openclaw-skills" / skill_name / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("`ARK-API` or `方舟 API` to `--backend ark-api`", text)
            self.assertIn("`ARK-AGENT-PLAN` or `方舟 Agent Plan` to `--backend ark-agent-plan`", text)

    def test_backend_defaults_models_and_credentials(self) -> None:
        modules = (IMAGE, VIDEO, TTS, STT, VISION)
        self.assertTrue(all(module.DEFAULT_BACKEND == "ark-agent-plan" for module in modules))

        self.assertEqual(IMAGE.BACKENDS["ark-agent-plan"], {
            "base_url": "https://ark.cn-beijing.volces.com/api/plan/v3",
            "api_key_env": "ARK_AGENT_PLAN_API_KEY",
            "model": "doubao-seedream-5-0-pro",
        })
        self.assertEqual(IMAGE.BACKENDS["ark-api"], {
            "base_url": "https://ark.cn-beijing.volces.com/api/v3",
            "api_key_env": "ARK_API_KEY",
            "model": "doubao-seedream-5-0-260128",
        })
        self.assertEqual(VIDEO.BACKENDS["ark-agent-plan"]["model"], "doubao-seedance-2.0-fast")
        self.assertEqual(VIDEO.BACKENDS["ark-api"]["model"], "doubao-seedance-2-5-260628")
        self.assertEqual(VISION.BACKENDS["ark-agent-plan"]["model"], "doubao-seed-2.1-lite")
        self.assertEqual(VISION.BACKENDS["ark-api"]["model"], "doubao-seed-2-1-lite-260915")
        self.assertNotIn("doubao-seed-2.0-lite", VISION.BACKEND_MODELS["ark-agent-plan"])
        self.assertNotIn("doubao-seed-2-0-lite-260428", VISION.BACKEND_MODELS["ark-api"])
        self.assertEqual(VIDEO.BACKENDS["ark-api"]["base_url"], "https://ark.cn-beijing.volces.com/api/v3")
        self.assertEqual(VISION.BACKENDS["ark-api"]["base_url"], "https://ark.cn-beijing.volces.com/api/v3")
        self.assertEqual(TTS.RESOURCE_ID, "seed-tts-2.0")
        self.assertEqual(STT.RESOURCE_ID, "volc.seedasr.sauc.duration")
        self.assertEqual(TTS.BACKENDS["ark-api"]["api_key_env"], "ARK_TTS_X_API_KEY")
        self.assertEqual(STT.BACKENDS["ark-api"]["api_key_env"], "ARK_TTS_X_API_KEY")
        self.assertEqual(
            TTS.BACKENDS["ark-api"]["endpoint"],
            "https://openspeech.bytedance.com/api/v3/tts/unidirectional",
        )
        self.assertEqual(
            STT.BACKENDS["ark-api"]["endpoint"],
            "wss://openspeech.bytedance.com/api/v3/sauc/bigmodel_nostream",
        )

        with patch.dict(os.environ, {
            "ARK_AGENT_PLAN_API_KEY": "plan-key",
            "ARK_API_KEY": "ark-key",
            "ARK_TTS_X_API_KEY": "speech-key",
        }, clear=True):
            for module in modules:
                _, plan_key = module.resolve_backend("ark-agent-plan")
                _, api_key = module.resolve_backend("ark-api")
                self.assertEqual(plan_key, "plan-key")
                expected_api_key = "speech-key" if module in (TTS, STT) else "ark-key"
                self.assertEqual(api_key, expected_api_key)

    def test_backend_selection_never_falls_back_to_another_credential(self) -> None:
        with patch.dict(os.environ, {"ARK_API_KEY": "ark-key"}, clear=True):
            with self.assertRaisesRegex(ValueError, "ARK_AGENT_PLAN_API_KEY"):
                IMAGE.resolve_backend("ark-agent-plan")
        with patch.dict(os.environ, {"ARK_AGENT_PLAN_API_KEY": "plan-key"}, clear=True):
            with self.assertRaisesRegex(ValueError, "ARK_API_KEY"):
                VISION.resolve_backend("ark-api")
            with self.assertRaisesRegex(ValueError, "ARK_TTS_X_API_KEY"):
                TTS.resolve_backend("ark-api")

    def test_vision_uses_chat_completions_media_blocks(self) -> None:
        video, video_type = VISION.build_media_content("https://example.com/clip.mp4?token=x")
        self.assertEqual(video_type, "video")
        self.assertEqual(video, {
            "type": "video_url",
            "video_url": {"url": "https://example.com/clip.mp4?token=x"},
        })
        image, image_type = VISION.build_media_content("https://example.com/frame.png")
        self.assertEqual(image_type, "image")
        self.assertEqual(image, {
            "type": "image_url",
            "image_url": {"url": "https://example.com/frame.png"},
        })

        uploaded_image, image_type = VISION.build_media_content("file-image", "image")
        self.assertEqual(image_type, "image")
        self.assertEqual(uploaded_image, {
            "type": "image_url",
            "image_url": {"file_id": "file-image"},
        })
        uploaded_video, video_type = VISION.build_media_content("file-video", "video")
        self.assertEqual(video_type, "video")
        self.assertEqual(uploaded_video, {
            "type": "video_url",
            "video_url": {"file_id": "file-video"},
        })
        uploaded_pdf, pdf_type = VISION.build_media_content("file-pdf", "pdf")
        self.assertEqual(pdf_type, "pdf")
        self.assertEqual(uploaded_pdf, {
            "type": "file",
            "file": {"file_id": "file-pdf"},
        })
        inline_pdf, inline_pdf_type = VISION.build_media_content(
            "data:application/pdf;base64,JVBERi0xLjQ=", "pdf",
        )
        self.assertEqual(inline_pdf_type, "pdf")
        self.assertEqual(inline_pdf, {
            "type": "file",
            "file": {
                "file_data": "data:application/pdf;base64,JVBERi0xLjQ=",
                "filename": "document.pdf",
            },
        })
        remote_pdf, remote_pdf_type = VISION.build_media_content(
            "https://example.com/document.pdf", "pdf",
        )
        self.assertEqual(remote_pdf_type, "pdf")
        self.assertEqual(remote_pdf, {
            "type": "file",
            "file": {"file_url": "https://example.com/document.pdf"},
        })

    def test_ark_file_lifecycle_contract(self) -> None:
        self.assertEqual(ARK_FILE.BASE_URL, "https://ark.cn-beijing.volces.com/api/v3")
        self.assertEqual(ARK_FILE.API_KEY_ENV, "ARK_API_KEY")
        self.assertEqual(ARK_FILE.PURPOSE, "user_data")
        self.assertEqual(ARK_FILE.normalize_list(None), {
            "object": "list",
            "data": [],
            "has_more": False,
        })
        normalized = ARK_FILE.normalize_list({"data": None, "first_id": None})
        self.assertEqual(normalized["data"], [])
        self.assertFalse(normalized["has_more"])
        self.assertIn(".pdf", ARK_FILE.SUPPORTED_EXTENSIONS)
        self.assertIn(".mp4", ARK_FILE.SUPPORTED_EXTENSIONS)
        self.assertNotIn(".html", ARK_FILE.SUPPORTED_EXTENSIONS)
        with self.assertRaisesRegex(ValueError, "file-"):
            ARK_FILE.validate_file_id("not-a-file")
        with self.assertRaisesRegex(ValueError, "1 and 99"):
            ARK_FILE.list_files(after=None, limit=100, order="desc", purpose="user_data", scope_id=None)

    def test_image_size_uses_provider_native_casing(self) -> None:
        self.assertEqual(IMAGE.normalize_size("2k"), "2K")
        self.assertEqual(IMAGE.normalize_size("4K"), "4K")
        self.assertEqual(IMAGE.normalize_size("4:3"), "4:3")
        self.assertEqual(IMAGE.normalize_size("2048X1024"), "2048x1024")
        self.assertEqual(IMAGE.resolve_size("16:9", "3K"), "3K")

        lite = IMAGE.build_payload(
            model="doubao-seedream-5-0-260128",
            prompt="three panels",
            images=[],
            aspect_ratio="16:9",
            resolution="2K",
            count=3,
        )
        self.assertEqual(lite["size"], "2K")
        self.assertIn("画面宽高比为 16:9", lite["prompt"])
        self.assertEqual(lite["sequential_image_generation_options"], {"max_images": 3})
        self.assertNotIn("max_images", lite)
        pro = IMAGE.build_payload(
            model=IMAGE.PRO_MODEL,
            prompt="one panel",
            images=[],
            aspect_ratio="1:1",
            resolution="1.5K",
            count=1,
        )
        self.assertEqual(pro["size"], "1.5K")
        self.assertNotIn("seed", pro)
        self.assertNotIn("sequential_image_generation", pro)
        for backend, model in (("ark-api", IMAGE.FLASH_MODEL), ("ark-agent-plan", IMAGE.PLAN_PRO_MODEL)):
            single = IMAGE.build_payload(
                backend=backend, model=model, prompt="one panel", images=[],
                aspect_ratio="1:1", resolution="1.5K", count=1,
            )
            self.assertNotIn("sequential_image_generation", single)
            with self.assertRaisesRegex(ValueError, "1 to 1"):
                IMAGE.validate_request(backend, model, "2K", 2)
        with self.assertRaisesRegex(ValueError, "1 to 1"):
            IMAGE.validate_request("ark-api", IMAGE.PRO_MODEL, "2K", 2)

        layers = IMAGE.build_payload(
            backend="ark-api",
            model=IMAGE.PRO_MODEL,
            prompt="",
            images=["https://example.com/poster.png"],
            aspect_ratio="1:1",
            resolution="auto",
            count=1,
            layer_decomposition=True,
        )
        self.assertEqual(layers["image"], "https://example.com/poster.png")
        self.assertEqual(layers["size"], "auto")
        self.assertTrue(layers["layer_decomposition"])
        self.assertNotIn("prompt", layers)
        self.assertNotIn("layer_image", layers)
        self.assertNotIn("layer_size", layers)

        with self.assertRaisesRegex(ValueError, "must not exceed 15"):
            IMAGE.validate_request(
                "ark-api",
                "doubao-seedream-5-0-260128",
                "2K",
                3,
                image_count=13,
            )
        self.assertEqual(
            IMAGE.normalize_image_input("https://example.com/reference.png"),
            "https://example.com/reference.png",
        )
        with self.assertRaisesRegex(ValueError, "does not accept Files API file_id"):
            IMAGE.normalize_image_input("file-reference")

    def test_seedream_55_generation_payload_routes_by_backend(self) -> None:
        references = ["https://example.com/subject.png", "https://example.com/style.jpg"]
        for backend, model, dimensions in (
            ("ark-agent-plan", "doubao-seedream-5.5", "2816x1584"),
            ("ark-api", "doubao-seedream-5-5-261028", "3840x2160"),
        ):
            with self.subTest(backend=backend):
                payload = IMAGE.build_payload(
                    backend=backend,
                    model="seedream-5.5",
                    prompt="Use the first subject and the second style",
                    images=references,
                    aspect_ratio="1:1",
                    resolution="2K",
                    count=None,
                    provider_size=dimensions,
                    background="transparent",
                )
                self.assertEqual(payload, {
                    "model": model,
                    "prompt": "Use the first subject and the second style",
                    "image": references,
                    "size": dimensions,
                    "background": "transparent",
                    "output_format": "png",
                    "response_format": "url",
                    "watermark": False,
                })

    def test_seedream_55_validates_model_and_mode_specific_options(self) -> None:
        for options, message in (
            ({"provider_size": "3839x2161"}, "921600 to 8294400"),
            ({"provider_size": "960x959"}, "921600 to 8294400"),
            ({"provider_size": "0x960"}, "aspect ratio"),
            ({"image_count": 11}, "at most 10 reference images"),
            ({"background": "transparent", "output_format": "jpeg"}, "requires PNG"),
            ({"layer_decomposition": True, "image_count": 1, "background": "opaque"}, "Background selection"),
            ({"layer_decomposition": True, "image_count": 2}, "exactly one input image"),
            ({"text_recognition": True}, "requires Seedream 5.5 layer decomposition"),
            ({"web_search": True}, "does not support web search"),
        ):
            with self.subTest(options=options), self.assertRaisesRegex(ValueError, message):
                IMAGE.validate_request("ark-api", "seedream-5.5", "2K", None, **options)
        with self.assertRaisesRegex(ValueError, "1 to 1"):
            IMAGE.validate_request("ark-api", "seedream-5.5", "2K", 2)
        for count in (1, 101):
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, "2 to 100"):
                IMAGE.validate_request(
                    "ark-api", "seedream-5.5", "auto", count, layer_decomposition=True, image_count=1,
                )
        with self.assertRaisesRegex(ValueError, "not supported by backend"):
            IMAGE.validate_request("ark-api", "doubao-seedream-5.5", "2K", None)
        with self.assertRaisesRegex(ValueError, "not supported by backend"):
            IMAGE.validate_request("ark-agent-plan", "doubao-seedream-5-5-261028", "2K", None)
        with self.assertRaisesRegex(ValueError, "921600 to 4624220"):
            IMAGE.validate_request("ark-agent-plan", "seedream-5.5", "2K", None, provider_size="3840x2160")
        with self.assertRaisesRegex(ValueError, "requires Seedream 5.5"):
            IMAGE.validate_request("ark-api", IMAGE.PRO_MODEL, "2K", 1, background="transparent")

    def test_seedream_55_layers_save_base_png_layers_and_ocr(self) -> None:
        jpeg = b"\xff\xd8\xff\xe0jpeg"
        png = b"\x89PNG\r\n\x1a\npng"
        layer_url = "https://example.com/layer.png"
        metadata = {
            "z_index": 1,
            "bounding_box": {"absolute": [10, 20, 90, 50], "normalized": [10, 20, 90, 50]},
            "name": "Title",
            "description": "Green text",
            "text_recognition": {"text": "SEEDREAM", "lines": [{"runs": [{"text": "SEEDREAM"}]}]},
        }
        response = SimpleNamespace(
            status_code=200,
            headers={"x-request-id": "layer-request"},
            json=lambda: {"data": [
                {"url": layer_url, "size": "80x30", "output_format": "png", **metadata},
                {"b64_json": base64.b64encode(jpeg).decode("ascii"), "size": "1024x1024", "z_index": 0},
            ]},
        )
        library = SimpleNamespace(post=None, get=None)
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / "poster.jpg"
            stdout = io.StringIO()
            with patch.dict(os.environ, {
                "ARK_API_KEY": "api-test-key", "ARK_AGENT_PLAN_API_KEY": "plan-test-key",
            }, clear=True), patch.object(IMAGE, "require_requests", return_value=library), \
                    patch.object(library, "post", return_value=response) as post, \
                    patch.object(library, "get", return_value=SimpleNamespace(
                        content=png, headers={"content-type": "image/png"}, raise_for_status=lambda: None,
                    )) as get, redirect_stdout(stdout):
                self.assertEqual(IMAGE.main([
                    "--backend", "ark-api", "--model", "seedream-5.5",
                    "--image", "https://example.com/source.png", "--layer-decomposition",
                    "--max-images", "2", "--text-recognition", "--output-format", "jpeg", "--output", str(base),
                ]), 0)

            self.assertEqual(post.call_args.args[0], "https://ark.cn-beijing.volces.com/api/v3/images/generations")
            self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer api-test-key")
            self.assertEqual(post.call_args.kwargs["json"], {
                "model": "doubao-seedream-5-5-261028",
                "image": "https://example.com/source.png",
                "size": "auto",
                "layer_decomposition": True,
                "layer_decomposition_options": {"max_images": 2, "text_recognition": True},
                "output_format": "jpeg",
                "response_format": "url",
                "watermark": False,
            })
            get.assert_called_once_with(layer_url, timeout=IMAGE.REQUEST_TIMEOUT_SECONDS)
            receipt = json.loads(stdout.getvalue())
            self.assertEqual(receipt["request_id"], "layer-request")
            self.assertEqual(receipt["count"], 2)
            self.assertEqual(Path(receipt["local_path"]), base.resolve())
            self.assertEqual(base.read_bytes(), jpeg)
            layer = base.with_name("poster_2.png")
            self.assertEqual(layer.read_bytes(), png)
            self.assertEqual([image["output_format"] for image in receipt["images"]], ["jpeg", "png"])
            self.assertEqual(receipt["images"][1]["text_recognition"], metadata["text_recognition"])
            self.assertEqual(json.loads(Path(receipt["layers_path"]).read_text()), {"layers": [
                {"path": "poster.jpg", "z_index": 0},
                {"path": "poster_2.png", **metadata},
            ]})

    def test_seedream_55_layer_failure_preserves_existing_files(self) -> None:
        first = {"z_index": 0, "b64_json": base64.b64encode(b"\x89PNG\r\n\x1a\nnew base").decode("ascii")}
        second = {"z_index": 1, "url": "https://example.com/layer.png"}
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / "poster.png"
            base.write_bytes(b"prior result")
            with self.assertRaisesRegex(RuntimeError, "layer indices"):
                IMAGE.save_seedream_55_layers([first, {**second, "z_index": 2}], str(base), 2)
            with patch.object(IMAGE, "save_url", side_effect=OSError("download failed")), \
                    self.assertRaisesRegex(OSError, "download failed"):
                IMAGE.save_seedream_55_layers([first, second], str(base), 2)
            self.assertEqual(base.read_bytes(), b"prior result")
            self.assertEqual(list(base.parent.iterdir()), [base])

    def test_video_settings_and_terminal_states_match_task_contract(self) -> None:
        settings = VIDEO.build_generation_settings(
            resolution="720p",
            aspect_ratio="9:16",
            duration=15,
            generate_audio=True,
        )
        self.assertEqual(settings, {
            "generate_audio": True,
            "resolution": "720p",
            "ratio": "9:16",
            "duration": 15,
            "watermark": False,
        })
        self.assertEqual(VIDEO.TERMINAL_FAILURE_STATUSES, {"failed", "cancelled", "expired"})
        plan_content, plan_settings = VIDEO.build_request(
            backend="ark-agent-plan",
            model="doubao-seedance-2.0-fast",
            prompt="robot waves",
            image_url=None,
            duration=5,
            aspect_ratio="9:16",
            resolution="720p",
            generate_audio=True,
        )
        self.assertEqual(plan_content[0]["text"], "robot waves")
        self.assertEqual(plan_settings, {
            "generate_audio": True,
            "resolution": "720p",
            "ratio": "9:16",
            "duration": 5,
            "watermark": False,
        })
        self.assertNotIn("--dur", plan_content[0]["text"])
        api_content, api_settings = VIDEO.build_request(
            backend="ark-api",
            model="doubao-seedance-2-5-260628",
            prompt="robot waves",
            image_url=None,
            duration=30,
            aspect_ratio="16:9",
            resolution="1080p",
            generate_audio=False,
            output_format="mov",
            return_last_frame=True,
        )
        self.assertEqual(api_content[0]["text"], "robot waves")
        self.assertEqual(api_settings["duration"], 30)
        self.assertEqual(api_settings["resolution"], "1080p")
        self.assertEqual(api_settings["output_format"], "mov")
        self.assertTrue(api_settings["return_last_frame"])
        with self.assertRaisesRegex(ValueError, "resolutions"):
            VIDEO.validate_generation("ark-api", "doubao-seedance-2-0-fast-260128", 5, "1080p")
        with self.assertRaisesRegex(ValueError, "resolutions"):
            VIDEO.validate_generation("ark-api", "doubao-seedance-2-5-260628", 5, "4k")
        VIDEO.validate_generation("ark-agent-plan", "doubao-seedance-2.5", 5, "720p")
        with self.assertRaisesRegex(ValueError, "not supported"):
            VIDEO.validate_generation("ark-agent-plan", "doubao-seedance-2.0", 5, "720p")

    def test_video_material_roles_modes_and_order(self) -> None:
        frames, frame_settings = VIDEO.build_request(
            backend="ark-api",
            model="doubao-seedance-2-5-260628",
            prompt="move from first to last frame",
            first_frame="https://example.com/first.png",
            last_frame="https://example.com/last.png",
            duration=5,
            aspect_ratio="adaptive",
            resolution="720p",
            generate_audio=False,
        )
        self.assertEqual([item.get("role") for item in frames[1:]], ["first_frame", "last_frame"])
        self.assertEqual(frame_settings["ratio"], "adaptive")

        references, reference_settings = VIDEO.build_request(
            backend="ark-api",
            model="doubao-seedance-2-5-260628",
            prompt="use @图像1, @视频1 and @音频1",
            reference_images=["https://example.com/one.png", "https://example.com/two.png"],
            reference_videos=["https://example.com/motion.mp4"],
            reference_audios=["https://example.com/voice.mp3"],
            duration=10,
            aspect_ratio="16:9",
            resolution="1080p",
            generate_audio=True,
            task_type="reference",
        )
        self.assertEqual(
            [(item["type"], item.get("role")) for item in references[1:]],
            [
                ("image_url", "reference_image"),
                ("image_url", "reference_image"),
                ("video_url", "reference_video"),
                ("audio_url", "reference_audio"),
            ],
        )
        self.assertEqual(reference_settings["omni_reference_task_type"], "reference")
        self.assertTrue(reference_settings["generate_audio"])

        with self.assertRaisesRegex(ValueError, "cannot be combined"):
            VIDEO.build_request(
                backend="ark-api",
                model="doubao-seedance-2-5-260628",
                prompt="conflict",
                first_frame="https://example.com/first.png",
                reference_images=["https://example.com/reference.png"],
                duration=5,
                aspect_ratio="adaptive",
                resolution="720p",
                generate_audio=False,
            )
        with self.assertRaisesRegex(ValueError, "requires --aspect-ratio adaptive and --duration -1"):
            VIDEO.validate_generation(
                "ark-api",
                "doubao-seedance-2-5-260628",
                5,
                "720p",
                aspect_ratio="adaptive",
                reference_videos=["https://example.com/edit.mp4"],
                task_type="edit",
            )
        with self.assertRaisesRegex(ValueError, "must be combined"):
            VIDEO.validate_generation(
                "ark-agent-plan",
                "doubao-seedance-2.0-fast",
                5,
                "720p",
                reference_audios=["https://example.com/voice.mp3"],
            )
        with self.assertRaisesRegex(ValueError, "does not accept Files API file_id"):
            VIDEO.normalize_media_input("file-reference", "video")

    def test_video_success_preserves_remote_result_when_download_fails(self) -> None:
        task = SimpleNamespace(
            status="succeeded",
            model="doubao-seedance-2-5-260628",
            content=SimpleNamespace(
                video_url="https://example.com/result.mp4",
                last_frame_url="https://example.com/last.png",
            ),
            duration=7,
            ratio="9:16",
            resolution="1080p",
            generate_audio=True,
            usage={"completion_tokens": 123},
            request_id="request-1",
            output_format="mp4",
        )
        with patch.object(VIDEO, "download_video", side_effect=OSError("offline")):
            result = VIDEO.task_result(
                task,
                backend="ark-api",
                task_id="task-1",
                prompt="compiled prompt",
                requested_model=None,
                output_path=None,
                download_timeout=5,
            )
        self.assertTrue(result["success"])
        self.assertIsNone(result["local_path"])
        self.assertEqual(result["video_url"], "https://example.com/result.mp4")
        self.assertEqual(result["duration"], 7)
        self.assertEqual(result["aspect_ratio"], "9:16")
        self.assertIn("download failed", result["warnings"][0])

    def test_search_enforces_query_and_site_limits(self) -> None:
        sites = "|".join(f"{index}.example" for index in range(1, 21))
        body = SEARCH.build_body(
            "  current docs  ",
            sites=sites,
            block_hosts="one.example|two.example|three.example|four.example|five.example",
            query_rewrite=True,
        )
        self.assertEqual(body["Query"], "current docs")
        self.assertEqual(body["Filter"]["Sites"], sites)
        self.assertEqual(body["QueryControl"], {"QueryRewrite": True})
        self.assertNotIn("QueryRewrite", body["Filter"])
        self.assertNotIn("NeedSummary", body)
        with self.assertRaisesRegex(ValueError, "at most 20"):
            SEARCH.build_body("docs", sites=sites + "|21.example")
        with self.assertRaisesRegex(ValueError, "at most 5"):
            SEARCH.build_body(
                "docs",
                block_hosts="1.example|2.example|3.example|4.example|5.example|6.example",
            )
        with self.assertRaisesRegex(ValueError, "1 to 100"):
            SEARCH.build_body("x" * 101)

    def test_tts_payload_keeps_v3_subtitle_shape(self) -> None:
        payload = TTS.build_payload("hello", "voice-id", "mp3", 24000)
        params = payload["req_params"]
        self.assertEqual(params["speaker"], "voice-id")
        self.assertEqual(params["audio_params"]["format"], "mp3")
        self.assertTrue(params["audio_params"]["enable_subtitle"])
        self.assertTrue(json.loads(params["additions"])["enable_subtitle"])
        self.assertEqual(json.loads(params["additions"])["explicit_language"], "zh-cn")
        english = TTS.build_payload("hello", "voice-id", "mp3", 24000, language="en-US")
        self.assertEqual(json.loads(english["req_params"]["additions"])["explicit_language"], "en")
        self.assertEqual(params["audio_params"]["speed_ratio"], 1.0)
        segment = TTS.words_to_segment({
            "text": "official protocol",
            "words": [
                {"word": "official", "startTime": 0.125, "endTime": 0.5},
                {"word": " protocol", "startTime": 0.5, "endTime": 1.25},
            ],
        }, 0)
        self.assertEqual(segment["start_time_ms"], 125)
        self.assertEqual(segment["end_time_ms"], 1250)

    def test_tts_2_old_commands_keep_agent_plan_and_direct_requests(self) -> None:
        for backend, flags, segment, key in (
            ("ark-agent-plan", [], "/plan", "plan-key"),
            ("ark-api", ["--backend", "ark-api"], "", "speech-key"),
        ):
            with self.subTest(backend=backend), tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "old.mp3"
                response = SpeechResponse([
                    {"code": 0, "data": base64.b64encode(b"legacy audio").decode()},
                    {"code": 0, "sentence": {"text": "旧", "words": [{"word": "旧", "startTime": 0, "endTime": 0.5}]}},
                    {"code": 20000000},
                ])
                captured = []

                def post(url, **options):
                    captured.append((url, options))
                    return response

                stdout = io.StringIO()
                with patch.dict(os.environ, {
                    "ARK_AGENT_PLAN_API_KEY": "plan-key", "ARK_TTS_X_API_KEY": "speech-key",
                }, clear=True), patch.dict(sys.modules, {"requests": SimpleNamespace(post=post)}), redirect_stdout(stdout):
                    self.assertEqual(TTS.main(["旧", *flags, "--output", str(output)]), 0)
                [(url, options)] = captured
                self.assertEqual(url, f"https://openspeech.bytedance.com/api/v3{segment}/tts/unidirectional")
                self.assertEqual(options["headers"]["X-Api-Key"], key)
                self.assertEqual(options["headers"]["X-Api-Resource-Id"], "seed-tts-2.0")
                self.assertEqual(options["json"], TTS.build_payload("旧", TTS.DEFAULT_VOICE, "mp3", 24000))
                self.assertTrue(response.closed)
                payload = json.loads(stdout.getvalue())
                self.assertEqual(payload["backend"], backend)
                self.assertEqual(payload["resource_id"], "seed-tts-2.0")
                self.assertEqual(output.read_bytes(), b"legacy audio")
                self.assertEqual(json.loads(Path(payload["transcript_path"]).read_text())[0]["end_time_ms"], 500)

    def test_tts_3_direct_sends_instructions_and_saves_word_timestamps(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "new.mp3"
            options_file = Path(directory) / "tts-options.json"
            options_file.write_text(json.dumps({
                "voice_settings": {"volume": 1.1, "pitch": -1, "instructions": ["Original instruction"]},
                "pronunciation_dictionary": {"tone": ["Ark/Model Ark"]},
                "output_format": {"bit_rate": 64000},
                "enable_markdown_filter": True,
                "silence_duration": 350,
            }), encoding="utf-8")
            response = SpeechResponse([
                {"event": "ready", "session_id": "session"},
                {"event": "audio", "audio": base64.b64encode(b"audio-").decode()},
                {"event": "alignment", "text": "Hello Ark", "words": [
                    {"word": "Hello", "startTime": 0.08, "endTime": 0.16},
                    {"word": "Ark", "startTime": 0.36, "endTime": 0.44},
                ]},
                {"event": "audio", "audio": base64.b64encode(b"bytes").decode()},
                {"event": "final", "is_final": True, "reason": "TTS_STREAM_FINAL_REASON_CLOSED"},
            ])
            captured = []

            def post(url, **options):
                captured.append((url, options))
                return response

            stdout = io.StringIO()
            with patch.dict(os.environ, {"ARK_TTS_X_API_KEY": "speech-key"}, clear=True), \
                    patch.dict(sys.modules, {"requests": SimpleNamespace(post=post)}), redirect_stdout(stdout):
                self.assertEqual(TTS.main([
                    "Hello Ark", "--model", "doubao-seed-tts-3.0", "--language", "en", "--timestamps",
                    "--instruction", "Speak calmly", "--instruction", "Read as a narrator",
                    "--speed", "1.15", "--options-file", str(options_file), "--output", str(output),
                ]), 0)
            [(url, options)] = captured
            self.assertEqual(url, "https://voice.cn-beijing.volces.com/api/v3/text-to-speech/"
                                  "multi_female_tuanzi_v3_uranus_bigtts/streaming")
            self.assertEqual(options["headers"]["X-Api-Key"], "speech-key")
            self.assertIn("X-Request-Id", options["headers"])
            self.assertNotIn("X-Api-Resource-Id", options["headers"])
            self.assertTrue(options["stream"])
            self.assertFalse(options["allow_redirects"])
            self.assertEqual(options["json"], {
                "model_id": "doubao-seed-tts-3.0", "text": "Hello Ark", "language_code": "en",
                "voice_settings": {
                    "volume": 1.1, "pitch": -1, "speed": 1.15, "instructions": ["Speak calmly", "Read as a narrator"],
                },
                "pronunciation_dictionary": {"tone": ["Ark/Model Ark"]},
                "output_format": {"format": "mp3", "sample_rate": 24000, "bit_rate": 64000},
                "enable_subtitle": True, "enable_markdown_filter": True, "silence_duration": 350,
            })
            self.assertTrue(response.closed)
            result = json.loads(stdout.getvalue())
            self.assertEqual(result["backend"], "ark-api")
            self.assertEqual(result["model"], "doubao-seed-tts-3.0")
            self.assertIsNone(result["resource_id"])
            self.assertEqual(output.read_bytes(), b"audio-bytes")
            transcript = json.loads(Path(result["transcript_path"]).read_text())
            self.assertEqual(transcript, [{
                "id": 0, "text": "Hello Ark", "start_time_ms": 80, "end_time_ms": 440,
                "words": [
                    {"text": "Hello", "start_time_ms": 80, "end_time_ms": 160},
                    {"text": "Ark", "start_time_ms": 360, "end_time_ms": 440},
                ],
            }])

    def test_tts_3_ssml_and_format_options(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            ssml = Path(directory) / "script.ssml"
            ssml.write_text("<speak>你好</speak>", encoding="utf-8")
            args = SimpleNamespace(
                options_file=None, ssml_file=ssml, text=None, language=None, timestamps=False,
                format="ogg_opus", sample_rate=None, speed=None, instruction=None,
            )
            payload = TTS.build_tts_3_payload(args)
            self.assertEqual(payload, {
                "model_id": "doubao-seed-tts-3.0", "ssml": "<speak>你好</speak>",
                "language_code": "zh", "enable_subtitle": False,
                "output_format": {"format": "ogg_opus", "sample_rate": 48000},
            })
            args.sample_rate = 24000
            with self.assertRaisesRegex(ValueError, "48000"):
                TTS.build_tts_3_payload(args)

    def test_tts_3_rejects_agent_plan_before_reading_credentials(self) -> None:
        stderr = io.StringIO()
        with patch.object(TTS, "resolve_backend") as resolve_backend, redirect_stderr(stderr):
            with self.assertRaises(SystemExit):
                TTS.main(["你好", "--model", "doubao-seed-tts-3.0", "--backend", "ark-agent-plan"])
        resolve_backend.assert_not_called()
        self.assertIn("requires --backend ark-api", stderr.getvalue())

    def test_tts_rejects_other_languages_before_reading_credentials(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            options_file = Path(directory) / "options.json"
            options_file.write_text('{"language_code":"auto"}', encoding="utf-8")
            for bad_flags in (
                ["--language", "fr"],
                ["--model", TTS.TTS_3_MODEL, "--language", "zh-CN-x-sichuan"],
                ["--model", TTS.TTS_3_MODEL, "--options-file", str(options_file)],
            ):
                with self.subTest(flags=bad_flags):
                    stderr = io.StringIO()
                    with patch.object(TTS, "resolve_backend") as resolve_backend, redirect_stderr(stderr):
                        self.assertEqual(TTS.main(["你好", *bad_flags]), 2)
                    resolve_backend.assert_not_called()
                    self.assertIn("language must be zh", json.loads(stderr.getvalue())["error"])

    def test_tts_3_failure_does_not_publish_partial_audio(self) -> None:
        audio = {"event": "audio", "audio": base64.b64encode(b"partial audio").decode()}
        failed_events = [
            (200, [audio, {"event": "error", "error": {
                "code": "invalid_parameters", "message": "Unsupported language_code", "request_id": "server-req",
            }}], "invalid_parameters"),
            (400, [{"event": "error", "error": {"code": "invalid_parameters", "message": "Provider validation"}}],
             "HTTP 400: invalid_parameters"),
            (200, [audio], "without a successful final"),
            (200, [{"event": "audio", "audio": "%%%"}], "invalid Base64"),
            (200, [audio, {"event": "final", "is_final": True, "reason": "TTS_STREAM_FINAL_REASON_FLUSHED"}],
             "unexpected TTS 3.0 final"),
        ]
        for status, frames, error in failed_events:
            with self.subTest(error=error), tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "existing.mp3"
                output.write_bytes(b"existing audio")
                response = SpeechResponse(frames, status_code=status)
                stdout = io.StringIO()
                stderr = io.StringIO()
                with patch.dict(os.environ, {"ARK_TTS_X_API_KEY": "speech-key"}, clear=True), \
                        patch.dict(sys.modules, {"requests": SimpleNamespace(post=lambda *a, **kw: response)}), \
                        redirect_stdout(stdout), redirect_stderr(stderr):
                    self.assertEqual(TTS.main(["你好", "--model", TTS.TTS_3_MODEL, "--output", str(output)]), 1)
                self.assertTrue(response.closed)
                self.assertFalse(stdout.getvalue())
                self.assertIn(error, json.loads(stderr.getvalue())["error"])
                self.assertIn("log_id=provider-log", stderr.getvalue())
                self.assertEqual(output.read_bytes(), b"existing audio")
                self.assertEqual(list(Path(directory).iterdir()), [output])

    def test_stt_receives_while_audio_is_still_being_sent(self) -> None:
        class FakeWebSocket:
            def __init__(self) -> None:
                self.send_count = 0
                self.recv_count = 0
                self.receiver_waiting = threading.Event()
                self.audio_sent = threading.Event()

            def send_binary(self, _message: bytes) -> None:
                self.send_count += 1
                if self.send_count > 1:
                    if not self.receiver_waiting.wait(timeout=1):
                        raise AssertionError("audio was sent before the response reader started")
                    self.audio_sent.set()

            def recv(self) -> bytes:
                self.recv_count += 1
                if self.recv_count == 1:
                    return b"ack"
                self.receiver_waiting.set()
                if not self.audio_sent.wait(timeout=1):
                    raise AssertionError("response reader did not overlap audio sending")
                return b"final"

        def parse(raw: bytes):
            if raw == b"ack":
                return {"code": 0, "is_last_package": False, "payload": None}
            return {
                "code": 0,
                "is_last_package": True,
                "payload": {"result": {"text": "verified"}, "audio_info": {"duration": 1}},
            }

        ws = FakeWebSocket()
        with patch.object(STT, "parse_response", side_effect=parse):
            transcript, payload = STT.transcribe_stream(
                ws,
                b"x" * 640,
                audio_format="pcm",
                codec="raw",
                sample_rate=16000,
                segment_duration_ms=200,
                timeout_seconds=2,
            )

        self.assertEqual(transcript, "verified")
        self.assertEqual(payload["audio_info"]["duration"], 1)

    def test_stt_handshake_uses_new_console_request_headers(self) -> None:
        headers = STT.build_connection_headers(
            "speech-key",
            "67ee89ba-7050-4c04-a3d7-ac61a63499b3",
        )
        self.assertEqual(headers, [
            "X-Api-Resource-Id: volc.seedasr.sauc.duration",
            "X-Api-Request-Id: 67ee89ba-7050-4c04-a3d7-ac61a63499b3",
            "X-Api-Sequence: -1",
            "X-Api-Key: speech-key",
        ])

    def test_stt_initial_frame_uses_requested_language(self) -> None:
        for language in (None, "zh-CN", "en-US"):
            with self.subTest(language=language):
                frame = STT.full_request(1, "wav", "raw", 16000, language)
                request = json.loads(gzip.decompress(frame[12:]))
                if language is None:
                    self.assertNotIn("language", request["audio"])
                else:
                    self.assertEqual(request["audio"]["language"], language)
                self.assertNotIn("language", request["request"])
        with self.assertRaisesRegex(ValueError, "language must be zh-CN"):
            STT.full_request(1, "wav", "raw", 16000, "fr-FR")

    def test_stt_chunks_pcm_by_audio_duration(self) -> None:
        one_second_pcm = b"\x00" * (16000 * 2)
        chunks, packet_durations_ms = STT.chunk_audio(
            one_second_pcm,
            audio_format="pcm",
            sample_rate=16000,
            segment_duration_ms=200,
        )
        self.assertEqual(len(chunks), 5)
        self.assertTrue(all(len(chunk) == 6400 for chunk in chunks))
        self.assertEqual(packet_durations_ms, [200] * 5)

    def test_stt_reads_mp3_frame_duration(self) -> None:
        # MPEG-2 Layer III, 64 kbps, 16 kHz: 288 bytes and 36 ms per frame.
        frame = bytes.fromhex("fff38800") + (b"\x00" * 284)
        duration_ms = STT.mp3_duration_ms(frame * 10)
        self.assertAlmostEqual(duration_ms, 10 * 576 * 1000 / 16000, places=5)

        chunks, packet_durations_ms = STT.chunk_audio(
            frame * 10,
            audio_format="mp3",
            sample_rate=16000,
            segment_duration_ms=200,
        )
        self.assertEqual([len(chunk) for chunk in chunks], [len(frame) * 5] * 2)
        self.assertEqual(packet_durations_ms, [180, 180])

    def test_stt_rejects_unsupported_sample_rates(self) -> None:
        frame_44100 = bytes.fromhex("fffb9000") + (b"\x00" * 413)
        with self.assertRaisesRegex(ValueError, "16000"):
            STT.mp3_duration_ms(frame_44100)
        with self.assertRaisesRegex(ValueError, "16000"):
            STT.chunk_audio(b"\x00" * 48000, audio_format="pcm", sample_rate=24000)

    def test_stt_groups_ogg_pages_by_granule_duration(self) -> None:
        pre_skip = 312

        def page(granule: int, payload: bytes) -> bytes:
            header = bytearray(27)
            header[:4] = b"OggS"
            header[6:14] = granule.to_bytes(8, "little")
            header[26] = 1
            return bytes(header) + bytes([len(payload)]) + payload

        opus_head = b"OpusHead" + b"\x01\x01" + pre_skip.to_bytes(2, "little") + b"\x00" * 7
        data = b"".join([
            page(0, opus_head),
            page(pre_skip + 4800, b"a"),
            page(pre_skip + 9600, b"b"),
            page(pre_skip + 14400, b"c"),
        ])
        chunks, packet_durations_ms = STT.chunk_audio(
            data,
            audio_format="ogg",
            sample_rate=16000,
            segment_duration_ms=200,
        )
        self.assertEqual(len(chunks), 2)
        self.assertEqual(packet_durations_ms, [200, 100])
        self.assertEqual(b"".join(chunks), data)


if __name__ == "__main__":
    unittest.main()
