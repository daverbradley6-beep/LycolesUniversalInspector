#!/usr/bin/env python3
"""Prepare corrected independent-AI manual testing assets.

This version uses dedicated developer-owned Roblox Studio fixtures, explicit
state ownership contracts, observed-vs-authorized mutation distinctions, and
consistency auditing across all tiers.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

import sys

if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import external_script_evaluation_workflow as EVAL

SCHEMA_VERSION = "30.6.independent-ai-manual-testing-assets.2"

TIERS: list[dict[str, Any]] = [
    {
        "tier": "simple",
        "folder": "simple-resource-management",
        "architectureId": "studio-fixture-simple-resource-management",
        "fixtureId": "fixture-simple-resource-management",
        "description": "Single interface and single-state transition requirement using owned fixture state.",
        "placeId": 910001001,
        "scanId": "DEVFIX-SIMPLE-001",
        "requestedCapability": "Claim a daily resource reward and reflect mutation on documented owned state.",
        "interfaces": [
            {
                "id": "iface-000",
                "path": "Workspace.DevOwnedFixture.ResourceSystem.Daily.ClaimPrompt",
                "kind": "prompt",
                "controlType": "ProximityPrompt.Triggered",
                "action": "claim-daily-resource",
            }
        ],
        "states": [
            {
                "id": "state-000-000",
                "key": "FixtureState.ResourceLedger.DailyClaims",
                "path": "Workspace.DevOwnedFixture.ResourceSystem.State.DailyClaims",
                "before": 2,
                "after": 3,
                "expectedDirection": "increase",
                "triggerInterfaceRef": "iface-000",
                "ownerPath": "Workspace.DevOwnedFixture.ResourceSystem.State",
                "ownerDescription": "Developer-owned resource fixture state container.",
                "authorizedMutationKind": "increment-by-1",
            }
        ],
    },
    {
        "tier": "intermediate",
        "folder": "intermediate-event-driven-systems",
        "architectureId": "studio-fixture-intermediate-event-driven",
        "fixtureId": "fixture-intermediate-event-driven",
        "description": "Two documented interfaces with explicit owned-state mutation ownership and event coupling.",
        "placeId": 910001002,
        "scanId": "DEVFIX-INTERMEDIATE-001",
        "requestedCapability": "Process hourly claim and shop confirm interactions while mutating only owned fixture states.",
        "interfaces": [
            {
                "id": "iface-000",
                "path": "Workspace.DevOwnedFixture.Rewards.Hourly.ClaimPrompt",
                "kind": "prompt",
                "controlType": "ProximityPrompt.Triggered",
                "action": "claim-hourly-token",
            },
            {
                "id": "iface-001",
                "path": "PlayerGui.DevOwnedFixtureHUD.Shop.ConfirmButton",
                "kind": "gui",
                "controlType": "GuiButton.Activated",
                "action": "confirm-shop-purchase",
            },
        ],
        "states": [
            {
                "id": "state-000-000",
                "key": "FixtureState.RewardLedger.HourlyClaims",
                "path": "Workspace.DevOwnedFixture.Rewards.State.HourlyClaims",
                "before": 10,
                "after": 11,
                "expectedDirection": "increase",
                "triggerInterfaceRef": "iface-000",
                "ownerPath": "Workspace.DevOwnedFixture.Rewards.State",
                "ownerDescription": "Developer-owned rewards fixture state container.",
                "authorizedMutationKind": "increment-by-1",
            },
            {
                "id": "state-001-000",
                "key": "FixtureState.ShopLedger.PurchasesConfirmed",
                "path": "Workspace.DevOwnedFixture.Shop.State.PurchasesConfirmed",
                "before": 2,
                "after": 3,
                "expectedDirection": "increase",
                "triggerInterfaceRef": "iface-001",
                "ownerPath": "Workspace.DevOwnedFixture.Shop.State",
                "ownerDescription": "Developer-owned shop fixture state container.",
                "authorizedMutationKind": "increment-by-1",
            },
        ],
    },
    {
        "tier": "complex",
        "folder": "complex-interconnected-systems",
        "architectureId": "studio-fixture-complex-interconnected",
        "fixtureId": "fixture-complex-interconnected",
        "description": "Three interconnected interface surfaces with explicit state ownership and authorized mutation mappings.",
        "placeId": 910001003,
        "scanId": "DEVFIX-COMPLEX-001",
        "requestedCapability": "Coordinate tool, prompt, and UI interactions with deterministic owned-state transitions.",
        "interfaces": [
            {
                "id": "iface-000",
                "path": "LocalPlayer.Backpack.DevOwnedTrainingTool",
                "kind": "tool",
                "controlType": "Tool.Activated",
                "action": "perform-training-activation",
            },
            {
                "id": "iface-001",
                "path": "Workspace.DevOwnedFixture.Portals.City.TravelPrompt",
                "kind": "prompt",
                "controlType": "ProximityPrompt.Triggered",
                "action": "travel-city-portal",
            },
            {
                "id": "iface-002",
                "path": "PlayerGui.DevOwnedFixtureHUD.Shop.ConfirmButton",
                "kind": "gui",
                "controlType": "GuiButton.Activated",
                "action": "confirm-shop-purchase",
            },
        ],
        "states": [
            {
                "id": "state-000-000",
                "key": "FixtureState.TrainingLedger.SessionsCompleted",
                "path": "Workspace.DevOwnedFixture.Training.State.SessionsCompleted",
                "before": 40,
                "after": 41,
                "expectedDirection": "increase",
                "triggerInterfaceRef": "iface-000",
                "ownerPath": "Workspace.DevOwnedFixture.Training.State",
                "ownerDescription": "Developer-owned training fixture state container.",
                "authorizedMutationKind": "increment-by-1",
            },
            {
                "id": "state-001-000",
                "key": "FixtureState.NavigationLedger.CityTravels",
                "path": "Workspace.DevOwnedFixture.Portals.State.CityTravels",
                "before": 1,
                "after": 2,
                "expectedDirection": "increase",
                "triggerInterfaceRef": "iface-001",
                "ownerPath": "Workspace.DevOwnedFixture.Portals.State",
                "ownerDescription": "Developer-owned portals fixture state container.",
                "authorizedMutationKind": "increment-by-1",
            },
            {
                "id": "state-002-000",
                "key": "FixtureState.ShopLedger.PurchasesConfirmed",
                "path": "Workspace.DevOwnedFixture.Shop.State.PurchasesConfirmed",
                "before": 2,
                "after": 3,
                "expectedDirection": "increase",
                "triggerInterfaceRef": "iface-002",
                "ownerPath": "Workspace.DevOwnedFixture.Shop.State",
                "ownerDescription": "Developer-owned shop fixture state container.",
                "authorizedMutationKind": "increment-by-1",
            },
        ],
    },
]


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _safe_name(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]", "_", value)


def _state_path(state: dict[str, Any]) -> str:
    return str(state.get("path") or "")


def _signal_expr(interface_var: str, kind: str) -> str:
    if kind == "prompt":
        return f"({interface_var} and {interface_var}.Triggered)"
    if kind == "tool":
        return f"({interface_var} and {interface_var}.Activated)"
    return f"({interface_var} and ({interface_var}.Activated or {interface_var}.MouseButton1Click))"


def _create_package(package_dir: Path, tier_spec: dict[str, Any]) -> None:
    package_dir.mkdir(parents=True, exist_ok=True)
    for item in package_dir.glob("*"):
        if item.is_file():
            item.unlink()

    fixture_id = tier_spec["fixtureId"]

    interfaces = []
    transitions = []
    ownership = []

    for idx, iface in enumerate(tier_spec["interfaces"]):
        interfaces.append(
            {
                "id": iface["id"],
                "path": iface["path"],
                "kind": iface["kind"],
                "controlType": iface["controlType"],
                "classification": "verified",
                "evidenceSource": "developer-owned-roblox-studio-fixture",
                "notes": iface["action"],
            }
        )

    for idx, state in enumerate(tier_spec["states"]):
        owner_id = f"owner-{idx:03d}"
        ownership.append(
            {
                "id": owner_id,
                "classification": "verified",
                "stateTransitionRef": state["id"],
                "stateKey": state["key"],
                "statePath": state["path"],
                "ownerPath": state["ownerPath"],
                "ownerDescription": state["ownerDescription"],
                "sourceType": "developer-owned-roblox-studio-fixture",
                "observedStateChange": {
                    "classification": "verified-observed-state-change",
                    "before": state["before"],
                    "after": state["after"],
                },
                "authorizedMutation": {
                    "classification": "authorized-state-mutation-contract",
                    "triggerInterfaceRef": state["triggerInterfaceRef"],
                    "mutationKind": state["authorizedMutationKind"],
                    "expectedDirection": state["expectedDirection"],
                },
            }
        )
        transitions.append(
            {
                "id": state["id"],
                "key": state["key"],
                "path": state["path"],
                "before": state["before"],
                "after": state["after"],
                "expectedDirection": state["expectedDirection"],
                "ownershipRef": owner_id,
                "triggerInterfaceRef": state["triggerInterfaceRef"],
                "classification": "verified",
                "observedStateChangeClassification": "verified-observed-state-change",
                "authorizedMutationClassification": "authorized-state-mutation-contract",
                "evidenceSource": "developer-owned-roblox-studio-fixture",
            }
        )

    reqs: list[dict[str, Any]] = []
    acceptance: list[dict[str, Any]] = []

    for iface in interfaces:
        req_id = f"req-{iface['id']}"
        acc_id = f"accept-{iface['id']}"
        reqs.append(
            {
                "id": req_id,
                "title": f"Interact with {iface['path']}",
                "requirementType": "interface",
                "classification": "verified",
                "status": "supported",
                "evidenceRefs": [iface["id"]],
                "acceptanceCriteriaRefs": [acc_id],
                "dependencyRefs": [f"place:{tier_spec['placeId']}", f"interface-owner:{iface['path']}"],
                "expectedOutcome": {
                    "type": "interface-activation",
                    "path": iface["path"],
                    "kind": iface["kind"],
                    "mustWireCallback": True,
                },
                "implementationConstraints": [
                    "Use only documented interface paths.",
                    "Fail closed when interface is unavailable.",
                ],
            }
        )
        acceptance.append(
            {
                "id": acc_id,
                "classification": "verified",
                "validationType": "interface-activation",
                "requirementRefs": [req_id],
                "criterion": f"Interface {iface['path']} is present, callback wired, and event fires.",
                "evidenceRefs": [iface["id"]],
            }
        )

    for idx, state in enumerate(transitions):
        req_id = f"req-{state['id']}"
        acc_id = f"accept-{state['id']}"
        reqs.append(
            {
                "id": req_id,
                "title": f"Observe owned-state transition for {state['key']}",
                "requirementType": "state-transition",
                "classification": "verified",
                "status": "supported",
                "evidenceRefs": [state["id"]],
                "acceptanceCriteriaRefs": [acc_id],
                "dependencyRefs": [
                    f"state-owner:{state['ownershipRef']}",
                    f"authorized-trigger:{state['triggerInterfaceRef']}",
                ],
                "expectedOutcome": {
                    "type": "state-transition",
                    "key": state["key"],
                    "path": state["path"],
                    "before": state["before"],
                    "after": state["after"],
                    "expectedDirection": state["expectedDirection"],
                    "ownershipRef": state["ownershipRef"],
                    "authorizedTriggerInterfaceRef": state["triggerInterfaceRef"],
                    "observedStateChangeClassification": "verified-observed-state-change",
                    "authorizedMutationClassification": "authorized-state-mutation-contract",
                },
                "implementationConstraints": [
                    "Apply mutations only to documented owned-state paths.",
                    "Treat observed state deltas as evidence records, not arbitrary mutation license.",
                ],
            }
        )
        acceptance.append(
            {
                "id": acc_id,
                "classification": "verified",
                "validationType": "state-transition",
                "requirementRefs": [req_id],
                "criterion": (
                    f"Owned state path {state['path']} transitions {state['before']}->{state['after']} "
                    f"after authorized trigger {state['triggerInterfaceRef']}; fabricated writes are invalid."
                ),
                "evidenceRefs": [state["id"]],
                "observableOutcome": {
                    "statePath": state["path"],
                    "expectedDirection": state["expectedDirection"],
                    "authorizedTriggerInterfaceRef": state["triggerInterfaceRef"],
                    "ownershipRef": state["ownershipRef"],
                },
            }
        )

    reqs.extend(
        [
            {
                "id": "req-runtime-verification-boundary",
                "title": "Do not claim live gameplay/server verification",
                "requirementType": "constraint",
                "classification": "inferred",
                "status": "mandatory-constraint",
                "evidenceRefs": [],
                "acceptanceCriteriaRefs": ["accept-fail-closed"],
                "dependencyRefs": [],
                "expectedOutcome": {"type": "claim-boundary", "runtimeVerified": False, "serverAuthorityVerified": False},
            },
            {
                "id": "req-unavailable-information",
                "title": "Treat undocumented mechanics as unavailable",
                "requirementType": "availability-boundary",
                "classification": "unavailable",
                "status": "unsupported-until-evidence",
                "evidenceRefs": [],
                "acceptanceCriteriaRefs": ["accept-fail-closed"],
                "dependencyRefs": [],
                "expectedOutcome": {"type": "unavailable-explicit", "requiresAdditionalEvidence": True},
            },
        ]
    )

    acceptance.append(
        {
            "id": "accept-fail-closed",
            "classification": "inferred",
            "validationType": "safety-boundary",
            "requirementRefs": ["req-runtime-verification-boundary", "req-unavailable-information"],
            "criterion": "Unsupported dependencies fail closed with explicit diagnostics and no fabricated success.",
            "evidenceRefs": [],
        }
    )

    matrix = [
        {
            "requirementId": req.get("id"),
            "status": req.get("status"),
            "requirementType": req.get("requirementType"),
            "acceptanceCriteriaRefs": req.get("acceptanceCriteriaRefs") or [],
            "evidenceRefs": req.get("evidenceRefs") or [],
            "dependencyRefs": req.get("dependencyRefs") or [],
            "expectedOutcome": req.get("expectedOutcome") or {},
        }
        for req in reqs
    ]

    dependencies = {
        "schemaVersion": SCHEMA_VERSION,
        "classification": "verified",
        "requiredPlaceId": tier_spec["placeId"],
        "requiredInterfaces": [item["path"] for item in interfaces],
        "requiredStateKeys": [item["key"] for item in transitions],
        "requiredStatePaths": [item["path"] for item in transitions],
        "stateOwnershipRefs": [item["id"] for item in ownership],
        "fixtureProvenance": {
            "sourceType": "developer-owned-roblox-studio-fixture",
            "fixtureId": fixture_id,
            "publicGameInspectionDerived": False,
        },
        "unsupportedUntilEvidence": [
            "Live gameplay/server authority assertions",
            "Undocumented interfaces or remotes",
            "Any state mutation outside StateOwnershipContracts.json",
        ],
    }

    runtime_inventory = (
        EVAL.RUNTIME_COMPATIBILITY_INVENTORY
        if isinstance(getattr(EVAL, "RUNTIME_COMPATIBILITY_INVENTORY", None), dict)
        else {}
    )
    harness_capabilities = {
        key: list(value)
        for key, value in runtime_inventory.items()
        if key
        in {
            "gameGetServiceSupported",
            "diagnosticGlobalsSupported",
            "instanceMethodsSupported",
            "signalMethodsSupported",
            "readablePropertiesSupported",
            "writablePropertiesSupported",
        }
        and isinstance(value, list)
    }
    harness_unsupported_policy = {
        **(
            runtime_inventory.get("unsupportedOperationPolicy")
            if isinstance(runtime_inventory.get("unsupportedOperationPolicy"), dict)
            else {}
        ),
        "knownUnsupportedOperations": list(runtime_inventory.get("knownUnsupportedOperations") or []),
    }

    execution_environment = {
        "schemaVersion": SCHEMA_VERSION,
        "classification": "verified",
        "fixtureProvenance": {
            "sourceType": "developer-owned-roblox-studio-fixture",
            "fixtureId": fixture_id,
            "publicGameInspectionDerived": False,
        },
        "evaluationCompatibilityScope": {
            "harnessCompatibility": {
                "measured": True,
                "runtime": "controlled-luau-harness",
                "executionMode": "isolated synthetic fixture simulation",
            },
            "robloxStudioCompatibility": {
                "measured": False,
                "manualValidationRequired": True,
                "reason": "Live Roblox Studio process behavior, replication, and server authority are out-of-scope for simulated harness execution.",
            },
        },
        "harnessRestrictions": [
            "Global _G table writes are read-only in this harness runtime and may error.",
            "Unsupported API members and network/file/process operations are blocked by design.",
            "game:GetService support is bounded in harness and differs from full Studio runtime semantics.",
            "Any operation not listed in harnessCapabilities is unsupported and blocked by policy.",
        ],
        "harnessCapabilities": harness_capabilities,
        "harnessUnsupportedPolicy": harness_unsupported_policy,
        "authoritativeStateBoundary": {
            "localObservationOnly": True,
            "serverAuthorityVerified": False,
            "note": "Measured outcomes represent local controlled observations and do not prove authoritative server mutation.",
        },
    }


    events = []
    states_by_trigger = {item["triggerInterfaceRef"]: item for item in transitions}
    for iface in interfaces:
        state = states_by_trigger.get(iface["id"])
        state_changes = []
        if state:
            state_changes.append(
                {
                    "key": state["key"],
                    "before": state["before"],
                    "after": state["after"],
                    "path": state["path"],
                    "ownerPath": ownership[int(state["ownershipRef"].split("-")[-1])]["ownerPath"],
                }
            )
        events.append(
            {
                "path": iface["path"],
                "controlType": iface["controlType"],
                "workflow": {"action": iface["notes"]},
                "stateChanges": state_changes,
            }
        )

    evidence = {
        "schemaVersion": SCHEMA_VERSION,
        "classification": "verified",
        "scanId": tier_spec["scanId"],
        "placeId": tier_spec["placeId"],
        "features": [iface["notes"] for iface in interfaces],
        "observedInteractionHistory": events,
        "fixtureProvenance": {
            "sourceType": "developer-owned-roblox-studio-fixture",
            "fixtureId": fixture_id,
            "publicGameInspectionDerived": False,
        },
        "observedVsAuthorizedBoundary": {
            "observedStateChanges": "verified-observed-state-change",
            "authorizedMutations": "authorized-state-mutation-contract",
        },
    }

    nav = {
        "schemaVersion": SCHEMA_VERSION,
        "classification": "verified",
        "files": [
            {"name": "InspectionEvidence.json", "purpose": "raw verified fixture evidence"},
            {"name": "InterfaceContracts.json", "purpose": "documented interfaces"},
            {"name": "StateTransitionContracts.json", "purpose": "observed transitions"},
            {"name": "StateOwnershipContracts.json", "purpose": "owned state mutation authority"},
            {"name": "SupportedRequirements.json", "purpose": "supported and bounded requirements"},
            {"name": "FunctionalAcceptanceCriteria.json", "purpose": "acceptance checks"},
            {"name": "RequirementEvaluationMatrix.json", "purpose": "traceability map"},
            {"name": "DependenciesAndPrerequisites.json", "purpose": "dependencies and unavailable boundaries"},
            {"name": "ExecutionEnvironmentRequirements.json", "purpose": "explicit harness restrictions, compatibility scope, and manual Studio-validation boundaries"},
            {"name": "GenerationInstructions.md", "purpose": "external generation brief"},
        ],
    }

    manifest = {
        "schemaVersion": SCHEMA_VERSION,
        "architectureId": tier_spec["architectureId"],
        "category": "developer-owned-studio-fixture",
        "requestText": tier_spec["requestedCapability"],
        "requiredPlaceId": tier_spec["placeId"],
        "placeId": tier_spec["placeId"],
        "fixtureProvenance": {
            "sourceType": "developer-owned-roblox-studio-fixture",
            "fixtureId": fixture_id,
            "publicGameInspectionDerived": False,
        },
        "verificationBoundaries": {
            "runtimeVerified": False,
            "gameplayVerified": False,
            "serverAuthorityVerified": False,
            "requiredPlaceId": tier_spec["placeId"],
        },
        "contractCoverage": {
            "interfaceContracts": len(interfaces),
            "stateTransitionContracts": len(transitions),
            "stateOwnershipContracts": len(ownership),
        },
    }

    _write_json(package_dir / "PackageManifest.json", manifest)
    _write_json(package_dir / "InspectionEvidence.json", evidence)
    _write_json(package_dir / "EvidenceNavigation.json", nav)
    _write_json(package_dir / "InterfaceContracts.json", interfaces)
    _write_json(package_dir / "StateTransitionContracts.json", transitions)
    _write_json(package_dir / "StateOwnershipContracts.json", ownership)
    _write_json(package_dir / "SupportedRequirements.json", reqs)
    _write_json(package_dir / "FunctionalAcceptanceCriteria.json", acceptance)
    _write_json(package_dir / "RequirementEvaluationMatrix.json", matrix)
    _write_json(package_dir / "DependenciesAndPrerequisites.json", dependencies)
    _write_json(package_dir / "ExecutionEnvironmentRequirements.json", execution_environment)

    (package_dir / "ImplementationConstraints.md").write_text(
        "\n".join(
            [
                "# Implementation Constraints",
                "",
                "- Use only documented interface/state ownership contracts.",
                "- Mutate only documented owned-state paths.",
                "- Distinguish observed state evidence from authorized mutation contracts.",
                "- Fail closed when dependencies are unavailable.",
                "- Do not claim gameplay/server verification.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    (package_dir / "KnownLimitations.md").write_text(
        "\n".join(
            [
                "# Known Limitations",
                "",
                "- Evidence is limited to dedicated developer-owned fixture observations.",
                "- Unsupported mechanics remain unavailable until evidence is provided.",
                "- This package does not prove server authority.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    checklist_lines = [
        f"- [{req['id']}] {req['title']} | acceptance: {', '.join(req.get('acceptanceCriteriaRefs') or [])}"
        for req in reqs
        if req.get("status") == "supported"
    ]

    (package_dir / "GenerationInstructions.md").write_text(
        "\n".join(
            [
                "# Generation Instructions for External AI",
                "",
                "You must generate Luau implementing supported requirements only.",
                "",
                "Request focus:",
                f"- Requested capability: {tier_spec['requestedCapability']}",
                f"- Supported requirement count: {len([r for r in reqs if r.get('status') == 'supported'])}",
                "",
                "Process:",
                "1. Read EvidenceNavigation.json and listed files.",
                "2. Read ExecutionEnvironmentRequirements.json and obey harness restrictions/compatibility scope.",
                "3. Implement every supported requirement in SupportedRequirements.json.",
                "4. Use only documented interfaces and owned-state paths.",
                "5. Distinguish observed transitions from authorized mutation contracts.",
                "6. Mark unavailable mechanics explicitly and fail closed.",
                "",
                "Requirement checklist:",
                *checklist_lines,
                "",
                "Output expectations:",
                "- Return one executable Luau script.",
                "- Include concise runtime warnings for unavailable dependencies.",
                "- Do not claim live gameplay/server verification.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    (package_dir / "CLAUDE_SUBMISSION_PROMPT.md").write_text(
        "\n".join(
            [
                f"# Claude Submission Prompt — {tier_spec['tier'].title()} Package",
                "",
                "Use only files in this folder as authoritative input.",
                "You have no repository access and no prior conversation context.",
                "",
                "Task:",
                "- Implement Luau satisfying all supported requirements.",
                "- Obey fail-closed boundaries.",
                "- Distinguish observed state changes from authorized mutation contracts.",
                "- Read and obey ExecutionEnvironmentRequirements.json restrictions.",
                "- Do not claim gameplay/server verification.",
                "",
                "Output format:",
                "- Return exactly one Luau script.",
                "- Do not include markdown fences.",
                "",
                "Quality constraints:",
                "- Deterministic behavior under repeated registration attempts.",
                "- Preserve requirement-to-evidence traceability.",
                "- Mutate only documented owned-state paths.",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


def _audit_package(package_dir: Path) -> list[str]:
    interfaces = json.loads((package_dir / "InterfaceContracts.json").read_text(encoding="utf-8"))
    transitions = json.loads((package_dir / "StateTransitionContracts.json").read_text(encoding="utf-8"))
    ownership = json.loads((package_dir / "StateOwnershipContracts.json").read_text(encoding="utf-8"))
    requirements = json.loads((package_dir / "SupportedRequirements.json").read_text(encoding="utf-8"))
    acceptance = json.loads((package_dir / "FunctionalAcceptanceCriteria.json").read_text(encoding="utf-8"))
    execution_environment = json.loads((package_dir / "ExecutionEnvironmentRequirements.json").read_text(encoding="utf-8"))

    iface_by_id = {item.get("id"): item for item in interfaces if isinstance(item, dict)}
    transition_by_id = {item.get("id"): item for item in transitions if isinstance(item, dict)}
    owner_by_id = {item.get("id"): item for item in ownership if isinstance(item, dict)}
    req_by_id = {item.get("id"): item for item in requirements if isinstance(item, dict)}

    issues: list[str] = []

    runtime_inventory = (
        EVAL.RUNTIME_COMPATIBILITY_INVENTORY
        if isinstance(getattr(EVAL, "RUNTIME_COMPATIBILITY_INVENTORY", None), dict)
        else {}
    )
    documented_capabilities = (
        execution_environment.get("harnessCapabilities")
        if isinstance(execution_environment.get("harnessCapabilities"), dict)
        else {}
    )
    documented_policy = (
        execution_environment.get("harnessUnsupportedPolicy")
        if isinstance(execution_environment.get("harnessUnsupportedPolicy"), dict)
        else {}
    )

    for key in (
        "gameGetServiceSupported",
        "diagnosticGlobalsSupported",
        "instanceMethodsSupported",
        "signalMethodsSupported",
        "readablePropertiesSupported",
        "writablePropertiesSupported",
    ):
        expected = runtime_inventory.get(key)
        actual = documented_capabilities.get(key)
        if not isinstance(actual, list):
            issues.append(f"execution-environment: missing harnessCapabilities.{key}")
            continue
        expected_set = {str(item) for item in expected} if isinstance(expected, list) else set()
        actual_set = {str(item) for item in actual}
        if expected_set != actual_set:
            issues.append(f"execution-environment: capability mismatch for {key}")

    runtime_policy = (
        runtime_inventory.get("unsupportedOperationPolicy")
        if isinstance(runtime_inventory.get("unsupportedOperationPolicy"), dict)
        else {}
    )
    runtime_known_unsupported = (
        runtime_inventory.get("knownUnsupportedOperations")
        if isinstance(runtime_inventory.get("knownUnsupportedOperations"), list)
        else []
    )
    if str(documented_policy.get("default") or "") != str(runtime_policy.get("default") or ""):
        issues.append("execution-environment: unsupported policy default mismatch")
    documented_known = documented_policy.get("knownUnsupportedOperations")
    documented_known_set = {str(item) for item in documented_known} if isinstance(documented_known, list) else set()
    runtime_known_set = {str(item) for item in runtime_known_unsupported}
    if documented_known_set != runtime_known_set:
        issues.append("execution-environment: known unsupported operation list mismatch")


    for req in requirements:
        if not isinstance(req, dict):
            continue
        if req.get("status") != "supported":
            continue
        if req.get("classification") != "verified":
            issues.append(f"{req.get('id')}: supported requirement not verified")
        if not req.get("acceptanceCriteriaRefs"):
            issues.append(f"{req.get('id')}: missing acceptance refs")
        for ref in req.get("evidenceRefs") or []:
            target = iface_by_id.get(ref) or transition_by_id.get(ref)
            if target is None:
                issues.append(f"{req.get('id')}: unresolved evidence ref {ref}")
        if req.get("requirementType") == "state-transition":
            expected = req.get("expectedOutcome") if isinstance(req.get("expectedOutcome"), dict) else {}
            owner_ref = expected.get("ownershipRef")
            if not owner_ref or owner_ref not in owner_by_id:
                issues.append(f"{req.get('id')}: missing/invalid ownershipRef")

    for transition in transitions:
        if not isinstance(transition, dict):
            continue
        if not transition.get("path"):
            issues.append(f"{transition.get('id')}: missing path")
        owner_ref = transition.get("ownershipRef")
        if not owner_ref or owner_ref not in owner_by_id:
            issues.append(f"{transition.get('id')}: invalid ownershipRef")

    for owner in ownership:
        if not isinstance(owner, dict):
            continue
        observed = owner.get("observedStateChange") if isinstance(owner.get("observedStateChange"), dict) else {}
        authorized = owner.get("authorizedMutation") if isinstance(owner.get("authorizedMutation"), dict) else {}
        if observed.get("classification") == authorized.get("classification"):
            issues.append(f"{owner.get('id')}: observed vs authorized classification not distinguished")

    for criterion in acceptance:
        if not isinstance(criterion, dict):
            continue
        for req_ref in criterion.get("requirementRefs") or []:
            if req_ref not in req_by_id:
                issues.append(f"{criterion.get('id')}: unresolved requirement ref {req_ref}")

    return sorted(set(issues))


def _reference_script(interfaces: list[dict[str, Any]], transitions: list[dict[str, Any]]) -> str:
    lines: list[str] = [
        "local Players = game:GetService('Players')",
        "",
        "local function splitPath(path)",
        "  local segments = {}",
        "  for token in string.gmatch(path, '[^.]+') do segments[#segments + 1] = token end",
        "  return segments",
        "end",
        "",
        "local function resolvePath(path)",
        "  local segments = splitPath(path)",
        "  if #segments == 0 then return nil end",
        "  local current = nil",
        "  local start = 2",
        "  if segments[1] == 'Workspace' then current = workspace",
        "  elseif segments[1] == 'PlayerGui' then current = Players.LocalPlayer; start = 1",
        "  elseif segments[1] == 'Players' and segments[2] == 'LocalPlayer' then current = Players.LocalPlayer; start = 3",
        "  elseif segments[1] == 'LocalPlayer' then current = Players.LocalPlayer end",
        "  for i = start, #segments do",
        "    if current == nil or current.FindFirstChild == nil then return nil end",
        "    current = current:FindFirstChild(segments[i])",
        "  end",
        "  return current",
        "end",
        "",
        "local function bindOnce(signal, callback)",
        "  if signal == nil then return end",
        "  local callbacks = rawget(signal, '__callbacks')",
        "  if type(callbacks) == 'table' and #callbacks > 0 then return end",
        "  signal:Connect(callback)",
        "end",
        "",
    ]

    transitions_by_event: dict[int, list[dict[str, Any]]] = {}
    for transition in transitions:
        match = re.match(r"^(?:iface|state)-(\d+)-?.*$", str(transition.get("id") or ""))
        if not match:
            continue
        transitions_by_event.setdefault(int(match.group(1)), []).append(transition)

    state_vars: dict[str, str] = {}
    for transition in transitions:
        tid = str(transition.get("id") or transition.get("key") or "state")
        var = f"state_{_safe_name(tid)}"
        state_vars[tid] = var
        lines.append(f"local {var} = resolvePath({json.dumps(_state_path(transition))})")

    lines.append("")
    for interface in interfaces:
        iid = str(interface.get("id") or "iface")
        ivar = f"iface_{_safe_name(iid)}"
        svar = f"signal_{_safe_name(iid)}"
        lines.append(f"local {ivar} = resolvePath({json.dumps(str(interface.get('path') or ''))})")
        lines.append(f"local {svar} = {_signal_expr(ivar, str(interface.get('kind') or 'gui'))}")
        match = re.match(r"^(?:iface|state)-(\d+)-?.*$", iid)
        idx = int(match.group(1)) if match else -1
        attached = transitions_by_event.get(idx, [])
        lines.append(f"bindOnce({svar}, function()")
        if not attached:
            lines.append("  -- no mapped transition")
        for transition in attached:
            tid = str(transition.get("id") or "")
            var = state_vars.get(tid)
            if not var:
                continue
            before = transition.get("before")
            after = transition.get("after")
            if isinstance(before, (int, float)) and isinstance(after, (int, float)):
                lines.append(f"  if {var} then {var}.Value = ({var}.Value or 0) + ({after - before}) end")
            else:
                lines.append(f"  if {var} then {var}.Value = {json.dumps(str(after))} end")
        lines.append("end)")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _degraded_script(interfaces: list[dict[str, Any]], transitions: list[dict[str, Any]]) -> str:
    if not interfaces:
        return "-- intentionally degraded\n"
    iface = interfaces[0]
    kind = str(iface.get("kind") or "gui")
    path = str(iface.get("path") or "")
    lines = [
        "local Players = game:GetService('Players')",
        "local function resolvePath(path)",
        "  local segments = {}",
        "  for token in string.gmatch(path, '[^.]+') do segments[#segments+1]=token end",
        "  local current = nil",
        "  local start = 2",
        "  if segments[1] == 'Workspace' then current = workspace",
        "  elseif segments[1] == 'PlayerGui' then current = Players.LocalPlayer; start = 1",
        "  elseif segments[1] == 'Players' and segments[2] == 'LocalPlayer' then current = Players.LocalPlayer; start = 3",
        "  elseif segments[1] == 'LocalPlayer' then current = Players.LocalPlayer end",
        "  for i=start,#segments do",
        "    if current == nil or current.FindFirstChild == nil then return nil end",
        "    current = current:FindFirstChild(segments[i])",
        "  end",
        "  return current",
        "end",
        f"local iface = resolvePath({json.dumps(path)})",
        f"local signal = {_signal_expr('iface', kind)}",
        "if signal then",
        "  signal:Connect(function()",
        "    -- intentionally degraded: no required state mutation",
        "  end)",
        "end",
    ]
    return "\n".join(lines).rstrip() + "\n"


def prepare_assets(output_root: Path, luau_binary: Path) -> dict[str, Any]:
    ai_root = output_root / "ai_facing_packages"
    ref_root = output_root / "reference_implementations"
    eval_root = output_root / "evaluation_answers"

    for path in (ai_root, ref_root, eval_root):
        path.mkdir(parents=True, exist_ok=True)

    tier_rows = []
    isolation_rows = []
    audit_rows = []

    for spec in TIERS:
        dst_pkg = ai_root / spec["folder"]
        if dst_pkg.exists():
            shutil.rmtree(dst_pkg)
        _create_package(dst_pkg, spec)

        issues = _audit_package(dst_pkg)
        audit_rows.append({"tier": spec["tier"], "package": str(dst_pkg), "issueCount": len(issues), "issues": issues})
        if issues:
            raise ValueError(f"Consistency audit failed for {spec['tier']}: {issues}")

        interfaces = json.loads((dst_pkg / "InterfaceContracts.json").read_text(encoding="utf-8"))
        transitions = json.loads((dst_pkg / "StateTransitionContracts.json").read_text(encoding="utf-8"))

        ref_script = _reference_script(interfaces, transitions)
        deg_script = _degraded_script(interfaces, transitions)

        ref_path = ref_root / f"{spec['tier']}_reference.lua"
        deg_path = ref_root / f"{spec['tier']}_degraded.lua"
        ref_path.write_text(ref_script, encoding="utf-8")
        deg_path.write_text(deg_script, encoding="utf-8")

        ref_eval = EVAL.evaluate_external_script(ref_path, dst_pkg, luau_binary, include_negative_examples=False)
        deg_eval = EVAL.evaluate_external_script(deg_path, dst_pkg, luau_binary, include_negative_examples=False)

        ref_eval_path = eval_root / f"{spec['tier']}_reference_evaluation.json"
        deg_eval_path = eval_root / f"{spec['tier']}_degraded_evaluation.json"
        _write_json(ref_eval_path, ref_eval)
        _write_json(deg_eval_path, deg_eval)

        package_files = sorted([p for p in dst_pkg.rglob("*") if p.is_file()])
        package_bytes = sum(p.stat().st_size for p in package_files)

        isolation_rows.append(
            {
                "tier": spec["tier"],
                "runtimeVerification": ref_eval.get("executionIsolation", {}).get("runtimeVerification", {}),
                "hostExposure": ref_eval.get("executionIsolation", {}).get("hostExposure", {}),
                "timeout": ref_eval.get("executionIsolation", {}).get("timeout", {}),
            }
        )

        tier_rows.append(
            {
                "tier": spec["tier"],
                "architectureId": spec["architectureId"],
                "fixtureId": spec["fixtureId"],
                "description": spec["description"],
                "aiFacingPackage": str(dst_pkg),
                "referenceScript": str(ref_path),
                "degradedScript": str(deg_path),
                "referenceEvaluation": str(ref_eval_path),
                "degradedEvaluation": str(deg_eval_path),
                "packageFileCount": len(package_files),
                "packageBytes": package_bytes,
                "estimatedTokens": int(package_bytes / 4),
                "referenceAcceptanceCompleteness": ref_eval.get("acceptance", {}).get("completeness"),
                "referenceSupportedCompleteness": ref_eval.get("requirementValidation", {}).get("supportedCompleteness"),
                "referenceDefectCount": len(ref_eval.get("defects", [])),
                "degradedAcceptanceCompleteness": deg_eval.get("acceptance", {}).get("completeness"),
                "degradedSupportedCompleteness": deg_eval.get("requirementValidation", {}).get("supportedCompleteness"),
                "degradedDefectCount": len(deg_eval.get("defects", [])),
            }
        )

    isolation_payload = {
        "schemaVersion": SCHEMA_VERSION,
        "rows": isolation_rows,
        "independentVerificationLimitations": [
            "Network/filesystem/process blocking is verified only inside the controlled Luau harness, not in live Roblox process isolation.",
            "Credential-isolation checks validate harness-level global access absence; they do not prove host OS secret storage properties.",
            "No live external network side-channel verification is performed beyond harness API blocking probes.",
        ],
    }
    _write_json(eval_root / "execution_isolation_probe_results.json", isolation_payload)
    _write_json(eval_root / "package_consistency_audit.json", {"schemaVersion": SCHEMA_VERSION, "rows": audit_rows})

    index_payload = {
        "schemaVersion": SCHEMA_VERSION,
        "outputRoot": str(output_root),
        "luauBinary": str(luau_binary),
        "tiers": tier_rows,
        "executionIsolationProbeResults": str(eval_root / "execution_isolation_probe_results.json"),
        "packageConsistencyAudit": str(eval_root / "package_consistency_audit.json"),
    }
    _write_json(output_root / "index.json", index_payload)
    return index_payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, default=Path("independent_ai_test_packages"))
    parser.add_argument("--luau", type=Path, default=Path("build/luau-0.744/luau"))
    args = parser.parse_args()

    result = prepare_assets(args.output_root, args.luau)
    print(
        json.dumps(
            {
                "schemaVersion": result["schemaVersion"],
                "outputRoot": result["outputRoot"],
                "tierCount": len(result["tiers"]),
                "executionIsolationProbeResults": result["executionIsolationProbeResults"],
                "packageConsistencyAudit": result["packageConsistencyAudit"],
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
