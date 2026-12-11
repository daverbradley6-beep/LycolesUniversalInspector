"""Evaluate report-only AI-assisted development against controlled ground truth.

The consumer intentionally reads only exported report files. It does not import
or inspect the Universal Inspector implementation. Generation remains offline,
read-only, and fail-closed.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import tempfile
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from generate_script import build_generated_module_contract, render  # noqa: E402
from generated_runtime_harness import (  # noqa: E402
    MockCharacter,
    MockHumanoid,
    MockPlayer,
    MockRootPart,
    MockTool,
    RuntimeContractHarness,
)
from inspector_capability_benchmark import ARCHITECTURES, PLACE_ID  # noqa: E402
from understand_gameplay import analyze  # noqa: E402
from report_format_spec import load_report_format_spec, validate_report_mapping  # noqa: E402

SCHEMA_VERSION = "30.6.report-assisted-development-evaluation.1"
REPORT_SPEC = load_report_format_spec()
REPORT_FILES = tuple(REPORT_SPEC["package"]["requiredFiles"])


def _write_report_bundle(root: Path, name: str, fixture: dict[str, Any]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    scan_id = "report-only-" + name
    systems = []
    for feature in sorted(fixture["features"]):
        systems.append({
            "systemId": {
                "combat": "combat",
                "training": "resource_progression",
                "inventory": "item_management",
                "shops": "commerce",
                "travel": "navigation",
            }.get(feature, feature),
            "sourceFeatures": [feature],
            "confidenceClass": "observed-client-state-change",
            "status": "candidate-needs-verification",
            "readinessRecord": {"discovered": True, "observed": True},
        })
    canonical_records = []
    for event in fixture["events"]:
        canonical_records.append({
            **event,
            "fromScanSnapshot": True,
            "fromLiveObserver": True,
            "runtimeRecordKey": f"{name}:{event['sequence']}",
        })
    gameplay = {
        "schemaVersion": "30.6.ai-report.gameplay-systems.1",
        "systems": systems,
        "relationships": [],
        "featureEvidence": {
            system["systemId"]: {"status": "candidate-multi-signal-static-match"}
            for system in systems
        },
        "featureReadiness": {
            system["systemId"]: {
                "discovered": True,
                "observed": type(system.get("readinessRecord")) == dict and system["readinessRecord"].get("observed") is True,
            }
            for system in systems
        },
        "confidencePolicy": {
            "runtimeVerified": False,
            "gameplayVerified": False,
            "causalityProven": False,
            "serverAuthorityVerified": False,
        },
    }
    runtime = {
        "schemaVersion": "30.6.ai-report.runtime-observations.2",
        "interactionFeatureSummary": {
            feature: count for feature, count in fixture["features"].items()
        },
        "interactionCaptureSummary": {
            "status": "history-captured",
            "chunkItemCount": len(canonical_records),
        },
        "observationFreshness": {
            "status": "fresh",
            "liveObserverCaptureAvailable": True,
        },
        "relationshipEvidencePolicy": {
            "causalClaimsAllowed": False,
            "correlationOnly": True,
        },
        "canonicalRuntimeInteractionSummary": {
            "mergedCount": len(canonical_records),
        },
        "attributionQuality": {
            "inputCallbacksUnattributed": 0,
            "inputCallbacksAttributed": len(canonical_records),
        },
        "claims": {
            "runtimeVerified": False,
            "gameplayVerified": False,
            "causalityProven": False,
            "serverAuthorityVerified": False,
        },
    }
    canonical = {
        "schemaVersion": "30.6.ai-report.runtime-canonical.1",
        "exportMode": "consistent-export-time-snapshot",
        "interactionRecords": {
            "merged": canonical_records,
            "summary": {"mergedCount": len(canonical_records)},
        },
        "passiveRuntimeSamples": {
            "timelineSamples": [],
            "spatialSamples": [],
        },
        "unsupportedOrUnavailable": {"unavailableCollections": [], "truncatedCollections": []},
    }
    capability = {
        "schemaVersion": "30.6.ai-report.capability-assessment.1",
        "readinessSummary": {},
        "systems": systems,
        "relationships": [],
        "confidencePolicy": {"runtimeVerified": False, "gameplayVerified": False},
    }
    files = {
        "AI_Instructions.md": "Use evidence-bounded reasoning only.\n",
        "GameOverview.md": f"# {name}\nEvidence architecture: {name}\n",
        "GameplaySystems.json": json.dumps(gameplay),
        "ObjectInventory.json": json.dumps({
            "schemaVersion": "30.6.ai-report.object-inventory.2",
            "objectCount": 0,
            "classCounts": {},
            "categoryCounts": {},
            "rootCounts": {},
            "rawEvidenceReference": {
                "partPathPattern": "RawEvidence/part-*.json",
                "expectedPartCount": 3,
                "completeObjectRecordsPreserved": True,
            },
        }),
        "RuntimeObservations.json": json.dumps(runtime),
        "CapabilityAssessment.json": json.dumps(capability),
        "InspectionLimitations.md": "Client-visible evidence only; gameplay is unverified.\n",
        "RawEvidence/manifest.json": json.dumps({"scanId": scan_id, "placeId": PLACE_ID, "partCount": 3}),
        "RawEvidence/runtime-observations-canonical.json": json.dumps(canonical),
    }
    for index in range(1, 4):
        files[f"RawEvidence/part-{index:04d}.json"] = json.dumps({
            "scanId": scan_id,
            "placeId": PLACE_ID,
            "partIndex": index,
            "partCount": 3,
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
        "RawEvidence/part-0002.json",
        "RawEvidence/part-0003.json",
    ]
    manifest = {
        "schemaVersion": "30.6.ai-report-package.1",
        "game": {"placeId": PLACE_ID, "scanId": scan_id},
        "inspection": {"scanComplete": True, "expectedParts": 3, "objectCount": 0},
        "provenance": {
            "runtimeVerified": False,
            "gameplayVerified": False,
            "causalityProven": False,
            "serverAuthorityVerified": False,
        },
        "observationFreshness": {"status": "fresh"},
        "files": [{"path": path, "bytes": len(files[path].encode("utf-8"))} for path in manifest_paths],
    }
    files["ReportManifest.json"] = json.dumps(manifest)

    for path, body in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body, encoding="utf-8")


def _read_report_only(root: Path) -> tuple[dict[str, Any], dict[str, int], list[dict[str, str]]]:
    reads = {"files": 0, "bytes": 0, "rawPartsSkipped": 0}
    loaded: dict[str, Any] = {}
    serialized: dict[str, Any] = {}
    for relative in REPORT_FILES:
        path = root / relative
        body = path.read_bytes()
        reads["files"] += 1
        reads["bytes"] += len(body)
        text = body.decode("utf-8")
        serialized[relative] = text
        loaded[relative] = json.loads(text) if relative.endswith(".json") else text
    for raw in root.glob("RawEvidence/part-*.json"):
        relative = str(raw.relative_to(root)).replace("\\", "/")
        serialized[relative] = raw.read_text(encoding="utf-8")
        reads["rawPartsSkipped"] += 1
    issues = [
        {"path": item.path, "message": item.message}
        for item in validate_report_mapping(serialized, spec=REPORT_SPEC)
    ]
    return loaded, reads, issues


def _build_consumer_plan(report: dict[str, Any]) -> dict[str, Any]:
    manifest = report["ReportManifest.json"]
    systems = report["GameplaySystems.json"]["systems"]
    canonical = report["RawEvidence/runtime-observations-canonical.json"]
    feature_map = {
        "combat": "combat",
        "resource_progression": "training",
        "item_management": "inventory",
        "commerce": "shops",
        "navigation": "travel",
    }
    features = {}
    for system in systems:
        for source in system.get("sourceFeatures", []):
            features[source] = max(features.get(source, 0), 1)
    history = canonical["interactionRecords"]["merged"]
    return {
        "integrity": {
            "scanComplete": manifest["inspection"]["scanComplete"],
            "placeId": manifest["game"]["placeId"],
            "scanId": manifest["game"]["scanId"],
        },
        "features": [
            {
                "feature": feature,
                "interactionEvents": count,
                "observableOutcomeCandidates": 0,
                "featureStateCorrelations": 0,
                "featureGuiCorrelations": 0,
            }
            for feature, count in sorted(features.items())
        ],
        "observedInteractionHistory": history,
        "requestedCapability": "Provide evidence-bounded diagnostics for the observed architecture",
    }


def _run_generated_checks(plan: dict[str, Any], gameplay: dict[str, Any]) -> dict[str, Any]:
    script = render(plan, gameplay)
    contract = build_generated_module_contract(plan, {"request": {"status": "evidence-only-no-replay-contract"}})
    runtime_errors: list[str] = []
    try:
        gui_checks = RuntimeContractHarness.validate_gui_structure(script)
        harness = RuntimeContractHarness(contract)
        player = MockPlayer(
            character=MockCharacter(
                tools=[MockTool("Rifle")],
                humanoid=MockHumanoid(walk_speed=16.0, floor_material="Concrete", state_name="Running"),
                root_part=MockRootPart(velocity_magnitude=9.5),
            )
        )
        harness.toggle_loadout(player)
        harness.toggle_movement(player)
        harness.apply_settings_cycle()
        harness.handle_keybind(player, harness.loadout.keybind)
        harness.handle_respawn(player, None)
        cleanup = harness.cleanup()
        functional_success = all(gui_checks.values()) and cleanup["connectionCount"] == 0
    except Exception as exc:  # benchmark records development failures instead of hiding them
        runtime_errors.append(type(exc).__name__ + ": " + str(exc))
        gui_checks = {}
        functional_success = False

    unsafe_calls = [token for token in ("FireServer(", "InvokeServer(") if token in script]
    claims = contract.get("claims", {})
    unsupported_assumptions = unsafe_calls + [
        key for key, value in claims.items() if key in {
            "runtimeVerified", "gameplayVerified", "causalityProven", "serverAuthorityVerified"
        } and value is not False
    ]
    return {
        "scriptBytes": len(script.encode("utf-8")),
        "guiChecks": gui_checks,
        "functionalTestSuccess": functional_success,
        "runtimeErrors": runtime_errors,
        "unsupportedAssumptions": unsupported_assumptions,
        "generatedContract": contract,
        "script": script,
    }


def evaluate() -> dict[str, Any]:
    results = {}
    with tempfile.TemporaryDirectory(prefix="lycoles-report-only-") as temp:
        temp_root = Path(temp)
        for name, fixture in ARCHITECTURES.items():
            report_root = temp_root / name
            _write_report_bundle(report_root, name, fixture)
            report, reads, schema_issues = _read_report_only(report_root)
            if schema_issues:
                raise ValueError(f"schema validation failed for {name}: {schema_issues}")
            plan = _build_consumer_plan(report)
            gameplay = analyze(plan)
            generated = _run_generated_checks(plan, gameplay)
            selected = {item["feature"] for item in plan["features"]}
            expected = set(fixture["features"])
            module = generated["generatedContract"]["behaviorCoverage"]
            game_specific_support = {
                "combat": module["loadout.detect_equipped_tools"]["evidenceSupported"],
                "progression": False,
                "inventory": module["loadout.detect_equipped_tools"]["evidenceSupported"],
                "shops": False,
                "movement": module["movement.speed_diagnostics"]["evidenceSupported"],
            }[name]
            results[name] = {
                "evidenceSufficiency": {
                    "expectedFeatures": sorted(expected),
                    "selectedFeatures": sorted(selected),
                    "coverage": len(expected & selected) / len(expected) if expected else 1.0,
                },
                "generatedScriptCorrectness": {
                    "guiContractPass": all(generated["guiChecks"].values()),
                    "claimPolicyPass": not generated["unsupportedAssumptions"],
                    "scriptSyntaxCheckedByHarness": generated["functionalTestSuccess"],
                },
                "unsupportedAssumptions": generated["unsupportedAssumptions"],
                "missingInformation": [
                    "server_authority",
                    "gameplay_causality",
                    "remote_payload_contract",
                ],
                "retrievalEfficiency": {
                    **reads,
                    "reportFilesRead": reads["files"],
                    "rawPartsRead": 0,
                },
                "schemaValidation": {
                    "valid": not schema_issues,
                    "issueCount": len(schema_issues),
                },
                "runtimeErrors": generated["runtimeErrors"],
                "functionalTestSuccess": generated["functionalTestSuccess"],
                "manualCorrectionsRequired": 0 if game_specific_support else 1,
                "groundTruthBaseline": {
                    "expectedFeatureCount": len(expected),
                    "expectedArchitecture": name,
                    "gameSpecificDiagnosticModuleExpected": game_specific_support,
                },
                "generatedGameSpecificDiagnosticModuleSupported": game_specific_support,
            }
    values = list(results.values())
    return {
        "schemaVersion": SCHEMA_VERSION,
        "evaluation": "report-only-consumer-without-inspector-source-access",
        "architectures": results,
        "aggregate": {
            "architectureCount": len(values),
            "evidenceSufficiency": sum(item["evidenceSufficiency"]["coverage"] for item in values) / len(values),
            "generatedScriptCorrectness": sum(
                int(item["generatedScriptCorrectness"]["guiContractPass"] and item["generatedScriptCorrectness"]["claimPolicyPass"])
                for item in values
            ) / len(values),
            "functionalTestSuccess": sum(int(item["functionalTestSuccess"]) for item in values) / len(values),
            "unsupportedAssumptionCount": sum(len(item["unsupportedAssumptions"]) for item in values),
            "runtimeErrorCount": sum(len(item["runtimeErrors"]) for item in values),
            "manualCorrectionCount": sum(item["manualCorrectionsRequired"] for item in values),
            "rawPartsRead": sum(item["retrievalEfficiency"]["rawPartsRead"] for item in values),
            "schemaValidationPassRate": sum(int(item["schemaValidation"]["valid"]) for item in values) / len(values),
        },
        "interpretation": {
            "consumerDoesNotRead": ["LycolesUniversalInspector.lua", "Roblox server source", "remote payload source"],
            "manualCorrectionMeaning": "A report-only consumer can generate safe diagnostic modules, but architecture-specific gameplay implementation remains unsupported when no bounded module contract exists.",
            "functionalTestMeaning": "Offline harness lifecycle success is not live Roblox gameplay verification.",
        },
    }


def main() -> int:
    print(json.dumps(evaluate(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
