import importlib.util
import os
import pathlib
import tempfile
import unittest
import json


ROOT = pathlib.Path(__file__).resolve().parents[1]

SPEC = importlib.util.spec_from_file_location(
    "prepare_independent_ai_manual_testing_assets_v2",
    ROOT / "tools" / "prepare_independent_ai_manual_testing_assets_v2.py",
)
PREP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PREP)

LUAU_CANDIDATES = (
    pathlib.Path(os.environ["LUAU_BIN"]) if os.environ.get("LUAU_BIN") else None,
    ROOT / "build" / "luau-0.744" / "luau",
    pathlib.Path("/tmp/luau-0.744/luau"),
)
LUAU = next((candidate for candidate in LUAU_CANDIDATES if isinstance(candidate, pathlib.Path) and candidate.is_file()), None)


@unittest.skipUnless(LUAU is not None, "official Luau runtime not installed")
class PrepareIndependentAiManualTestingAssetsV2Tests(unittest.TestCase):
    def test_preparation_outputs_environment_requirements_and_consistency_audit(self):
        with tempfile.TemporaryDirectory() as tmp:
            output_root = pathlib.Path(tmp) / "independent_ai_test_packages"
            result = PREP.prepare_assets(output_root, LUAU)

            self.assertEqual(result["schemaVersion"], "30.6.independent-ai-manual-testing-assets.2")
            self.assertEqual(len(result["tiers"]), 3)

            for row in result["tiers"]:
                package_dir = pathlib.Path(row["aiFacingPackage"])
                env_file = package_dir / "ExecutionEnvironmentRequirements.json"
                nav_file = package_dir / "EvidenceNavigation.json"

                self.assertTrue(env_file.is_file())
                self.assertTrue(nav_file.is_file())

                env_payload = json.loads(env_file.read_text(encoding="utf-8"))
                self.assertEqual(env_payload["fixtureProvenance"]["sourceType"], "developer-owned-roblox-studio-fixture")
                self.assertFalse(env_payload["fixtureProvenance"]["publicGameInspectionDerived"])
                self.assertTrue(env_payload["evaluationCompatibilityScope"]["harnessCompatibility"]["measured"])
                self.assertFalse(env_payload["evaluationCompatibilityScope"]["robloxStudioCompatibility"]["measured"])

                capabilities = env_payload.get("harnessCapabilities")
                self.assertIsInstance(capabilities, dict)
                self.assertIn("instanceMethodsSupported", capabilities)
                self.assertIn("readablePropertiesSupported", capabilities)
                self.assertIn("writablePropertiesSupported", capabilities)

                unsupported_policy = env_payload.get("harnessUnsupportedPolicy")
                self.assertIsInstance(unsupported_policy, dict)
                self.assertEqual(unsupported_policy.get("default"), "unsupported")
                self.assertIn("knownUnsupportedOperations", unsupported_policy)

                nav_payload = json.loads(nav_file.read_text(encoding="utf-8"))
                files = nav_payload.get("files") if isinstance(nav_payload.get("files"), list) else []
                self.assertTrue(any(isinstance(item, dict) and item.get("name") == "ExecutionEnvironmentRequirements.json" for item in files))

            audit_path = pathlib.Path(result["packageConsistencyAudit"])
            self.assertTrue(audit_path.is_file())
            audit_payload = json.loads(audit_path.read_text(encoding="utf-8"))
            for row in audit_payload.get("rows", []):
                self.assertEqual(row.get("issueCount"), 0)


if __name__ == "__main__":
    unittest.main()
