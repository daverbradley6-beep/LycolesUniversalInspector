import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from report_assisted_development_evaluator import evaluate  # noqa: E402


class ReportAssistedDevelopmentEvaluatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = evaluate()

    def test_evaluates_all_five_ground_truth_architectures(self):
        self.assertEqual(
            set(self.result["architectures"]),
            {"combat", "progression", "inventory", "shops", "movement"},
        )
        self.assertEqual(self.result["aggregate"]["architectureCount"], 5)

    def test_report_only_consumer_retrieves_compact_evidence_without_raw_parts(self):
        for result in self.result["architectures"].values():
            retrieval = result["retrievalEfficiency"]
            self.assertEqual(retrieval["rawPartsRead"], 0)
            self.assertGreaterEqual(retrieval["reportFilesRead"], 7)
            self.assertGreater(retrieval["rawPartsSkipped"], 0)

    def test_safe_generated_scripts_pass_offline_functional_harness(self):
        aggregate = self.result["aggregate"]
        self.assertEqual(aggregate["evidenceSufficiency"], 1.0)
        self.assertEqual(aggregate["generatedScriptCorrectness"], 1.0)
        self.assertEqual(aggregate["functionalTestSuccess"], 1.0)
        self.assertEqual(aggregate["runtimeErrorCount"], 0)
        self.assertEqual(aggregate["unsupportedAssumptionCount"], 0)

    def test_ground_truth_exposes_supported_and_manual_correction_boundaries(self):
        self.assertEqual(self.result["architectures"]["combat"]["manualCorrectionsRequired"], 0)
        self.assertEqual(self.result["architectures"]["inventory"]["manualCorrectionsRequired"], 0)
        self.assertEqual(self.result["architectures"]["progression"]["manualCorrectionsRequired"], 1)
        self.assertEqual(self.result["architectures"]["shops"]["manualCorrectionsRequired"], 1)
        self.assertEqual(self.result["architectures"]["movement"]["manualCorrectionsRequired"], 0)
        self.assertEqual(self.result["aggregate"]["manualCorrectionCount"], 2)

    def test_report_bundles_pass_central_schema_validation(self):
        self.assertEqual(self.result["aggregate"]["schemaValidationPassRate"], 1.0)
        for architecture in self.result["architectures"].values():
            self.assertTrue(architecture["schemaValidation"]["valid"])
            self.assertEqual(architecture["schemaValidation"]["issueCount"], 0)

    def test_evaluation_is_json_serializable_and_discloses_missing_information(self):
        rendered = json.dumps(self.result, sort_keys=True)
        self.assertIn("server_authority", rendered)
        self.assertIn("gameplay_causality", rendered)
        self.assertIn("remote_payload_contract", rendered)
        self.assertIn("without-inspector-source-access", rendered)


if __name__ == "__main__":
    unittest.main()
