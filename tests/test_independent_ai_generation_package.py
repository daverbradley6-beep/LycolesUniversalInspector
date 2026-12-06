import importlib.util
import json
import pathlib
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "independent_ai_generation_package",
    ROOT / "tools" / "independent_ai_generation_package.py",
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class IndependentAIGenerationPackageTests(unittest.TestCase):
    def test_build_single_architecture_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "packages"
            result = MODULE.build_packages(out, architecture_id="resource-management")
            self.assertEqual(result["count"], 1)
            package_dir = out / "resource-management"
            self.assertTrue((package_dir / "PackageManifest.json").is_file())
            self.assertTrue((package_dir / "InspectionEvidence.json").is_file())
            self.assertTrue((package_dir / "EvidenceNavigation.json").is_file())
            self.assertTrue((package_dir / "InterfaceContracts.json").is_file())
            self.assertTrue((package_dir / "StateTransitionContracts.json").is_file())
            self.assertTrue((package_dir / "SupportedRequirements.json").is_file())
            self.assertTrue((package_dir / "DependenciesAndPrerequisites.json").is_file())
            self.assertTrue((package_dir / "FunctionalAcceptanceCriteria.json").is_file())
            self.assertTrue((package_dir / "GenerationInstructions.md").is_file())

            manifest = json.loads((package_dir / "PackageManifest.json").read_text())
            self.assertEqual(manifest["architectureId"], "resource-management")
            self.assertIn("verificationBoundaries", manifest)

            requirements = json.loads((package_dir / "SupportedRequirements.json").read_text())
            self.assertTrue(any(item.get("classification") == "verified" for item in requirements))
            self.assertTrue(any(item.get("classification") == "unavailable" for item in requirements))


if __name__ == "__main__":
    unittest.main()
