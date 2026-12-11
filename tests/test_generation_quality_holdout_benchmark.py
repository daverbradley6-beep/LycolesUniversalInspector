import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "generation_quality_holdout_benchmark",
    ROOT / "tools" / "generation_quality_holdout_benchmark.py",
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class GenerationQualityHoldoutBenchmarkTests(unittest.TestCase):
    def test_holdout_fixture_count_and_uniqueness(self):
        fixtures = MODULE.holdout_architectures()
        self.assertGreaterEqual(len(fixtures), 6)
        ids = [item["id"] for item in fixtures]
        self.assertEqual(len(ids), len(set(ids)))

    def test_holdout_benchmark_schema(self):
        result = MODULE.holdout_benchmark()
        self.assertEqual(result["schemaVersion"], "30.6.42-holdout.1")
        self.assertEqual(result["benchmarkName"], "developer-controlled-script-generation-quality-holdout")
        self.assertEqual(result["aggregate"]["architectureCount"], len(result["architectures"]))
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

    def test_holdout_notes_include_negative_scenarios(self):
        notes = MODULE.holdout_benchmark()["notes"]
        self.assertIn("negativeScenariosIncluded", notes)
        values = set(notes["negativeScenariosIncluded"])
        self.assertIn("missing dependencies", values)
        self.assertIn("review-only GUI transitions", values)


if __name__ == "__main__":
    unittest.main()
