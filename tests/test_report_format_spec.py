import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from report_format_spec import (  # noqa: E402
    load_report_format_spec,
    validate_report_mapping,
)


class ReportFormatSpecTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = load_report_format_spec()
        cls.source = (ROOT / "LycolesUniversalInspector.lua").read_text(encoding="utf-8")

    def _minimal_valid_mapping(self):
        required = self.spec["package"]["requiredFiles"]
        mapping = {path: "stub" for path in required if path.endswith(".md")}
        mapping["GameplaySystems.json"] = json.dumps({"schemaVersion": "30.6.ai-report.gameplay-systems.1"})
        mapping["ObjectInventory.json"] = json.dumps({"schemaVersion": "30.6.ai-report.object-inventory.1", "objects": []})
        mapping["RuntimeObservations.json"] = json.dumps({
            "schemaVersion": "30.6.ai-report.runtime-observations.2",
            "interactionCaptureSummary": {"status": "history-captured"},
            "observationFreshness": {"status": "fresh"},
            "relationshipEvidencePolicy": {"correlationOnly": True},
            "claims": {
                "runtimeVerified": False,
                "gameplayVerified": False,
                "causalityProven": False,
                "serverAuthorityVerified": False,
            },
        })
        mapping["CapabilityAssessment.json"] = json.dumps({"schemaVersion": "30.6.ai-report.capability-assessment.1"})
        mapping["ReportManifest.json"] = json.dumps({
            "schemaVersion": "30.6.ai-report-package.1",
            "game": {"placeId": 292439477, "scanId": "schema-test"},
            "inspection": {"scanComplete": True, "expectedParts": 1},
            "provenance": {
                "runtimeVerified": False,
                "gameplayVerified": False,
                "causalityProven": False,
                "serverAuthorityVerified": False,
            },
            "files": [{"path": path, "bytes": 1} for path in required],
        })
        mapping["RawEvidence/manifest.json"] = json.dumps({"scanId": "schema-test", "partCount": 1})
        mapping["RawEvidence/runtime-observations-canonical.json"] = json.dumps({
            "schemaVersion": "30.6.ai-report.runtime-canonical.1",
            "exportMode": "consistent-export-time-snapshot",
            "interactionRecords": {"merged": [], "summary": {"mergedCount": 0}},
            "passiveRuntimeSamples": {"timelineSamples": [], "spatialSamples": []},
            "unsupportedOrUnavailable": {"unavailableCollections": [], "truncatedCollections": []},
        })
        mapping["RawEvidence/part-0001.json"] = "{}"
        return mapping

    def test_spec_declares_current_package_and_runtime_versions(self):
        self.assertEqual(self.spec["version"], "30.6.68")
        self.assertEqual(self.spec["package"]["schemaVersion"], "30.6.ai-report-package.1")
        self.assertEqual(
            self.spec["schemas"]["RuntimeObservations"]["properties"]["schemaVersion"]["const"],
            "30.6.ai-report.runtime-observations.2",
        )
        self.assertEqual(
            self.spec["schemas"]["CanonicalRuntimeEvidence"]["properties"]["schemaVersion"]["const"],
            "30.6.ai-report.runtime-canonical.1",
        )

    def test_required_files_match_luau_required_file_contract(self):
        for path in self.spec["package"]["requiredFiles"]:
            self.assertIn('"' + path + '"', self.source)
        self.assertIn("function aiReportRequiredFiles()", self.source)
        self.assertIn('"RawEvidence/runtime-observations-canonical.json"', self.source)

    def test_claim_policy_is_fail_closed(self):
        claims = self.spec["evidencePolicy"]
        self.assertTrue(claims["clientVisibleOnly"])
        self.assertFalse(claims["runtimeVerifiedDefault"])
        self.assertFalse(claims["gameplayVerifiedDefault"])
        self.assertFalse(claims["causalityProvenDefault"])
        self.assertFalse(claims["serverAuthorityVerifiedDefault"])
        self.assertTrue(claims["privacyFilteredAiFirstSummary"])

    def test_validator_accepts_minimal_valid_report_mapping(self):
        mapping = self._minimal_valid_mapping()
        issues = validate_report_mapping(mapping, spec=self.spec)
        self.assertEqual(issues, [])

    def test_validator_rejects_missing_required_file_and_invalid_claim(self):
        mapping = self._minimal_valid_mapping()
        del mapping["AI_Instructions.md"]
        runtime = json.loads(mapping["RuntimeObservations.json"])
        runtime["claims"]["runtimeVerified"] = True
        mapping["RuntimeObservations.json"] = json.dumps(runtime)
        issues = validate_report_mapping(mapping, spec=self.spec)
        text = "\n".join(f"{item.path}: {item.message}" for item in issues)
        self.assertIn("AI_Instructions.md", text)
        self.assertIn("runtimeVerified", text)


if __name__ == "__main__":
    unittest.main()
