import importlib.util
import json
import os
import pathlib
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOW_SPEC = importlib.util.spec_from_file_location(
    "script_quality_assurance_workflow",
    ROOT / "tools" / "script_quality_assurance_workflow.py",
)
WORKFLOW = importlib.util.module_from_spec(WORKFLOW_SPEC)
WORKFLOW_SPEC.loader.exec_module(WORKFLOW)

REPORT = WORKFLOW.REPORT_SPEC

LUAU_CANDIDATES = (
    pathlib.Path(os.environ["LUAU_BIN"]) if os.environ.get("LUAU_BIN") else None,
    ROOT / "build" / "luau-0.744" / "luau",
    pathlib.Path("/tmp/luau-0.744/luau"),
)
LUAU = next((candidate for candidate in LUAU_CANDIDATES if isinstance(candidate, pathlib.Path) and candidate.is_file()), None)


def _byte_count(value):
    if isinstance(value, str):
        return len(value.encode("utf-8"))
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _minimal_report_mapping() -> dict[str, str]:
    spec = REPORT.load_report_format_spec()
    required = spec["package"]["requiredFiles"]
    mapping = {path: "stub" for path in required if path.endswith(".md")}

    mapping["GameplaySystems.json"] = json.dumps({
        "schemaVersion": "30.6.ai-report.gameplay-systems.1",
        "systems": [{"systemId": "rewards", "confidenceClass": "observed-client-interaction"}],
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
    mapping["RawEvidence/manifest.json"] = json.dumps({"scanId": "qa-workflow-scan", "placeId": 292439477, "partCount": 1})
    mapping["RawEvidence/runtime-observations-canonical.json"] = json.dumps({
        "schemaVersion": "30.6.ai-report.runtime-canonical.1",
        "exportMode": "consistent-export-time-snapshot",
        "interactionRecords": {
            "merged": [{
                "path": "Workspace.Rewards.Daily.ClaimPrompt",
                "controlType": "ProximityPrompt.Triggered",
                "actionKind": "claim",
                "featureCandidate": "rewards",
                "stateChanges": [{"key": "Data.DailyClaims", "before": 2, "after": 3}],
                "sequence": 1,
                "observedAt": "2026-12-06T00:00:00Z",
            }],
            "summary": {"mergedCount": 1},
        },
        "passiveRuntimeSamples": {"timelineSamples": [], "spatialSamples": []},
        "unsupportedOrUnavailable": {"unavailableCollections": [], "truncatedCollections": []},
    })
    mapping["RawEvidence/part-0001.json"] = json.dumps({
        "scanId": "qa-workflow-scan",
        "placeId": 292439477,
        "partIndex": 1,
        "partCount": 1,
        "objects": [],
    })

    mapping["EvidenceNavigation.json"] = json.dumps({
        "schemaVersion": "30.6.ai-report.evidence-navigation.1",
        "identity": {"placeId": 292439477, "scanId": "qa-workflow-scan"},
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
        "observedFacts": [{
            "systemId": "rewards",
            "observationClass": "observed-client-interaction",
            "confidenceClass": "observed-client-interaction",
            "sourceFiles": ["GameplaySystems.json", "RuntimeObservations.json"],
        }],
        "inferredHypotheses": [{
            "systemId": "reward-cadence",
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
            "observedStateChangeSystems": 1,
            "observedInteractionSystems": 1,
            "inferredOnlySystems": 1,
            "canonicalRuntimeRecords": 1,
            "causalVerification": False,
            "serverAuthorityVerified": False,
            "gameplayVerified": False,
            "runtimeVerified": False,
        },
        "distinctionPolicy": {
            "observedFactsDefinition": "Observed facts require explicit client-visible runtime interaction evidence.",
            "inferredHypothesesDefinition": "Inferred hypotheses are non-authoritative deductions.",
            "evidenceOnly": True,
        },
        "provenance": {
            "sourceMode": "local-multipart",
            "completeRawObjectEvidence": "RawEvidence/part-*.json",
            "canonicalRuntimeEvidence": "RawEvidence/runtime-observations-canonical.json",
        },
    })

    manifest_paths = [
        "AI_Instructions.md",
        "GameOverview.md",
        "GameplaySystems.json",
        "ObjectInventory.json",
        "RuntimeObservations.json",
        "CapabilityAssessment.json",
        "InspectionLimitations.md",
        "EvidenceNavigation.json",
        "RawEvidence/manifest.json",
        "RawEvidence/runtime-observations-canonical.json",
        "RawEvidence/part-0001.json",
    ]
    files = [{"path": path, "bytes": _byte_count(mapping[path])} for path in manifest_paths]

    mapping["ReportManifest.json"] = json.dumps({
        "schemaVersion": "30.6.ai-report-package.1",
        "game": {"placeId": 292439477, "scanId": "qa-workflow-scan"},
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


def _write_report_package(root: pathlib.Path, mapping: dict[str, str]) -> None:
    for relative, body in mapping.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")


@unittest.skipUnless(LUAU is not None, "official Luau runtime not installed")
class ScriptQualityAssuranceWorkflowTests(unittest.TestCase):
    def test_run_workflow_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            report_root = root / "report"
            _write_report_package(report_root, _minimal_report_mapping())

            scripts_root = root / "scripts"
            scripts_root.mkdir(parents=True, exist_ok=True)

            initial_script = scripts_root / "v1_incomplete.lua"
            initial_script.write_text(
                "\n".join([
                    "local prompt = workspace:WaitForChild('Rewards'):WaitForChild('Daily'):WaitForChild('ClaimPrompt')",
                    "local state = workspace:WaitForChild('RuntimeState'):WaitForChild('Data_DailyClaims')",
                    "local _ = prompt.Name .. ':' .. tostring(state.Value)",
                ]) + "\n",
                encoding="utf-8",
            )

            revised_script = scripts_root / "v2_revised.lua"
            revised_script.write_text(
                "\n".join([
                    "local function bindClaim(prompt, stateRef)",
                    "  prompt.Triggered:Connect(function()",
                    "    stateRef.Value = (stateRef.Value or 0) + 1",
                    "  end)",
                    "end",
                    "local prompt = workspace:WaitForChild('Rewards'):WaitForChild('Daily'):WaitForChild('ClaimPrompt')",
                    "local state = workspace:WaitForChild('RuntimeState'):WaitForChild('Data_DailyClaims')",
                    "bindClaim(prompt, state)",
                ]) + "\n",
                encoding="utf-8",
            )

            result = WORKFLOW.run_workflow(
                report_root,
                root / "workflow-output",
                LUAU,
                [("v1", initial_script), ("v2", revised_script)],
                "Implement reward claim behavior from observed evidence.",
                strict_validation=True,
                include_architecture_campaign=False,
            )

            self.assertEqual(result["schemaVersion"], "30.6.script-quality-workflow.1")
            self.assertEqual(result["ingestion"]["validationIssueCount"], 0)
            self.assertTrue(pathlib.Path(result["standalonePackage"]["path"]).is_dir())
            self.assertEqual(len(result["revisionLifecycle"]["versions"]), 2)
            self.assertEqual(len(result["revisionLifecycle"]["comparisons"]), 1)

            comparison = result["revisionLifecycle"]["comparisons"][0]
            self.assertGreater(comparison["acceptanceDelta"], 0.0)
            self.assertFalse(comparison["regressionDetected"])

            mutation = result["mutationAnalysis"]["counts"]
            self.assertGreaterEqual(mutation["totalMutations"], 13)
            self.assertGreaterEqual(mutation["meaningfulMutations"], 10)
            self.assertGreaterEqual(mutation["detectedMutations"], 1)

            metrics = result["qualityMetrics"]
            self.assertIn("packageSize", metrics)
            self.assertGreater(metrics["packageSize"]["estimatedTokens"], 0)
            self.assertGreaterEqual(metrics["supportedRequirementTotal"], 1)
            self.assertEqual(metrics["supportedRequirementPassed"], metrics["supportedRequirementTotal"])
            self.assertEqual(metrics["supportedRequirementFulfilment"], 1.0)
            self.assertEqual(result["selectedMutationBaseline"]["label"], "v2")
            self.assertEqual(result["architectureCampaign"]["architectureCount"], 0)


    def test_strict_validation_rejects_invalid_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            report_root = root / "report"
            mapping = _minimal_report_mapping()
            mapping.pop("AI_Instructions.md")
            _write_report_package(report_root, mapping)

            script = root / "script.lua"
            script.write_text("print('noop')\n", encoding="utf-8")

            with self.assertRaises(ValueError):
                WORKFLOW.run_workflow(
                    report_root,
                    root / "workflow-output",
                    LUAU,
                    [("v1", script)],
                    "Test request",
                    strict_validation=True,
                    include_architecture_campaign=False,
                )


if __name__ == "__main__":
    unittest.main()
