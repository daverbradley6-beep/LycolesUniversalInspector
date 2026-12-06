import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from benchmark_report_package import benchmark  # noqa: E402


class BenchmarkReportPackageTests(unittest.TestCase):
    def _mapping(self):
        mapping = {
            "AI_Instructions.md": "Instructions",
            "GameOverview.md": "Overview",
            "GameplaySystems.json": json.dumps({"schemaVersion": "30.6.ai-report.gameplay-systems.1", "systems": [], "relationships": [], "featureEvidence": {}, "featureReadiness": {}}),
            "ObjectInventory.json": json.dumps({"schemaVersion": "30.6.ai-report.object-inventory.2", "objectCount": 0, "classCounts": {}, "categoryCounts": {}, "rootCounts": {}, "rawEvidenceReference": {"partPathPattern": "RawEvidence/part-*.json", "expectedPartCount": 1, "completeObjectRecordsPreserved": True}}),
            "RuntimeObservations.json": json.dumps({"schemaVersion": "30.6.ai-report.runtime-observations.2", "interactionCaptureSummary": {"status": "history-captured"}, "observationFreshness": {"status": "fresh"}, "relationshipEvidencePolicy": {"correlationOnly": True}, "claims": {"runtimeVerified": False, "gameplayVerified": False, "causalityProven": False, "serverAuthorityVerified": False}}),
            "CapabilityAssessment.json": json.dumps({"schemaVersion": "30.6.ai-report.capability-assessment.1", "readinessSummary": {}, "systems": [], "relationships": [], "confidencePolicy": {}}),
            "InspectionLimitations.md": "Limits",
            "RawEvidence/manifest.json": json.dumps({"scanId": "bench", "placeId": 292439477, "partCount": 1}),
            "RawEvidence/runtime-observations-canonical.json": json.dumps({"schemaVersion": "30.6.ai-report.runtime-canonical.1", "exportMode": "consistent-export-time-snapshot", "interactionRecords": {"merged": [], "summary": {"mergedCount": 0}}, "passiveRuntimeSamples": {"timelineSamples": [], "spatialSamples": []}, "unsupportedOrUnavailable": {"unavailableCollections": [], "truncatedCollections": []}}),
            "RawEvidence/part-0001.json": json.dumps({"scanId": "bench", "placeId": 292439477, "partIndex": 1, "partCount": 1, "objects": []}),
            "ReportManifest.json": json.dumps({"schemaVersion": "30.6.ai-report-package.1"}),
            "EvidenceNavigation.json": json.dumps({
                "schemaVersion": "30.6.ai-report.evidence-navigation.1",
                "identity": {"placeId": 292439477, "scanId": "bench"},
                "fileReferences": {
                    "overview": "GameOverview.md",
                    "instructions": "AI_Instructions.md",
                    "systems": "GameplaySystems.json",
                    "capability": "CapabilityAssessment.json",
                    "runtime": "RuntimeObservations.json",
                    "canonicalRuntime": "RawEvidence/runtime-observations-canonical.json",
                    "inventory": "ObjectInventory.json",
                    "limitations": "InspectionLimitations.md",
                    "manifest": "ReportManifest.json",
                    "rawPartsPattern": "RawEvidence/part-*.json",
                },
                "observedFacts": [{"systemId": "shops", "observationClass": "observed-client-interaction", "confidenceClass": "observed-client-interaction", "sourceFiles": ["GameplaySystems.json"]}],
                "inferredHypotheses": [{"systemId": "inventory", "hypothesisClass": "inferred-from-static-or-partial-client-evidence", "confidenceClass": "candidate-needs-verification", "sourceFiles": ["ObjectInventory.json"]}],
                "missingInformation": [{"class": "known-limitation", "detail": "No server authority.", "blocking": True}],
                "confidenceSummary": {"observedStateChangeSystems": 0, "observedInteractionSystems": 1, "inferredOnlySystems": 1, "canonicalRuntimeRecords": 0, "causalVerification": False, "serverAuthorityVerified": False, "gameplayVerified": False, "runtimeVerified": False},
                "distinctionPolicy": {"observedFactsDefinition": "obs", "inferredHypothesesDefinition": "inf", "evidenceOnly": True},
                "provenance": {"sourceMode": "local-multipart", "completeRawObjectEvidence": "RawEvidence/part-*.json", "canonicalRuntimeEvidence": "RawEvidence/runtime-observations-canonical.json"},
            }),
        }
        return mapping

    def test_benchmark_reports_expected_delta(self):
        payload = benchmark(self._mapping())
        self.assertEqual(payload["schemaVersion"], "30.6.report-benchmark.1")
        self.assertGreater(payload["delta"]["bytes"], 0)
        self.assertGreater(payload["delta"]["estimatedTokens"], 0)
        self.assertGreater(payload["delta"]["accuracyProxy"], 0)


if __name__ == "__main__":
    unittest.main()
