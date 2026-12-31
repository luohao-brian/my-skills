"""Public packaging must keep cloud access opt-in without changing the source."""

import runpy
import tempfile
import unittest
from pathlib import Path

STAGE = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "stage-public-skills.py")
)


class PublicEntryTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "SKILL.md"

    def test_cloud_entry_requires_an_explicit_request(self):
        self.path.write_text(
            "---\nname: ark-cua\ndescription: Use a cloud desktop if local tools fail.\n"
            "version: 1.0\n---\n\n# Cloud desktop\n\nRun the CLI.\n"
        )
        restrict = STAGE["restrict_cua_entry"]
        restrict(self.path)
        result = self.path.read_text()
        front, body = result.split("\n---\n")
        self.assertNotIn("if local tools fail", front)
        self.assertIn("explicitly requests", front)
        self.assertIn("local tools by default", front)
        self.assertIn("version: 1.0", front)
        self.assertLess(
            body.index("skip even availability checks"), body.index("Run the CLI")
        )
        restrict(self.path)
        self.assertEqual(self.path.read_text(), result)

    def test_unknown_entry_format_needs_review(self):
        original = "---\nname: ark-cua\ndescription: |\n  New trigger\n---\n\n# Cloud\n"
        self.path.write_text(original)
        with self.assertRaises(ValueError):
            STAGE["restrict_cua_entry"](self.path)
        self.assertEqual(self.path.read_text(), original)


if __name__ == "__main__":
    unittest.main()
