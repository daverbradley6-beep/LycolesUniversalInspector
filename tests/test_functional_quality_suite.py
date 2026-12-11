import importlib.util
import os
import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
SUITE_SPEC = importlib.util.spec_from_file_location(
    "functional_quality_suite",
    ROOT / "tools" / "functional_quality_suite.py",
)
SUITE = importlib.util.module_from_spec(SUITE_SPEC)
SUITE_SPEC.loader.exec_module(SUITE)

LUAU_CANDIDATES = (
    pathlib.Path(os.environ["LUAU_BIN"]) if os.environ.get("LUAU_BIN") else None,
    ROOT / "build" / "luau-0.744" / "luau",
    pathlib.Path("/tmp/luau-0.744/luau"),
)
LUAU = next((candidate for candidate in LUAU_CANDIDATES if isinstance(candidate, pathlib.Path) and candidate.is_file()), None)


@unittest.skipUnless(LUAU is not None, "official Luau runtime not installed")
class FunctionalQualitySuiteTests(unittest.TestCase):
    def test_functional_suite_outputs_expected_sections(self):
        result = SUITE.functional_quality_suite(LUAU)
        self.assertEqual(result["schemaVersion"], "30.6.functional-quality-suite.2")
        self.assertIn("architectures", result)
        self.assertIn("specialScenarios", result)
        self.assertIn("mutationTesting", result)
        self.assertIn("aggregate", result)
        self.assertEqual(len(result["architectures"]), 12)

    def test_place_mismatch_investigation_reports_supported_and_rejection_coverage(self):
        result = SUITE.functional_quality_suite(LUAU)
        investigation = result["specialScenarios"]["placeMismatchInvestigation"]
        self.assertIn("supportedRequirementFulfillment", investigation)
        self.assertIn("correctRejectionCoverage", investigation)
        self.assertIn("unmetRequirements", investigation)
        self.assertGreaterEqual(investigation["supportedRequirementFulfillment"], 0.0)
        self.assertLessEqual(investigation["supportedRequirementFulfillment"], 1.0)
        self.assertGreaterEqual(investigation["correctRejectionCoverage"], 0.0)
        self.assertLessEqual(investigation["correctRejectionCoverage"], 1.0)

    def test_mutation_counts_are_structured(self):
        result = SUITE.functional_quality_suite(LUAU)
        mutation = result["mutationTesting"]
        counts = mutation["counts"]
        self.assertGreaterEqual(counts["totalMutations"], 10)
        self.assertGreaterEqual(counts["meaningfulMutations"], 1)
        self.assertGreaterEqual(counts["detectedMutations"], 1)
        self.assertGreaterEqual(counts["equivalentMutations"], 1)
        self.assertLessEqual(counts["detectionRate"], 1.0)
        self.assertTrue(any(item["status"] == "equivalent" for item in mutation["mutations"]))

    def test_supported_requirement_fulfillment_is_bounded(self):
        result = SUITE.functional_quality_suite(LUAU)
        for architecture in result["architectures"]:
            report = architecture["requirementReport"]
            self.assertGreaterEqual(report["supportedRequirementFulfillment"], 0.0)
            self.assertLessEqual(report["supportedRequirementFulfillment"], 1.0)
            self.assertIn("requirements", report)
            self.assertIsInstance(report["requirements"], list)


if __name__ == "__main__":
    unittest.main()
