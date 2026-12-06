import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from audit_game_specific_assumptions import _audit  # noqa: E402


class AuditGameSpecificAssumptionsTests(unittest.TestCase):
    def test_audit_detects_keyword_categories(self):
        with tempfile.TemporaryDirectory() as temp:
            file_path = pathlib.Path(temp) / "sample.lua"
            file_path.write_text(
                """
                local status = \"egg hatch\"
                local flow = \"combat weapon reload\"
                local prompt = \"shop currency quest\"
                """,
                encoding="utf-8",
            )
            payload = _audit([file_path])

        self.assertEqual(payload["summary"]["filesScanned"], 1)
        self.assertGreater(payload["summary"]["matchCount"], 0)
        self.assertGreater(payload["summary"]["categoryCounts"]["egg_hatching"], 0)
        self.assertGreater(payload["summary"]["categoryCounts"]["combat"], 0)
        self.assertGreater(payload["summary"]["categoryCounts"]["economy"], 0)


if __name__ == "__main__":
    unittest.main()
