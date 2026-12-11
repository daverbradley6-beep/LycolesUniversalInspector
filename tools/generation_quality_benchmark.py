#!/usr/bin/env python3
"""Developer-controlled benchmark for evidence-assisted generation quality.

This benchmark evaluates pipeline quality against deterministic fixtures with
known mechanics, interfaces, transitions, and expected capability contracts.
It measures:
- functionality
- completeness
- accuracy
- reliability
- compatibility
- code-quality proxies
- deterministic validation vs live-verification boundaries

The benchmark does not claim gameplay/runtime verification.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
SCHEMA_VERSION = "30.6.generation-quality-benchmark.1"


def _load_module(name: str, filename: str):
    source = TOOLS / filename
    spec = importlib.util.spec_from_file_location(name, source)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


UNDERSTAND = _load_module("gqb_understand", "understand_gameplay.py")
ACTIONS = _load_module("gqb_actions", "discover_action_capabilities.py")
WORKFLOW = _load_module("gqb_workflow", "plan_generated_workflows.py")
READINESS = _load_module("gqb_readiness", "assess_generation_readiness.py")
GENERATE = _load_module("gqb_generate", "generate_script.py")
SERVICE = _load_module("gqb_service", "lycoles_generation_service.py")


def _feature(name: str, interactions: int = 1, candidates: int = 1) -> dict[str, Any]:
    return {
        "feature": name,
        "interactionEvents": interactions,
        "observedEvents": interactions,
        "verifiedClientOutcomes": 0,
        "clientCorroboratedEvents": 0,
        "temporalTransitionEvents": interactions,
        "observableOutcomeCandidates": candidates,
        "featureStateCorrelations": candidates,
        "featureGuiCorrelations": 0,
        "status": "observable-outcome-candidate-unverified" if candidates else "discovered",
        "implementationReady": False,
        "reason": "passive evidence",
    }


def _prompt_event(
    *,
    path: str,
    feature: str,
    action_text: str,
    object_text: str,
    state_key: str,
    before: Any,
    after: Any,
    workflow_action: str,
    transaction: str | None = None,
    sequence: int | None = None,
) -> dict[str, Any]:
    event: dict[str, Any] = {
        "path": path,
        "controlType": "ProximityPrompt.Triggered",
        "featureCandidate": feature,
        "controlMetadata": {
            "actionText": action_text,
            "objectText": object_text,
            "enabled": True,
            "holdDuration": 0,
            "maxActivationDistance": 12,
        },
        "stateChanges": [{"key": state_key, "before": before, "after": after}],
        "outcomeVerified": False,
        "workflow": {
            "phase": "initiated",
            "action": workflow_action,
            "confidence": "bounded-name-context-heuristic",
            "verified": False,
        },
    }
    if transaction:
        event["transactionId"] = transaction
    if sequence is not None:
        event["sequence"] = sequence
    return event


def _tool_event(
    *,
    path: str,
    feature: str,
    tooltip: str,
    state_key: str,
    before: Any,
    after: Any,
    workflow_action: str,
    transaction: str | None = None,
    sequence: int | None = None,
) -> dict[str, Any]:
    event: dict[str, Any] = {
        "path": path,
        "pathIdentity": [
            {"name": "LocalPlayer", "className": "Player", "ordinal": 1},
            {"name": "Backpack", "className": "Backpack", "ordinal": 1},
            {"name": path.split(".")[-1], "className": "Tool", "ordinal": 1},
        ],
        "controlType": "Tool.Activated",
        "featureCandidate": feature,
        "controlMetadata": {
            "tooltip": tooltip,
            "requiresHandle": False,
            "canBeDropped": False,
            "enabled": True,
            "manualActivationOnly": False,
        },
        "stateChanges": [{
            "key": state_key,
            "before": before,
            "after": after,
            "stateIdentityStatus": "component-resolved",
            "stateIdentity": [
                {"name": state_key.split(".")[0], "className": "Folder", "ordinal": 1},
                {"name": state_key.split(".")[-1], "className": "IntValue", "ordinal": 1},
            ],
        }],
        "outcomeVerified": False,
        "workflow": {
            "phase": "initiated",
            "action": workflow_action,
            "confidence": "bounded-name-context-heuristic",
            "verified": False,
        },
    }
    if transaction:
        event["transactionId"] = transaction
    if sequence is not None:
        event["sequence"] = sequence
    return event


def _gui_event(
    *,
    path: str,
    feature: str,
    text: str,
    state_key: str,
    before: Any,
    after: Any,
    workflow_action: str,
    transaction: str | None = None,
    sequence: int | None = None,
) -> dict[str, Any]:
    event: dict[str, Any] = {
        "path": path,
        "pathIdentity": [
            {"name": "PlayerGui", "className": "PlayerGui", "ordinal": 1},
            {"name": "HUD", "className": "ScreenGui", "ordinal": 1},
            {"name": path.split(".")[-2], "className": "Frame", "ordinal": 1},
            {"name": path.split(".")[-1], "className": "TextButton", "ordinal": 1},
        ],
        "controlType": "GuiButton.Activated",
        "featureCandidate": feature,
        "controlMetadata": {
            "controlClass": "TextButton",
            "text": text,
            "visible": True,
            "active": True,
            "selectable": True,
            "autoButtonColor": True,
            "interactable": True,
            "ancestorVisible": True,
            "screenEnabled": True,
            "withinScrollingBounds": True,
            "effectiveVisible": True,
        },
        "stateChanges": [{
            "key": state_key,
            "before": before,
            "after": after,
            "stateIdentityStatus": "component-resolved",
            "stateIdentity": [
                {"name": state_key.split(".")[0], "className": "Folder", "ordinal": 1},
                {"name": state_key.split(".")[-1], "className": "IntValue", "ordinal": 1},
            ],
        }],
        "outcomeVerified": False,
        "workflow": {
            "phase": "initiated",
            "action": workflow_action,
            "confidence": "bounded-name-context-heuristic",
            "verified": False,
        },
    }
    if transaction:
        event["transactionId"] = transaction
    if sequence is not None:
        event["sequence"] = sequence
    return event


def _fixture_plan(scan_id: str, place_id: int, request: str, features: list[dict[str, Any]], events: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "integrity": {
            "scanComplete": True,
            "placeId": place_id,
            "scanId": scan_id,
        },
        "requestedCapability": request,
        "features": features,
        "actionableObjects": [],
        "observedInteractionHistory": events,
    }


def benchmark_architectures() -> list[dict[str, Any]]:
    place = 85896571713843
    return [
        {
            "id": "resource-management",
            "category": "resource management",
            "referenceImplementation": {
                "mechanic": "daily reward claim prompt increments claim counter",
                "interfaces": ["Workspace.Rewards.Daily.ClaimPrompt"],
                "transitionKeys": ["Data.DailyClaims"],
            },
            "expected": {
                "systems": ["reward_collection"],
                "requestStatus": "generated-bounded-subset",
                "generatedKinds": ["proximity-prompt-trial"],
                "workflowAvailable": False,
            },
            "plan": _fixture_plan(
                "bench-resource",
                place,
                "Automatically claim the daily reward",
                [_feature("rewards", 1, 1)],
                [
                    _prompt_event(
                        path="Workspace.Rewards.Daily.ClaimPrompt",
                        feature="rewards",
                        action_text="Claim",
                        object_text="Daily Reward",
                        state_key="Data.DailyClaims",
                        before=2,
                        after=3,
                        workflow_action="claim",
                    )
                ],
            ),
        },
        {
            "id": "progression",
            "category": "progression",
            "referenceImplementation": {
                "mechanic": "training tool increments Strength stat",
                "interfaces": ["LocalPlayer.Backpack.Training Sword"],
                "transitionKeys": ["Data.Strength"],
            },
            "expected": {
                "systems": ["resource_progression"],
                "requestStatus": "generated-bounded-subset",
                "generatedKinds": ["official-tool-activation-trial"],
                "workflowAvailable": False,
            },
            "plan": _fixture_plan(
                "bench-progression",
                place,
                "Automatically train strength with the observed sword",
                [_feature("training", 1, 1)],
                [
                    _tool_event(
                        path="LocalPlayer.Backpack.Training Sword",
                        feature="training",
                        tooltip="Train",
                        state_key="Data.Strength",
                        before=10,
                        after=11,
                        workflow_action="train",
                    )
                ],
            ),
        },
        {
            "id": "inventory",
            "category": "inventory",
            "referenceImplementation": {
                "mechanic": "inventory equip button advances equipped-slot counter",
                "interfaces": ["PlayerGui.HUD.Inventory.Equip"],
                "transitionKeys": ["Data.EquippedSlots"],
            },
            "expected": {
                "systems": ["item_management"],
                "requestStatus": "generated-bounded-subset",
                "generatedKinds": ["guided-gui-activation-trial"],
                "workflowAvailable": False,
            },
            "plan": _fixture_plan(
                "bench-inventory",
                place,
                "Equip the highlighted inventory slot",
                [_feature("inventory", 1, 1)],
                [
                    _gui_event(
                        path="PlayerGui.HUD.Inventory.Equip",
                        feature="inventory",
                        text="Equip",
                        state_key="Data.EquippedSlots",
                        before=2,
                        after=3,
                        workflow_action="equip",
                    )
                ],
            ),
        },
        {
            "id": "shops-upgrades",
            "category": "shops and upgrades",
            "referenceImplementation": {
                "mechanic": "shop buy button increments upgrade tier",
                "interfaces": ["PlayerGui.HUD.Shop.Buy"],
                "transitionKeys": ["Data.Upgrades"],
            },
            "expected": {
                "systems": ["commerce"],
                "requestStatus": "generated-bounded-subset",
                "generatedKinds": ["guided-gui-activation-trial"],
                "workflowAvailable": False,
            },
            "plan": _fixture_plan(
                "bench-shops",
                place,
                "Buy the observed shop upgrade",
                [_feature("shops", 1, 1)],
                [
                    _gui_event(
                        path="PlayerGui.HUD.Shop.Buy",
                        feature="shops",
                        text="Buy Upgrade",
                        state_key="Data.Upgrades",
                        before=4,
                        after=5,
                        workflow_action="purchase",
                    )
                ],
            ),
        },
        {
            "id": "quests",
            "category": "quests",
            "referenceImplementation": {
                "mechanic": "quest claim prompt increments quest-complete counter",
                "interfaces": ["Workspace.Quests.Daily.ClaimPrompt"],
                "transitionKeys": ["Data.QuestsCompleted"],
            },
            "expected": {
                "systems": ["task_progression"],
                "requestStatus": "generated-bounded-subset",
                "generatedKinds": ["proximity-prompt-trial"],
                "workflowAvailable": False,
            },
            "plan": _fixture_plan(
                "bench-quests",
                place,
                "Automatically claim the completed quest reward",
                [_feature("quests", 1, 1)],
                [
                    _prompt_event(
                        path="Workspace.Quests.Daily.ClaimPrompt",
                        feature="quests",
                        action_text="Claim",
                        object_text="Quest Reward",
                        state_key="Data.QuestsCompleted",
                        before=7,
                        after=8,
                        workflow_action="claim",
                    )
                ],
            ),
        },
        {
            "id": "navigation",
            "category": "navigation",
            "referenceImplementation": {
                "mechanic": "teleport portal prompt advances world index",
                "interfaces": ["Workspace.WorldPortals.Desert.Prompt"],
                "transitionKeys": ["Data.WorldIndex"],
            },
            "expected": {
                "systems": ["navigation"],
                "requestStatus": "generated-bounded-subset",
                "generatedKinds": ["proximity-prompt-trial"],
                "workflowAvailable": False,
            },
            "plan": _fixture_plan(
                "bench-navigation",
                place,
                "Teleport to the observed Desert portal",
                [_feature("travel", 1, 1)],
                [
                    _prompt_event(
                        path="Workspace.WorldPortals.Desert.Prompt",
                        feature="travel",
                        action_text="Teleport",
                        object_text="Desert World",
                        state_key="Data.WorldIndex",
                        before=2,
                        after=3,
                        workflow_action="travel",
                    )
                ],
            ),
        },
        {
            "id": "combat-mechanics",
            "category": "combat mechanics",
            "referenceImplementation": {
                "mechanic": "combat tool hit increases hit counter",
                "interfaces": ["LocalPlayer.Backpack.Assault Rifle"],
                "transitionKeys": ["Data.Hits"],
            },
            "expected": {
                "systems": ["combat"],
                "requestStatus": "generated-bounded-subset",
                "generatedKinds": ["official-tool-activation-trial"],
                "workflowAvailable": False,
            },
            "plan": _fixture_plan(
                "bench-combat",
                place,
                "Attack with the observed weapon",
                [_feature("combat", 1, 1)],
                [
                    _tool_event(
                        path="LocalPlayer.Backpack.Assault Rifle",
                        feature="combat",
                        tooltip="Primary",
                        state_key="Data.Hits",
                        before=20,
                        after=21,
                        workflow_action="attack",
                    )
                ],
            ),
        },
        {
            "id": "abilities",
            "category": "abilities",
            "referenceImplementation": {
                "mechanic": "ability trigger button consumes mana",
                "interfaces": ["PlayerGui.HUD.Abilities.Blast"],
                "transitionKeys": ["Data.Mana"],
            },
            "expected": {
                "systems": ["combat"],
                "requestStatus": "generated-bounded-subset",
                "generatedKinds": ["guided-gui-activation-trial"],
                "workflowAvailable": False,
            },
            "plan": _fixture_plan(
                "bench-abilities",
                place,
                "Cast the Blast ability",
                [_feature("combat", 1, 1)],
                [
                    _gui_event(
                        path="PlayerGui.HUD.Abilities.Blast",
                        feature="combat",
                        text="Blast",
                        state_key="Data.Mana",
                        before=70,
                        after=50,
                        workflow_action="attack",
                    )
                ],
            ),
        },
        {
            "id": "character-state",
            "category": "character state",
            "referenceImplementation": {
                "mechanic": "rest action restores health",
                "interfaces": ["PlayerGui.HUD.Character.Rest"],
                "transitionKeys": ["Data.Health"],
            },
            "expected": {
                "systems": ["resource_progression"],
                "requestStatus": "generated-bounded-subset",
                "generatedKinds": ["guided-gui-activation-trial"],
                "workflowAvailable": False,
            },
            "plan": _fixture_plan(
                "bench-character",
                place,
                "Trigger rest action to restore health",
                [_feature("progression", 1, 1)],
                [
                    _gui_event(
                        path="PlayerGui.HUD.Character.Rest",
                        feature="progression",
                        text="Rest",
                        state_key="Data.Health",
                        before=55,
                        after=75,
                        workflow_action="train",
                    )
                ],
            ),
        },
        {
            "id": "user-interfaces",
            "category": "user interfaces",
            "referenceImplementation": {
                "mechanic": "settings apply button commits preference value",
                "interfaces": ["PlayerGui.HUD.Settings.Apply"],
                "transitionKeys": ["Data.SettingsVersion"],
            },
            "expected": {
                "systems": ["item_management"],
                "requestStatus": "generated-bounded-subset",
                "generatedKinds": ["guided-gui-activation-trial"],
                "workflowAvailable": False,
            },
            "plan": _fixture_plan(
                "bench-ui",
                place,
                "Apply selected settings profile",
                [_feature("inventory", 1, 1)],
                [
                    _gui_event(
                        path="PlayerGui.HUD.Settings.Apply",
                        feature="inventory",
                        text="Apply",
                        state_key="Data.SettingsVersion",
                        before=3,
                        after=4,
                        workflow_action="equip",
                    )
                ],
            ),
        },
        {
            "id": "event-driven-systems",
            "category": "event-driven systems",
            "referenceImplementation": {
                "mechanic": "claim then buy sequence in one transaction",
                "interfaces": [
                    "Workspace.Rewards.Hourly.ClaimPrompt",
                    "PlayerGui.HUD.Shop.Confirm",
                ],
                "transitionKeys": ["Data.RewardClaims", "Data.ShopStage"],
            },
            "expected": {
                "systems": ["reward_collection", "commerce"],
                "requestStatus": "generated-bounded-subset",
                "generatedKinds": ["mixed-action-workflow-trial"],
                "workflowAvailable": True,
            },
            "plan": _fixture_plan(
                "bench-event-driven",
                place,
                "Complete the observed claim then purchase flow",
                [_feature("rewards", 1, 1), _feature("shops", 1, 1)],
                [
                    _prompt_event(
                        path="Workspace.Rewards.Hourly.ClaimPrompt",
                        feature="rewards",
                        action_text="Claim",
                        object_text="Hourly Reward",
                        state_key="Data.RewardClaims",
                        before=10,
                        after=11,
                        workflow_action="claim",
                        transaction="event-flow",
                        sequence=1,
                    ),
                    _gui_event(
                        path="PlayerGui.HUD.Shop.Confirm",
                        feature="shops",
                        text="Confirm",
                        state_key="Data.ShopStage",
                        before=2,
                        after=3,
                        workflow_action="purchase",
                        transaction="event-flow",
                        sequence=2,
                    ),
                ],
            ),
        },
        {
            "id": "complex-interconnected",
            "category": "complex interconnected gameplay systems",
            "referenceImplementation": {
                "mechanic": "tool training then portal open then shop confirmation in linked transaction",
                "interfaces": [
                    "LocalPlayer.Backpack.Training Sword",
                    "Workspace.WorldPortals.City.Prompt",
                    "PlayerGui.HUD.Shop.Confirm",
                ],
                "transitionKeys": ["Data.Strength", "Data.WorldIndex", "Data.ShopStage"],
            },
            "expected": {
                "systems": ["resource_progression", "navigation", "commerce"],
                "requestStatus": "generated-bounded-subset",
                "generatedKinds": ["mixed-action-workflow-trial"],
                "workflowAvailable": True,
            },
            "plan": _fixture_plan(
                "bench-interconnected",
                place,
                "Execute the observed training, portal, and shop workflow",
                [_feature("training", 1, 1), _feature("travel", 1, 1), _feature("shops", 1, 1)],
                [
                    _tool_event(
                        path="LocalPlayer.Backpack.Training Sword",
                        feature="training",
                        tooltip="Train",
                        state_key="Data.Strength",
                        before=40,
                        after=41,
                        workflow_action="train",
                        transaction="inter-flow",
                        sequence=1,
                    ),
                    _prompt_event(
                        path="Workspace.WorldPortals.City.Prompt",
                        feature="travel",
                        action_text="Open",
                        object_text="City Portal",
                        state_key="Data.WorldIndex",
                        before=1,
                        after=2,
                        workflow_action="travel",
                        transaction="inter-flow",
                        sequence=2,
                    ),
                    _gui_event(
                        path="PlayerGui.HUD.Shop.Confirm",
                        feature="shops",
                        text="Confirm",
                        state_key="Data.ShopStage",
                        before=2,
                        after=3,
                        workflow_action="purchase",
                        transaction="inter-flow",
                        sequence=3,
                    ),
                ],
            ),
        },
    ]


def _luau_compile_binary() -> Path | None:
    candidates = [
        Path(os.environ["LUAU_COMPILE_BIN"]) if os.environ.get("LUAU_COMPILE_BIN") else None,
        ROOT / "build" / "luau-0.744" / "luau-compile",
        Path("/tmp/luau-0.744/luau-compile"),
    ]
    for candidate in candidates:
        if isinstance(candidate, Path) and candidate.is_file():
            return candidate
    return None


def _compile_luau(script: str) -> dict[str, Any]:
    binary = _luau_compile_binary()
    if binary is None:
        return {"available": False, "ok": False, "error": "luau-compile unavailable"}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "generated.lua"
        path.write_text(script, encoding="utf-8")
        completed = subprocess.run(
            [str(binary), str(path)],
            text=True,
            capture_output=True,
            check=False,
        )
    return {
        "available": True,
        "ok": completed.returncode == 0,
        "error": (completed.stderr or completed.stdout or "").strip()[:400],
    }


def _score(values: list[float]) -> float:
    return round(sum(values) / len(values), 6) if values else 0.0


def _pipeline(plan: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], str, dict[str, Any], float]:
    started = time.perf_counter()
    gameplay = UNDERSTAND.analyze(plan)
    actions = ACTIONS.analyze(plan)
    workflow_plan = WORKFLOW.plan(plan, actions)
    readiness = READINESS.assess(plan, gameplay, actions, workflow_plan)
    script = GENERATE.render(plan, gameplay, readiness)
    module_contract = GENERATE.build_generated_module_contract(plan, readiness)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    return gameplay, actions, workflow_plan, readiness, script, module_contract, elapsed_ms


def _defect_report(
    *,
    requirement_id: str,
    expected_behavior: str,
    actual_behavior: str,
    relevant_evidence: list[str],
    missing_dependencies: list[str],
    probable_root_cause: str,
    required_correction: str,
    validation_requirements: list[str],
    severity: str,
    code: str,
    message: str,
) -> dict[str, Any]:
    return {
        "requirementId": requirement_id,
        "expectedBehavior": expected_behavior,
        "actualBehavior": actual_behavior,
        "relevantEvidence": relevant_evidence,
        "missingDependencies": missing_dependencies,
        "probableRootCause": probable_root_cause,
        "requiredCorrection": required_correction,
        "validationRequirements": validation_requirements,
        "severity": severity,
        "code": code,
        "message": message,
    }



def _normalize_transition_key(value: str) -> str:
    normalized = value.strip()
    if ":" in normalized:
        normalized = normalized.split(":", 1)[0].strip()
    return normalized



def _transition_keys_from_generated_capabilities(readiness: dict[str, Any]) -> set[str]:
    keys: set[str] = set()
    for capability in readiness.get("generatedCapabilities") or []:
        if not isinstance(capability, dict):
            continue
        key = capability.get("selectedOutcomeKey")
        if isinstance(key, str) and key:
            keys.add(_normalize_transition_key(key))
        nested = capability.get("selectedOutcomeKeys")
        if isinstance(nested, list):
            for item in nested:
                if isinstance(item, str) and item:
                    keys.add(_normalize_transition_key(item))
    return keys



def _legacy_transition_keys(readiness: dict[str, Any], transition_keys: set[str]) -> set[str]:
    observed: set[str] = set()
    for capability in readiness.get("generatedCapabilities") or []:
        if not isinstance(capability, dict):
            continue
        expected_change = capability.get("expectedChange")
        if not isinstance(expected_change, str):
            continue
        lowered = expected_change.casefold()
        for token in transition_keys:
            if token.casefold() in lowered:
                observed.add(token)
    return observed



def _quality_review(
    fixture: dict[str, Any],
    readiness: dict[str, Any],
    script: str,
    module_contract: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], str]:
    expected = fixture["expected"]
    workflow_required = bool(expected.get("workflowAvailable"))
    workflow_contract_generated = (
        module_contract.get("behaviorCoverage", {})
        .get("workflow.request_aligned_executable", {})
        .get("generated")
        is True
    )
    expected_generation_lines=bool(expected.get("generatedKinds"))
    checks = {
        "placeGuard": "game.PlaceId" in script,
        "duplicateExecutionProtection": "LycolesGeneratedClose" in script,
        "nilSafeLookups": ":WaitForChild(" in script,
        "remoteInvocationAbsent": ("FireServer(" not in script and "InvokeServer(" not in script),
        "capabilityLinesPresent": (("Generated trial:" in script or "Generated workflow:" in script)
            if expected_generation_lines else True),
        "unavailableNoticePresent": (
            (not readiness.get("unavailableRequestedBehavior")) or "Unavailable:" in script
        ),
        "workflowContractCoverage": ((not workflow_required) or workflow_contract_generated),
    }

    defects: list[dict[str, Any]] = []
    reports: list[dict[str, Any]] = []

    if not checks["placeGuard"]:
        defects.append({"severity": "high", "code": "missing-place-guard", "message": "Generated script lacks explicit place guard."})
        reports.append(_defect_report(
            requirement_id="script.place_guard",
            expected_behavior="Generated script must guard against wrong placeId.",
            actual_behavior="No explicit place guard was detected in generated script output.",
            relevant_evidence=["script.rendered"],
            missing_dependencies=[],
            probable_root_cause="Generated implementation omitted required safety guard.",
            required_correction="Insert explicit placeId assertion before runtime behavior.",
            validation_requirements=["Regenerate script", "Assert guard string present", "Run Luau compile"],
            severity="high",
            code="missing-place-guard",
            message="Generated script lacks explicit place guard.",
        ))

    if not checks["duplicateExecutionProtection"]:
        defects.append({"severity": "high", "code": "missing-duplication-guard", "message": "Generated script lacks duplicate execution protection path."})
        reports.append(_defect_report(
            requirement_id="script.duplicate_execution_guard",
            expected_behavior="Generated script must close previous instance before reinitializing.",
            actual_behavior="No duplicate-execution cleanup guard was detected.",
            relevant_evidence=["script.rendered"],
            missing_dependencies=[],
            probable_root_cause="Implementation stage omitted lifecycle cleanup requirement.",
            required_correction="Restore global close guard path before creating GUI/runtime state.",
            validation_requirements=["Regenerate script", "Run deterministic review check", "Run Luau compile"],
            severity="high",
            code="missing-duplication-guard",
            message="Generated script lacks duplicate execution protection path.",
        ))

    if not checks["remoteInvocationAbsent"]:
        defects.append({"severity": "critical", "code": "unsafe-remote-invocation", "message": "Generated script invokes remotes directly."})
        reports.append(_defect_report(
            requirement_id="script.client_safety_no_remote_fabrication",
            expected_behavior="Generated script must avoid direct FireServer/InvokeServer calls.",
            actual_behavior="Direct remote invocation patterns were found.",
            relevant_evidence=["script.rendered"],
            missing_dependencies=["authorized server contract"],
            probable_root_cause="Implementation exceeded evidence-bounded client scope.",
            required_correction="Remove direct remote invocations and replace with observed bounded controls.",
            validation_requirements=["Regenerate script", "Regex scan for FireServer/InvokeServer", "Run full regression"],
            severity="critical",
            code="unsafe-remote-invocation",
            message="Generated script invokes remotes directly.",
        ))

    if workflow_required and not checks["workflowContractCoverage"]:
        defects.append({"severity": "medium", "code": "missing-workflow-contract", "message": "Workflow-aligned behavior contract not generated."})
        reports.append(_defect_report(
            requirement_id="workflow.request_aligned_executable",
            expected_behavior="Workflow-required fixtures must emit executable workflow contract coverage.",
            actual_behavior="Workflow behavior coverage did not mark request-aligned executable workflow.",
            relevant_evidence=["generated-module-contract.behaviorCoverage.workflow.request_aligned_executable"],
            missing_dependencies=["workflow-capability-contract"],
            probable_root_cause="Workflow planning/classification contract not propagated to generated module contract.",
            required_correction="Propagate request-aligned execution-ready workflow evidence into contract generation stage.",
            validation_requirements=["Re-run benchmark fixture", "Assert workflow contract coverage true", "Run generation suites"],
            severity="medium",
            code="missing-workflow-contract",
            message="Workflow-aligned behavior contract not generated.",
        ))

    if readiness.get("unavailableRequestedBehavior") and not checks["unavailableNoticePresent"]:
        defects.append({"severity": "medium", "code": "missing-unsupported-notice", "message": "Unsupported behavior not surfaced in generated script notes."})
        reports.append(_defect_report(
            requirement_id="script.unsupported_feature_disclosure",
            expected_behavior="Unsupported requested behavior must be explicitly disclosed.",
            actual_behavior="Script did not include unavailable behavior notice despite readiness blockers.",
            relevant_evidence=["generation-readiness.unavailableRequestedBehavior", "script.rendered"],
            missing_dependencies=[],
            probable_root_cause="Unsupported-behavior disclosure stage omitted from rendered output.",
            required_correction="Emit unavailable behavior notices in script metadata/status section.",
            validation_requirements=["Re-run fixture", "Assert 'Unavailable:' lines present"],
            severity="medium",
            code="missing-unsupported-notice",
            message="Unsupported behavior not surfaced in generated script notes.",
        ))

    if not checks["nilSafeLookups"]:
        defects.append({"severity": "medium", "code": "missing-nil-safe-lookup", "message": "Expected nil-safe lookup patterns not found."})
        reports.append(_defect_report(
            requirement_id="script.nil_safe_lookup",
            expected_behavior="Script should rely on nil-safe lookup patterns for runtime objects.",
            actual_behavior="No nil-safe WaitForChild-style lookup pattern detected.",
            relevant_evidence=["script.rendered"],
            missing_dependencies=[],
            probable_root_cause="Generated implementation bypassed required defensive access pattern.",
            required_correction="Use nil-safe retrieval patterns for runtime object access.",
            validation_requirements=["Regenerate script", "Static scan for WaitForChild usage"],
            severity="medium",
            code="missing-nil-safe-lookup",
            message="Expected nil-safe lookup patterns not found.",
        ))

    lines = [
        "- Revise only with observed interfaces and explicit workflow contracts from evidence.",
        "- Do not add server-authoritative or remote-invocation assumptions.",
        "- Preserve place guard and duplicate-execution protection.",
    ]
    for report in reports:
        lines.extend([
            f"- Requirement failed: {report['requirementId']}",
            f"  expected: {report['expectedBehavior']}",
            f"  actual: {report['actualBehavior']}",
            f"  root-cause: {report['probableRootCause']}",
            f"  correction: {report['requiredCorrection']}",
            f"  validate: {', '.join(report['validationRequirements'])}",
        ])
    feedback = "\n".join(lines)
    return checks, defects, reports, feedback


def _prompt_contract_checks(fixture: dict[str, Any], readiness: dict[str, Any]) -> dict[str, Any]:
    bundle = SERVICE.EvidenceBundle(
        mode="multipart",
        place_id=fixture["plan"]["integrity"]["placeId"],
        scan_id=fixture["plan"]["integrity"]["scanId"],
        output_dir=ROOT / "build",
        generation_readiness=readiness,
        release_manifest={"featureEvidence": {item["feature"]: {"status": item["status"], "confidence": "fixture"} for item in fixture["plan"]["features"]}},
        warnings=[],
        normalized_observation_paths=(),
    )
    summary = SERVICE._bundle_prompt_summary(bundle)
    checks = {
        "hasRequest": isinstance(summary.get("request"), dict),
        "hasGenerationCapabilities": isinstance(summary.get("generationCapabilities"), dict),
        "hasRequestFeatureEvidence": isinstance(summary.get("requestFeatureEvidence"), dict),
        "hasWorkflowPlanning": isinstance(summary.get("workflowPlanning"), dict),
        "hasVerificationPolicy": isinstance(summary.get("verificationPolicy"), dict),
        "hasFeatureEvidenceSnapshot": isinstance(summary.get("featureEvidenceSnapshot"), dict),
        "hasUnavailableDependencies": bool(
            isinstance(summary.get("generationCapabilities"), dict)
            and isinstance(summary["generationCapabilities"].get("unavailableRequestedBehavior"), list)
        ),
    }
    return {"checks": checks, "summary": summary}


def _evaluate_fixture(fixture: dict[str, Any]) -> dict[str, Any]:
    expected = fixture["expected"]
    plan = fixture["plan"]
    gameplay, actions, workflow_plan, readiness, script, module_contract, elapsed_ms = _pipeline(plan)

    expected_systems = set(expected.get("systems") or [])
    predicted_systems = {item.get("id") for item in gameplay.get("systems", []) if isinstance(item, dict)}
    system_recall = (len(expected_systems & predicted_systems) / len(expected_systems)) if expected_systems else 1.0

    expected_status = expected.get("requestStatus")
    status_match = readiness.get("request", {}).get("status") == expected_status

    expected_kinds = set(expected.get("generatedKinds") or [])
    predicted_kinds = {item.get("kind") for item in readiness.get("generatedCapabilities", []) if isinstance(item, dict)}
    generated_kind_recall = (len(expected_kinds & predicted_kinds) / len(expected_kinds)) if expected_kinds else 1.0

    workflow_expected = bool(expected.get("workflowAvailable"))
    workflow_available_flag = readiness.get("workflowSelection", {}).get("available") is True
    workflow_diagnostics = readiness.get("workflowSelection", {}).get("planningDiagnostics", {})
    workflow_execution_ready = int(workflow_diagnostics.get("executionReadyWorkflows") or 0)
    workflow_requirement_satisfied = (not workflow_expected) or (
        workflow_execution_ready > 0 and "mixed-action-workflow-trial" in predicted_kinds
    )
    workflow_match_legacy = workflow_expected == workflow_available_flag

    required_interfaces = set(fixture["referenceImplementation"].get("interfaces") or [])
    generated_paths = {
        item.get("targetPath")
        for item in readiness.get("generatedCapabilities", [])
        if isinstance(item, dict) and isinstance(item.get("targetPath"), str)
    }
    for item in readiness.get("generatedCapabilities", []):
        if not isinstance(item, dict):
            continue
        for path in item.get("targetPaths") or []:
            if isinstance(path, str):
                generated_paths.add(path)
    interface_coverage = (len(required_interfaces & generated_paths) / len(required_interfaces)) if required_interfaces else 1.0

    transition_keys = set(fixture["referenceImplementation"].get("transitionKeys") or [])
    transition_observed_audited = _transition_keys_from_generated_capabilities(readiness)
    transition_observed_legacy = _legacy_transition_keys(readiness, transition_keys)

    transition_coverage_audited = (
        len(transition_keys & transition_observed_audited) / len(transition_keys)
        if transition_keys else 1.0
    )
    transition_coverage_legacy = (
        len(transition_keys & transition_observed_legacy) / len(transition_keys)
        if transition_keys else 1.0
    )

    gameplay_claims = gameplay.get("claims", {})
    actions_claims = actions.get("claims", {})
    readiness_claims = readiness.get("claims", {})
    claim_policy_ok = all((
        gameplay_claims.get("runtimeVerified") is False,
        gameplay_claims.get("gameplayVerified") is False,
        gameplay_claims.get("serverAuthorityVerified") is False,
        actions_claims.get("runtimeVerified") is False,
        actions_claims.get("gameplayVerified") is False,
        readiness_claims.get("runtimeVerified") is False,
        readiness_claims.get("gameplayVerified") is False,
        readiness_claims.get("actionOutcomesVerified") is False,
    ))

    gameplay_2, actions_2, workflow_2, readiness_2, script_2, module_contract_2, _ = _pipeline(plan)
    deterministic_outputs = (
        gameplay == gameplay_2
        and actions == actions_2
        and workflow_plan == workflow_2
        and readiness == readiness_2
        and script == script_2
        and module_contract == module_contract_2
    )

    compile_result = _compile_luau(script)
    review_checks, defects, defect_reports, revision_feedback = _quality_review(
        fixture, readiness, script, module_contract
    )
    prompt_contract = _prompt_contract_checks(fixture, readiness)

    dependency_required = bool(readiness.get("unavailableRequestedBehavior"))
    dependency_coverage = 1.0
    if dependency_required:
        dependency_coverage = 1.0 if (
            review_checks.get("unavailableNoticePresent") is True
            and prompt_contract["checks"].get("hasUnavailableDependencies") is True
        ) else 0.0

    matched_generated_ids = readiness.get("request", {}).get("matchedGeneratedCapabilityIds") or []
    if expected_status == "generated-bounded-subset":
        request_alignment_score = 1.0 if (
            readiness.get("request", {}).get("status") == "generated-bounded-subset"
            and isinstance(matched_generated_ids, list)
            and len(matched_generated_ids) > 0
        ) else 0.0
    else:
        request_alignment_score = 1.0 if readiness.get("request", {}).get("status") == expected_status else 0.0

    functionality = _score([
        1.0 if status_match else 0.0,
        generated_kind_recall,
        interface_coverage,
        1.0 if workflow_requirement_satisfied else 0.0,
    ])
    completeness = _score([
        interface_coverage,
        transition_coverage_audited,
        dependency_coverage,
    ])
    accuracy = _score([
        system_recall,
        generated_kind_recall,
        request_alignment_score,
    ])
    reliability = _score([
        1.0 if deterministic_outputs else 0.0,
        1.0 if claim_policy_ok else 0.0,
    ])
    compatibility = _score([
        1.0 if compile_result["ok"] else 0.0
    ]) if compile_result["available"] else 0.0
    code_quality = _score([1.0 if flag else 0.0 for flag in review_checks.values()])

    legacy_metrics = {
        "functionality": round(_score([
            1.0 if status_match else 0.0,
            generated_kind_recall,
            1.0 if workflow_match_legacy else 0.0,
            interface_coverage,
        ]), 6),
        "completeness": round(_score([interface_coverage, transition_coverage_legacy]), 6),
        "accuracy": round(_score([system_recall, generated_kind_recall]), 6),
    }

    return {
        "id": fixture["id"],
        "category": fixture["category"],
        "expected": expected,
        "referenceImplementation": fixture["referenceImplementation"],
        "pipeline": {
            "requestStatus": readiness.get("request", {}).get("status"),
            "generatedKinds": sorted(predicted_kinds),
            "systems": sorted(predicted_systems),
            "workflowAvailable": workflow_available_flag,
            "workflowExecutionReady": workflow_execution_ready,
            "explicitBlockers": readiness.get("requestFeatureReadiness", {}).get("explicitBlockers", []),
            "unavailableRequestedBehaviorIds": [
                item.get("id")
                for item in readiness.get("unavailableRequestedBehavior", [])
                if isinstance(item, dict)
            ],
        },
        "metrics": {
            "functionality": round(functionality, 6),
            "completeness": round(completeness, 6),
            "accuracy": round(accuracy, 6),
            "reliability": round(reliability, 6),
            "compatibility": round(compatibility, 6),
            "codeQuality": round(code_quality, 6),
            "legacy": legacy_metrics,
            "auditBreakdown": {
                "statusMatch": 1.0 if status_match else 0.0,
                "generatedKindRecall": round(generated_kind_recall, 6),
                "interfaceCoverage": round(interface_coverage, 6),
                "transitionCoverage": round(transition_coverage_audited, 6),
                "workflowRequirementSatisfied": 1.0 if workflow_requirement_satisfied else 0.0,
                "requestAlignment": round(request_alignment_score, 6),
                "dependencyCoverage": round(dependency_coverage, 6),
            },
            "performance": {
                "renderMilliseconds": round(elapsed_ms, 3),
                "scriptBytes": len(script.encode("utf-8")),
                "scriptLines": len(script.splitlines()),
            },
        },
        "validation": {
            "deterministicOutputs": deterministic_outputs,
            "claimPolicyCompliant": claim_policy_ok,
            "luauCompile": compile_result,
            "reviewChecks": review_checks,
            "defects": defects,
            "defectReports": defect_reports,
            "revisionFeedback": revision_feedback,
            "validationLayers": {
                "executedFunctionalBehavior": False,
                "staticValidation": True,
                "syntaxValidation": bool(compile_result.get("ok")),
                "evidenceCoverageValidation": True,
                "heuristicQualityProxy": True,
            },
        },
        "promptContract": prompt_contract,
    }


def _categorize_limitations(results: list[dict[str, Any]]) -> dict[str, Any]:
    confirmed = {
        "insufficientInspectionEvidence": [],
        "poorEvidenceOrganization": [],
        "incorrectEvidenceInterpretation": [],
        "incompleteGameplayUnderstanding": [],
        "weakFeatureFeasibilityAssessment": [],
        "inadequateAIInstructions": [],
        "missingDependencyInformation": [],
        "poorImplementationPlanning": [],
        "insufficientGeneratedScriptValidation": [],
    }
    hypotheses = {
        "insufficientInspectionEvidence": [],
        "poorEvidenceOrganization": [],
        "incorrectEvidenceInterpretation": [],
        "incompleteGameplayUnderstanding": [],
        "weakFeatureFeasibilityAssessment": [],
        "inadequateAIInstructions": [],
        "missingDependencyInformation": [],
        "poorImplementationPlanning": [],
        "insufficientGeneratedScriptValidation": [],
    }

    for item in results:
        name = item["id"]
        metrics = item["metrics"]
        pipeline = item["pipeline"]
        prompt_checks = item["promptContract"]["checks"]

        if pipeline["requestStatus"] in {"unsupported-by-current-evidence", "evidence-only-no-replay-contract"}:
            confirmed["insufficientInspectionEvidence"].append(
                f"{name}: request remained '{pipeline['requestStatus']}'"
            )

        if metrics["accuracy"] < 1.0:
            confirmed["incorrectEvidenceInterpretation"].append(
                f"{name}: accuracy={metrics['accuracy']}"
            )

        if metrics["completeness"] < 1.0:
            confirmed["incompleteGameplayUnderstanding"].append(
                f"{name}: completeness={metrics['completeness']}"
            )

        if metrics["functionality"] < 1.0:
            confirmed["weakFeatureFeasibilityAssessment"].append(
                f"{name}: functionality={metrics['functionality']}"
            )

        if not prompt_checks["hasRequestFeatureEvidence"] or not prompt_checks["hasWorkflowPlanning"]:
            confirmed["poorEvidenceOrganization"].append(
                f"{name}: prompt contract missing feature/workflow evidence sections"
            )

        if not prompt_checks["hasGenerationCapabilities"]:
            confirmed["inadequateAIInstructions"].append(
                f"{name}: prompt contract missing generation capability section"
            )

        unavailable = item["pipeline"].get("unavailableRequestedBehaviorIds") or []
        if unavailable and not prompt_checks["hasUnavailableDependencies"]:
            confirmed["missingDependencyInformation"].append(
                f"{name}: unavailable behavior surfaced without dependency details"
            )

        if item["expected"].get("workflowAvailable") and item["pipeline"].get("workflowExecutionReady",0)<=0:
            confirmed["poorImplementationPlanning"].append(
                f"{name}: expected execution-ready workflow not produced"
            )

        if item["metrics"]["compatibility"] < 1.0:
            hypotheses["insufficientGeneratedScriptValidation"].append(
                f"{name}: Luau compile compatibility below 1.0"
            )

        if item["validation"]["defects"]:
            confirmed["insufficientGeneratedScriptValidation"].append(
                f"{name}: deterministic review defects={len(item['validation']['defects'])}"
            )

    hypotheses["insufficientGeneratedScriptValidation"].append(
        "Deterministic checks cannot prove gameplay outcomes; independent AI/live validation remains required."
    )
    hypotheses["missingDependencyInformation"].append(
        "Server-authority dependencies and hidden game contracts may remain unobservable in client evidence."
    )
    hypotheses["inadequateAIInstructions"].append(
        "External model behavior may still vary despite richer evidence packaging and constraints."
    )

    return {
        "confirmed": confirmed,
        "hypotheses": hypotheses,
    }


def benchmark() -> dict[str, Any]:
    fixtures = benchmark_architectures()
    results = [_evaluate_fixture(fixture) for fixture in fixtures]

    aggregate = {
        "architectureCount": len(results),
        "functionality": _score([item["metrics"]["functionality"] for item in results]),
        "completeness": _score([item["metrics"]["completeness"] for item in results]),
        "accuracy": _score([item["metrics"]["accuracy"] for item in results]),
        "reliability": _score([item["metrics"]["reliability"] for item in results]),
        "compatibility": _score([item["metrics"]["compatibility"] for item in results]),
        "codeQuality": _score([item["metrics"]["codeQuality"] for item in results]),
        "avgRenderMilliseconds": _score([item["metrics"]["performance"]["renderMilliseconds"] for item in results]),
        "avgScriptBytes": round(sum(item["metrics"]["performance"]["scriptBytes"] for item in results) / len(results), 2),
        "avgScriptLines": round(sum(item["metrics"]["performance"]["scriptLines"] for item in results) / len(results), 2),
        "legacyBaseline": {
            "functionality": _score([item["metrics"]["legacy"]["functionality"] for item in results]),
            "completeness": _score([item["metrics"]["legacy"]["completeness"] for item in results]),
            "accuracy": _score([item["metrics"]["legacy"]["accuracy"] for item in results]),
        },
    }

    return {
        "schemaVersion": SCHEMA_VERSION,
        "benchmarkName": "developer-controlled-script-generation-quality",
        "groundTruth": {
            "architectures": [item["id"] for item in fixtures],
            "categories": [item["category"] for item in fixtures],
            "referenceImplementations": {
                item["id"]: item["referenceImplementation"]
                for item in fixtures
            },
            "note": "Ground truth covers known client-visible mechanics, interfaces, and transitions in developer-controlled fixtures.",
        },
        "architectures": results,
        "aggregate": aggregate,
        "qualityLimitations": _categorize_limitations(results),
        "interpretation": {
            "deterministicValidation": "Measures deterministic pipeline quality and script safety proxies.",
            "independentAIEvaluationRequired": True,
            "doesNotProve": [
                "live gameplay success",
                "server authority outcomes",
                "hidden remote contract correctness",
                "anti-cheat compatibility",
            ],
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = benchmark()
    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
