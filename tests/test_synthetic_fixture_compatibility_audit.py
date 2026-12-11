import importlib.util
import json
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

    def test_audit_flags_semantic_capability_omissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            output_root = pathlib.Path(tmp) / "independent_ai_test_packages"
            PREP.prepare_assets(output_root, LUAU)
            package_dir = output_root / "ai_facing_packages" / "simple-resource-management"
            env_path = package_dir / "ExecutionEnvironmentRequirements.json"
            payload = json.loads(env_path.read_text(encoding="utf-8"))

            capabilities = payload.get("harnessCapabilities") if isinstance(payload.get("harnessCapabilities"), dict) else {}
            readable = capabilities.get("readablePropertiesSupported") if isinstance(capabilities.get("readablePropertiesSupported"), list) else []
            writable = capabilities.get("writablePropertiesSupported") if isinstance(capabilities.get("writablePropertiesSupported"), list) else []
            capabilities["readablePropertiesSupported"] = [item for item in readable if item != "Triggered"]
            capabilities["writablePropertiesSupported"] = [item for item in writable if item != "Value"]

            env_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")

            audit = AUDIT.audit_packages(output_root / "ai_facing_packages")
            simple_row = next(row for row in audit["rows"] if str(row.get("package", "")).endswith("simple-resource-management"))

            self.assertFalse(simple_row["allChecksPassed"])
            self.assertGreater(simple_row.get("semanticIssueCount", 0), 0)
            text = "\n".join(simple_row.get("issues") or [])
            self.assertIn("ProximityPrompt.Triggered", text)
            self.assertIn("Value write", text)



if __name__ == "__main__":
    unittest.main()
