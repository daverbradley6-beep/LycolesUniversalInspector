import io
import json
import pathlib
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from report_format_spec import load_report_format_spec  # noqa: E402
from validate_report_package import main, validate_report_directory  # noqa: E402


class ValidateReportPackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = load_report_format_spec()

    def _write_valid_report(self, root: pathlib.Path) -> None:
        required = self.spec["package"]["requiredFiles"]
        payloads = {
            "AI_Instructions.md": "Use evidence-bounded reasoning only.\n",
            "GameOverview.md": "# Test\n",
            "GameplaySystems.json": json.dumps({"schemaVersion": "30.6.ai-report.gameplay-systems.1", "systems": []}),
            "ObjectInventory.json": json.dumps({"schemaVersion": "30.6.ai-report.object-inventory.1", "objects": []}),
            "RuntimeObservations.json": json.dumps({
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
            }),
            "CapabilityAssessment.json": json.dumps({"schemaVersion": "30.6.ai-report.capability-assessment.1", "systems": []}),
            "InspectionLimitations.md": "Client-visible evidence only.\n",
            "ReportManifest.json": json.dumps({
                "schemaVersion": "30.6.ai-report-package.1",
                "game": {"placeId": 292439477, "scanId": "validator-test"},
                "inspection": {"scanComplete": True, "expectedParts": 1},
                "provenance": {
                    "runtimeVerified": False,
                    "gameplayVerified": False,
                    "causalityProven": False,
                    "serverAuthorityVerified": False,
                },
                "files": [{"path": path, "bytes": 1} for path in required],
            }),
            "RawEvidence/manifest.json": json.dumps({"scanId": "validator-test", "partCount": 1}),
            "RawEvidence/runtime-observations-canonical.json": json.dumps({
                "schemaVersion": "30.6.ai-report.runtime-canonical.1",
                "exportMode": "consistent-export-time-snapshot",
                "interactionRecords": {"merged": [], "summary": {"mergedCount": 0}},
                "passiveRuntimeSamples": {"timelineSamples": [], "spatialSamples": []},
                "unsupportedOrUnavailable": {"unavailableCollections": [], "truncatedCollections": []},
            }),
            "RawEvidence/part-0001.json": "{}",
        }
        for relative, body in payloads.items():
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")

    def test_validate_report_directory_accepts_valid_package(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            self._write_valid_report(root)
            issues = validate_report_directory(root)
        self.assertEqual(issues, [])

    def test_cli_json_reports_missing_required_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            self._write_valid_report(root)
            (root / "AI_Instructions.md").unlink()
            output = io.StringIO()
            with redirect_stdout(output):
                code = main([str(root), "--json"])
        self.assertEqual(code, 2)
        payload = json.loads(output.getvalue())
        self.assertFalse(payload["ok"])
        self.assertGreater(payload["issueCount"], 0)
        self.assertTrue(any("AI_Instructions.md" in issue["path"] for issue in payload["issues"]))


if __name__ == "__main__":
    unittest.main()
