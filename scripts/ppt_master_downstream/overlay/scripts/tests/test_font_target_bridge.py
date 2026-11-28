"""The export target controls concrete Chinese font names in PPTX."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

SCRIPTS_DIR = Path(__file__).resolve().parents[1]
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from svg_to_pptx.drawingml import utils  # noqa: E402
from svg_to_pptx.drawingml.theme_fonts import (  # noqa: E402
    MasterTextStyleSpec,
    load_theme_font_spec_from_pages,
)
from svg_to_pptx.pptx_package.builder import create_pptx_with_native_svg  # noqa: E402

NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}


class FontTargetBridgeTests(unittest.TestCase):
    def test_default_follows_host_and_explicit_target_wins(self) -> None:
        with patch.dict(os.environ, {}, clear=True), patch.object(utils.sys, "platform", "darwin"):
            self.assertEqual(utils.parse_font_family("Arial, PingFang SC", "zh-CN"),
                             {"latin": "Arial", "ea": "PingFang SC"})
            self.assertEqual(utils.parse_font_family("Arial", "zh-CN")["ea"], "PingFang SC")
            self.assertEqual(utils.parse_font_family("微软雅黑, Arial", "zh-CN"),
                             {"latin": "Arial", "ea": "PingFang SC"})
            self.assertEqual(utils.parse_font_family("Arial, Microsoft YaHei", "zh-CN"),
                             {"latin": "Arial", "ea": "PingFang SC"})
            os.environ["PPT_MASTER_FONT_TARGET"] = "windows"
            self.assertEqual(utils.parse_font_family("Arial, PingFang SC", "zh-CN")["ea"],
                             "Microsoft YaHei")
        with patch.dict(os.environ, {}, clear=True), patch.object(utils.sys, "platform", "linux"):
            self.assertEqual(utils.parse_font_family("Arial, PingFang SC", "zh-CN")["ea"],
                             "Microsoft YaHei")
        with patch.dict(os.environ, {"PPT_MASTER_FONT_TARGET": "invalid"}, clear=True):
            with self.assertRaisesRegex(ValueError, "PPT_MASTER_FONT_TARGET"):
                utils.parse_font_family("Arial")

    def test_same_svg_exports_mac_and_windows_typefaces(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            svg = root / "svg_output" / "slide.svg"
            svg.parent.mkdir()
            svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720" '
                'font-family="Arial, PingFang SC" data-pptx-master="m" '
                'data-pptx-master-name="Master" data-pptx-layout="l" '
                'data-pptx-layout-name="Layout">'
                '<text x="100" y="100" font-size="32" fill="#000000">中文 ABC</text>'
                '</svg>', encoding="utf-8",
            )
            for target, expected in (("mac", "PingFang SC"), ("windows", "Microsoft YaHei")):
                with self.subTest(target=target), patch.dict(os.environ, {"PPT_MASTER_FONT_TARGET": target}):
                    output = root / f"{target}.pptx"
                    font_spec = load_theme_font_spec_from_pages(root, "zh-CN")
                    self.assertIsNotNone(font_spec)
                    self.assertTrue(create_pptx_with_native_svg(
                        [svg], output, resource_root=root, verbose=False,
                        use_compat_mode=False,
                        master_text_style_spec=MasterTextStyleSpec(3000, 1800),
                        theme_font_spec=font_spec,
                        primary_language="zh-CN",
                    ))
                    with ZipFile(output) as archive:
                        theme = ET.fromstring(archive.read("ppt/theme/theme1.xml"))
                        slide = ET.fromstring(archive.read("ppt/slides/slide1.xml"))
                    faces = {node.get("typeface") for node in theme.findall(".//a:ea", NS)}
                    self.assertIn(expected, faces)
                    run_faces = {node.get("typeface") for node in slide.findall(".//a:rPr/a:ea", NS)}
                    self.assertTrue(expected in run_faces or "+mn-ea" in run_faces)


if __name__ == "__main__":
    unittest.main()
