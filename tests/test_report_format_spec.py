import copy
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

    @staticmethod
    def _byte_count(value):
        if isinstance(value, str):
            return len(value.encode("utf-8"))
        return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

    def _minimal_valid_mapping(self):
        required = self.spec["package"]["requiredFiles"]
        mapping = {path: "stub" for path in required if path.endswith(".md")}

        mapping["GameplaySystems.json"] = json.dumps({
            "schemaVersion": "30.6.ai-report.gameplay-systems.1",
            "systems": [],
            "relationships": [],
            "featureEvidence": {},
            "featureReadiness": {},
        })
        mapping["ObjectInventory.json"] = json.dumps({
            "schemaVersion": "30.6.ai-report.object-inventory.2",
            "objectCount": 0,
            "classCounts": {},
            "categoryCounts": {},
            "rootCounts": {},
            "rawEvidenceReference": {
                "partPathPattern": "RawEvidence/part-*.json",
                "expectedPartCount": 1,
                "completeObjectRecordsPreserved": True,
            },
        })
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
        mapping["CapabilityAssessment.json"] = json.dumps({
            "schemaVersion": "30.6.ai-report.capability-assessment.1",
            "readinessSummary": {},
            "systems": [],
            "relationships": [],
            "confidencePolicy": {},
        })
        mapping["RawEvidence/manifest.json"] = json.dumps({"scanId": "schema-test", "placeId": 292439477, "partCount": 1})
        mapping["RawEvidence/runtime-observations-canonical.json"] = json.dumps({
            "schemaVersion": "30.6.ai-report.runtime-canonical.1",
            "exportMode": "consistent-export-time-snapshot",
            "interactionRecords": {"merged": [], "summary": {"mergedCount": 0}},
            "passiveRuntimeSamples": {"timelineSamples": [], "spatialSamples": []},
            "unsupportedOrUnavailable": {"unavailableCollections": [], "truncatedCollections": []},
        })
        mapping["RawEvidence/part-0001.json"] = json.dumps({
            "scanId": "schema-test",
            "placeId": 292439477,
            "partIndex": 1,
            "partCount": 1,
            "objects": [],
        })

        manifest_paths = [
            "AI_Instructions.md",
            "GameOverview.md",
            "GameplaySystems.json",
            "ObjectInventory.json",
            "RuntimeObservations.json",
            "CapabilityAssessment.json",
            "InspectionLimitations.md",
            "RawEvidence/manifest.json",
            "RawEvidence/runtime-observations-canonical.json",
            "RawEvidence/part-0001.json",
        ]
        files = [{"path": path, "bytes": self._byte_count(mapping[path])} for path in manifest_paths]

        mapping["ReportManifest.json"] = json.dumps({
            "schemaVersion": "30.6.ai-report-package.1",
            "game": {"placeId": 292439477, "scanId": "schema-test"},
            "inspection": {"scanComplete": True, "expectedParts": 1, "objectCount": 0},
            "provenance": {
                "runtimeVerified": False,
                "gameplayVerified": False,
                "causalityProven": False,
                "serverAuthorityVerified": False,
            },
            "files": files,
        })
        return mapping


    def _navigation_payload(self, system_id="shops", unresolved_ref=None):
        refs = {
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
        }
        if unresolved_ref is not None:
            refs["capability"] = unresolved_ref
        return {
            "schemaVersion": "30.6.ai-report.evidence-navigation.1",
            "identity": {"placeId": 292439477, "scanId": "schema-test"},
            "fileReferences": refs,
            "observedFacts": [{
                "systemId": system_id,
                "observationClass": "observed-client-interaction",
                "confidenceClass": "observed-client-interaction",
                "sourceFiles": ["GameplaySystems.json", "RuntimeObservations.json"],
            }],
            "inferredHypotheses": [{
                "systemId": "inventory",
                "hypothesisClass": "inferred-from-static-or-partial-client-evidence",
                "confidenceClass": "candidate-needs-verification",
                "sourceFiles": ["ObjectInventory.json"],
            }],
            "missingInformation": [{
                "class": "known-limitation",
                "detail": "Server authority unavailable in client capture.",
                "blocking": True,
            }],
            "confidenceSummary": {
                "observedStateChangeSystems": 0,
                "observedInteractionSystems": 1,
                "inferredOnlySystems": 1,
                "canonicalRuntimeRecords": 0,
                "causalVerification": False,
                "serverAuthorityVerified": False,
                "gameplayVerified": False,
                "runtimeVerified": False,
            },
            "distinctionPolicy": {
                "observedFactsDefinition": "Observed facts require explicit client-visible runtime interaction evidence.",
                "inferredHypothesesDefinition": "Inferred hypotheses are non-authoritative deductions from partial/static client-visible evidence.",
                "evidenceOnly": True,
            },
            "provenance": {
                "sourceMode": "local-multipart",
                "completeRawObjectEvidence": "RawEvidence/part-*.json",
                "canonicalRuntimeEvidence": "RawEvidence/runtime-observations-canonical.json",
            },
        }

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
        self.assertEqual(
            self.spec["schemas"]["ObjectInventory"]["properties"]["schemaVersion"]["const"],
            "30.6.ai-report.object-inventory.2",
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

    def test_validator_rejects_inconsistent_scan_identity(self):
        mapping = self._minimal_valid_mapping()
        raw_manifest = json.loads(mapping["RawEvidence/manifest.json"])
        raw_manifest["scanId"] = "other-scan"
        mapping["RawEvidence/manifest.json"] = json.dumps(raw_manifest)
        issues = validate_report_mapping(mapping, spec=self.spec)
        text = "\n".join(f"{item.path}: {item.message}" for item in issues)
        self.assertIn("scanId mismatches ReportManifest.game.scanId", text)

    def test_validator_rejects_malformed_json_component(self):
        mapping = self._minimal_valid_mapping()
        mapping["GameplaySystems.json"] = "{not-json"
        issues = validate_report_mapping(mapping, spec=self.spec)
        text = "\n".join(f"{item.path}: {item.message}" for item in issues)
        self.assertIn("GameplaySystems.json", text)
        self.assertIn("invalid JSON", text)

    def test_validator_rejects_incomplete_raw_parts_for_expected_count(self):
        mapping = self._minimal_valid_mapping()
        manifest = json.loads(mapping["ReportManifest.json"])
        manifest["inspection"]["expectedParts"] = 2
        mapping["ReportManifest.json"] = json.dumps(manifest)
        issues = validate_report_mapping(mapping, spec=self.spec)
        text = "\n".join(f"{item.path}: {item.message}" for item in issues)
        self.assertIn("expectedParts=2", text)

    def test_validator_rejects_oversized_package_using_spec_limits(self):
        mapping = self._minimal_valid_mapping()
        oversized = copy.deepcopy(self.spec)
        oversized["package"]["maxFileBytes"] = 64
        oversized["package"]["maxPackageBytes"] = 1024
        issues = validate_report_mapping(mapping, spec=oversized)
        text = "\n".join(f"{item.path}: {item.message}" for item in issues)
        self.assertIn("file exceeds max bytes", text)

    def test_validator_accepts_navigation_when_references_resolve(self):
        mapping = self._minimal_valid_mapping()
        mapping["EvidenceNavigation.json"] = json.dumps(self._navigation_payload())
        issues = validate_report_mapping(mapping, spec=self.spec)
        self.assertEqual(issues, [])

    def test_validator_rejects_navigation_with_unresolved_reference(self):
        mapping = self._minimal_valid_mapping()
        mapping["EvidenceNavigation.json"] = json.dumps(
            self._navigation_payload(unresolved_ref="CapabilityAssessment-missing.json")
        )
        issues = validate_report_mapping(mapping, spec=self.spec)
        text = "\n".join(f"{item.path}: {item.message}" for item in issues)
        self.assertIn("EvidenceNavigation.json:fileReferences.capability", text)
        self.assertIn("unresolved file reference", text)

    def test_validator_rejects_navigation_with_observed_inferred_conflict(self):
        mapping = self._minimal_valid_mapping()
        payload = self._navigation_payload(system_id="combat")
        payload["inferredHypotheses"] = [{
            "systemId": "combat",
            "hypothesisClass": "inferred-from-static-or-partial-client-evidence",
            "confidenceClass": "candidate-needs-verification",
            "sourceFiles": ["ObjectInventory.json"],
        }]
        mapping["EvidenceNavigation.json"] = json.dumps(payload)
        issues = validate_report_mapping(mapping, spec=self.spec)
        text = "\n".join(f"{item.path}: {item.message}" for item in issues)
        self.assertIn("systems cannot be both observed and inferred", text)

    def test_validator_rejects_incomplete_navigation_payload(self):
        mapping = self._minimal_valid_mapping()
        payload = self._navigation_payload()
        del payload["confidenceSummary"]
        mapping["EvidenceNavigation.json"] = json.dumps(payload)
        issues = validate_report_mapping(mapping, spec=self.spec)
        text = "\n".join(f"{item.path}: {item.message}" for item in issues)
        self.assertIn("EvidenceNavigation.json", text)
        self.assertIn("confidenceSummary", text)

    def test_validator_accepts_navigation_for_unseen_synthetic_architecture(self):
        mapping = self._minimal_valid_mapping()
        payload = self._navigation_payload(system_id="synchronised-rail-network")
        payload["inferredHypotheses"] = [{
            "systemId": "phase-gated-resource-weave",
            "hypothesisClass": "inferred-from-static-or-partial-client-evidence",
            "confidenceClass": "candidate-needs-verification",
            "sourceFiles": ["ObjectInventory.json"],
        }]
        mapping["EvidenceNavigation.json"] = json.dumps(payload)
        issues = validate_report_mapping(mapping, spec=self.spec)
        self.assertEqual(issues, [])


if __name__ == "__main__":
    unittest.main()
