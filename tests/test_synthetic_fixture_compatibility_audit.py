import importlib.util
import os
import pathlib
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]

PREP_SPEC = importlib.util.spec_from_file_location(
    "prepare_independent_ai_manual_testing_assets_v2",
    ROOT / "tools" / "prepare_independent_ai_manual_testing_assets_v2.py",
)
PREP = importlib.util.module_from_spec(PREP_SPEC)
PREP_SPEC.loader.exec_module(PREP)

AUDIT_SPEC = importlib.util.spec_from_file_location(
    "synthetic_fixture_compatibility_audit",
    ROOT / "tools" / "synthetic_fixture_compatibility_audit.py",
)
AUDIT = importlib.util.module_from_spec(AUDIT_SPEC)
AUDIT_SPEC.loader.exec_module(AUDIT)

LUAU_CANDIDATES = (
    pathlib.Path(os.environ["LUAU_BIN"]) if os.environ.get("LUAU_BIN") else None,
    ROOT / "build" / "luau-0.744" / "luau",
    pathlib.Path("/tmp/luau-0.744/luau"),
)
LUAU = next((candidate for candidate in LUAU_CANDIDATES if isinstance(candidate, pathlib.Path) and candidate.is_file()), None)


@unittest.skipUnless(LUAU is not None, "official Luau runtime not installed")
class SyntheticFixtureCompatibilityAuditTests(unittest.TestCase):
    def test_audit_passes_for_generated_packages(self):
        with tempfile.TemporaryDirectory() as tmp:
            output_root = pathlib.Path(tmp) / "independent_ai_test_packages"
            result = PREP.prepare_assets(output_root, LUAU)
            packages_root = output_root / "ai_facing_packages"

            audit = AUDIT.audit_packages(packages_root)
            self.assertTrue(audit["overallPass"])
            self.assertEqual(audit["issueCount"], 0)
            self.assertEqual(len(audit["rows"]), len(result["tiers"]))

            for row in audit["rows"]:
                self.assertTrue(row["allChecksPassed"])
                self.assertEqual(row["issueCount"], 0)


if __name__ == "__main__":
    unittest.main()
