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
            self.assertTrue((package_dir / "RequirementEvaluationMatrix.json").is_file())
            self.assertTrue((package_dir / "GenerationInstructions.md").is_file())

            manifest = json.loads((package_dir / "PackageManifest.json").read_text())
            self.assertEqual(manifest["architectureId"], "resource-management")
            self.assertIn("verificationBoundaries", manifest)

            requirements = json.loads((package_dir / "SupportedRequirements.json").read_text())
            supported = [item for item in requirements if item.get("status") == "supported"]
            self.assertTrue(any(item.get("classification") == "verified" for item in requirements))
            self.assertTrue(any(item.get("classification") == "unavailable" for item in requirements))
            self.assertGreater(len(supported), 0)
            self.assertTrue(all(item.get("acceptanceCriteriaRefs") for item in supported))
            self.assertTrue(all(item.get("dependencyRefs") for item in supported))
            self.assertTrue(all(isinstance(item.get("expectedOutcome"), dict) for item in supported))

            acceptance = json.loads((package_dir / "FunctionalAcceptanceCriteria.json").read_text())
            self.assertTrue(all(isinstance(item.get("requirementRefs"), list) for item in acceptance if item.get("id") != "accept-fail-closed"))

            matrix = json.loads((package_dir / "RequirementEvaluationMatrix.json").read_text())
            matrix_ids = {item.get("requirementId") for item in matrix}
            self.assertTrue(set(item.get("id") for item in requirements).issubset(matrix_ids))

            instructions = (package_dir / "GenerationInstructions.md").read_text(encoding="utf-8")
            self.assertIn("Requirement checklist:", instructions)
            self.assertIn("RequirementEvaluationMatrix.json", instructions)


if __name__ == "__main__":
    unittest.main()
