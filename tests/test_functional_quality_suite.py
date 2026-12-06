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
        self.assertEqual(result["schemaVersion"], "30.6.functional-quality-suite.1")
        self.assertIn("architectures", result)
        self.assertIn("mutationTesting", result)
        self.assertIn("aggregate", result)
        self.assertGreaterEqual(len(result["architectures"]), 5)

    def test_mutation_detection_rate_is_strictly_positive(self):
        result = SUITE.functional_quality_suite(LUAU)
        detection_rate = result["mutationTesting"]["detectionRate"]
        self.assertGreater(detection_rate, 0.0)
        self.assertLessEqual(detection_rate, 1.0)
        self.assertTrue(any(item["detected"] for item in result["mutationTesting"]["mutations"]))

    def test_requirement_coverage_is_bounded(self):
        result = SUITE.functional_quality_suite(LUAU)
        for architecture in result["architectures"]:
            self.assertGreaterEqual(architecture["requirementCoverage"], 0.0)
            self.assertLessEqual(architecture["requirementCoverage"], 1.0)
            self.assertIn("requirements", architecture)
            self.assertTrue(isinstance(architecture["requirements"], dict))


if __name__ == "__main__":
    unittest.main()
