import importlib.util
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE = ROOT / "tools" / "generation_quality_benchmark.py"
SPEC = importlib.util.spec_from_file_location("generation_quality_benchmark", SOURCE)
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)


class GenerationQualityBenchmarkTests(unittest.TestCase):
    def test_fixture_catalog_covers_required_system_categories(self):
        fixtures = MODULE.benchmark_architectures()
        categories = {item["category"] for item in fixtures}
        self.assertEqual(len(fixtures), 12)
        self.assertEqual(
            categories,
            {
                "resource management",
                "progression",
                "inventory",
                "shops and upgrades",
                "quests",
                "navigation",
                "combat mechanics",
                "abilities",
                "character state",
                "user interfaces",
                "event-driven systems",
                "complex interconnected gameplay systems",
            },
        )

    def test_benchmark_result_schema_and_metrics(self):
        result = MODULE.benchmark()
        self.assertEqual(result["schemaVersion"], MODULE.SCHEMA_VERSION)
        self.assertEqual(result["aggregate"]["architectureCount"], 12)
        for key in (
            "functionality",
            "completeness",
            "accuracy",
            "reliability",
            "compatibility",
            "codeQuality",
        ):
            self.assertIn(key, result["aggregate"])
            self.assertGreaterEqual(result["aggregate"][key], 0.0)
            self.assertLessEqual(result["aggregate"][key], 1.0)

        architecture = result["architectures"][0]
        self.assertIn("validation", architecture)
        self.assertIn("defects", architecture["validation"])
        self.assertIn("revisionFeedback", architecture["validation"])
        self.assertIsInstance(architecture["validation"]["revisionFeedback"], str)
        self.assertTrue(architecture["validation"]["revisionFeedback"])

    def test_prompt_contract_checks_include_dependency_and_traceability_sections(self):
        result = MODULE.benchmark()
        checks = result["architectures"][0]["promptContract"]["checks"]
        self.assertTrue(checks["hasRequest"])
        self.assertTrue(checks["hasGenerationCapabilities"])
        self.assertTrue(checks["hasRequestFeatureEvidence"])
        self.assertTrue(checks["hasWorkflowPlanning"])
        self.assertTrue(checks["hasVerificationPolicy"])

    def test_limitation_report_distinguishes_confirmed_and_hypotheses(self):
        result = MODULE.benchmark()
        limitations = result["qualityLimitations"]
        self.assertIn("confirmed", limitations)
        self.assertIn("hypotheses", limitations)
        expected_roots = {
            "insufficientInspectionEvidence",
            "poorEvidenceOrganization",
            "incorrectEvidenceInterpretation",
            "incompleteGameplayUnderstanding",
            "weakFeatureFeasibilityAssessment",
            "inadequateAIInstructions",
            "missingDependencyInformation",
            "poorImplementationPlanning",
            "insufficientGeneratedScriptValidation",
        }
        self.assertEqual(set(limitations["confirmed"].keys()), expected_roots)
        self.assertEqual(set(limitations["hypotheses"].keys()), expected_roots)


if __name__ == "__main__":
    unittest.main()
