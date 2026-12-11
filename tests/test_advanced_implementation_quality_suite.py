from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL_PATH = ROOT / "tools" / "advanced_implementation_quality_suite.py"
LUAU = ROOT / "build" / "luau-0.744" / "luau"

spec = importlib.util.spec_from_file_location("advanced_quality_suite", TOOL_PATH)
SUITE = importlib.util.module_from_spec(spec)
spec.loader.exec_module(SUITE)


@unittest.skipUnless(LUAU.is_file(), "official Luau runtime not installed")
class AdvancedImplementationQualitySuiteTests(unittest.TestCase):
    def test_runs_single_scenario_and_reports_quality_and_regression_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            output_root = Path(tmp) / "suite"
            result = SUITE.run_suite(output_root, LUAU, scenario_limit=1)

            self.assertEqual(result.get("schemaVersion"), "30.6.advanced-implementation-quality-suite.1")
            summary = result.get("automatedControlledSummary", {})
            self.assertEqual(summary.get("scenarioCount"), 1)

            scenarios = result.get("scenarios", [])
            self.assertEqual(len(scenarios), 1)
            scenario = scenarios[0]
            self.assertEqual(float(scenario["reference"]["acceptanceCompleteness"]), 1.0)
            self.assertLess(float(scenario["degraded"]["acceptanceCompleteness"]), 1.0)

            measured = scenario["reference"].get("measuredRuntimeQuality", {})
            self.assertIn("stressRuns", measured)
            self.assertIsInstance(measured["stressRuns"], list)
            self.assertGreaterEqual(len(measured["stressRuns"]), 4)

            package_metrics = scenario.get("package", {})
            self.assertGreater(int(package_metrics.get("bytes") or 0), 0)
            self.assertGreater(int(package_metrics.get("estimatedTokens") or 0), 0)


if __name__ == "__main__":
    unittest.main()
