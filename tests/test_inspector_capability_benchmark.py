import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from inspector_capability_benchmark import benchmark  # noqa: E402


class InspectorCapabilityBenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = benchmark()

    def test_covers_requested_architectures(self):
        self.assertEqual(
            set(self.result["architectures"]),
            {"combat", "progression", "inventory", "shops", "movement"},
        )

    def test_system_classification_has_no_fixture_false_positives_or_negatives(self):
        aggregate = self.result["aggregate"]
        self.assertEqual(aggregate["systemPrecisionMacro"], 1.0)
        self.assertEqual(aggregate["systemRecallMacro"], 1.0)
        self.assertEqual(aggregate["systemF1Macro"], 1.0)

    def test_action_roles_and_state_transitions_recover_ground_truth(self):
        aggregate = self.result["aggregate"]
        self.assertEqual(aggregate["actionRoleAccuracyMacro"], 1.0)
        self.assertEqual(aggregate["stateTransitionRecoveryAccuracy"], 1.0)
        self.assertEqual(aggregate["relationshipRecoveryAccuracy"], 1.0)

    def test_every_architecture_preserves_evidence_boundaries(self):
        for result in self.result["architectures"].values():
            self.assertTrue(result["claimPolicyCompliant"])

    def test_result_is_json_serializable_and_explicitly_limited(self):
        rendered = json.dumps(self.result, sort_keys=True)
        self.assertIn("server authority", rendered)
        self.assertIn("unsupported/custom control discovery", rendered)
        self.assertIn("Controlled analyzer recovery", rendered)


if __name__ == "__main__":
    unittest.main()
