#!/usr/bin/env python3
"""Holdout benchmark for script-generation quality generalization checks."""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent
_SPEC = importlib.util.spec_from_file_location(
    "generation_quality_benchmark",
    _ROOT / "generation_quality_benchmark.py",
)
core = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(core)


SCHEMA_VERSION = "30.6.42-holdout.1"


def _gui_review_transition_event(path: str, text: str, transaction: str, sequence: int, feature: str, action: str) -> dict[str, Any]:
    return {
        "path": path,
        "controlType": "GuiButton.Activated",
        "featureCandidate": feature,
        "actionCandidate": action,
        "label": text,
        "transactionId": transaction,
        "sequence": sequence,
        "pathIdentity": [
            {"name": "PlayerGui", "className": "PlayerGui", "ordinal": 1},
            {"name": "HUD", "className": "ScreenGui", "ordinal": 1},
            {"name": "Panels", "className": "Frame", "ordinal": 1},
            {"name": text, "className": "TextButton", "ordinal": 1},
        ],
        "controlMetadata": {
            "controlClass": "TextButton",
            "text": text,
            "visible": True,
            "active": True,
            "selectable": True,
            "autoButtonColor": True,
            "ancestorVisible": True,
            "screenEnabled": True,
            "withinScrollingBounds": True,
            "effectiveVisible": True,
            "interactable": True,
        },
        "stateChanges": [],
        "guiStateChanges": [
            {"path": "PlayerGui.HUD.Panels.Status.Visible", "before": False, "after": True}
        ],
        "workflow": {
            "phase": "initiated",
            "action": action,
            "confidence": "bounded-name-context-heuristic",
            "verified": False,
        },
    }


def holdout_architectures() -> list[dict[str, Any]]:
    place = 85896571713843
    return [
        {
            "id": "holdout-async-event-chain",
            "category": "event-driven-systems",
            "referenceImplementation": {
                "interfaces": [
                    "Workspace.RewardPads.Daily.Prompt",
                    "PlayerGui.HUD.Shop.Confirm",
                ],
                "transitionKeys": ["Data.DailyClaims", "Data.ShopStage"],
            },
            "expected": {
                "systems": ["reward_collection", "commerce"],
                "requestStatus": "generated-bounded-subset",
                "generatedKinds": ["mixed-action-workflow-trial"],
                "workflowAvailable": True,
            },
            "plan": core._fixture_plan(
                "holdout-async-event-chain",
                place,
                "Claim the observed reward and complete the observed purchase flow",
                [core._feature("rewards", 1, 1), core._feature("shops", 1, 1)],
                [
                    {
                        **core._prompt_event(
                            path="Workspace.RewardPads.Daily.Prompt",
                            feature="rewards",
                            action_text="Claim",
                            object_text="Daily Reward",
                            state_key="Data.DailyClaims",
                            before=10,
                            after=11,
                            workflow_action="claim",
                            transaction="holdout-async-flow",
                            sequence=1,
                        ),
                        "baselineSource": "activation-callback-fallback",
                        "baselineTiming": "activation-callback",
                        "preActivationBaselineAvailable": False,
                        "baselineAgeSeconds": 0.05,
                    },
                    core._gui_event(
                        path="PlayerGui.HUD.Shop.Confirm",
                        feature="shops",
                        text="Confirm",
                        state_key="Data.ShopStage",
                        before=4,
                        after=5,
                        workflow_action="purchase",
                        transaction="holdout-async-flow",
                        sequence=2,
                    ),
                ],
            ),
        },
        {
            "id": "holdout-conditional-prereq-chain",
            "category": "complex-interconnected-systems",
            "referenceImplementation": {
                "interfaces": [
                    "LocalPlayer.Backpack.Training Blade",
                    "Workspace.Portals.Central.Prompt",
                    "PlayerGui.HUD.Upgrades.Confirm",
                ],
                "transitionKeys": ["Data.Power", "Data.Zone", "Data.UpgradeTier"],
            },
            "expected": {
                "systems": ["resource_progression", "navigation", "commerce"],
                "requestStatus": "generated-bounded-subset",
                "generatedKinds": ["mixed-action-workflow-trial"],
                "workflowAvailable": True,
            },
            "plan": core._fixture_plan(
                "holdout-conditional-prereq-chain",
                place,
                "Run the observed training, portal, then upgrade workflow",
                [core._feature("training", 1, 1), core._feature("travel", 1, 1), core._feature("upgrades", 1, 1)],
                [
                    core._tool_event(
                        path="LocalPlayer.Backpack.Training Blade",
                        feature="training",
                        tooltip="Train",
                        state_key="Data.Power",
                        before=120,
                        after=121,
                        workflow_action="train",
                        transaction="holdout-conditional-flow",
                        sequence=1,
                    ),
                    core._prompt_event(
                        path="Workspace.Portals.Central.Prompt",
                        feature="travel",
                        action_text="Open",
                        object_text="Central Portal",
                        state_key="Data.Zone",
                        before=2,
                        after=3,
                        workflow_action="travel",
                        transaction="holdout-conditional-flow",
                        sequence=2,
                    ),
                    core._gui_event(
                        path="PlayerGui.HUD.Upgrades.Confirm",
                        feature="upgrades",
                        text="Confirm",
                        state_key="Data.UpgradeTier",
                        before=7,
                        after=8,
                        workflow_action="upgrade",
                        transaction="holdout-conditional-flow",
                        sequence=3,
                    ),
                ],
            ),
        },
        {
            "id": "holdout-negative-unlinked-events",
            "category": "asynchronous-events",
            "referenceImplementation": {
                "interfaces": [
                    "LocalPlayer.Backpack.Sword",
                    "PlayerGui.HUD.Shop.Confirm",
                ],
                "transitionKeys": ["Data.Hits", "Data.ShopStage"],
            },
            "expected": {
                "systems": ["combat", "commerce"],
                "requestStatus": "generated-bounded-subset",
                "generatedKinds": ["official-tool-activation-trial", "guided-gui-activation-trial"],
                "workflowAvailable": False,
            },
            "plan": core._fixture_plan(
                "holdout-negative-unlinked-events",
                place,
                "Use the observed sword and then confirm the observed shop interaction",
                [core._feature("combat", 1, 1), core._feature("shops", 1, 1)],
                [
                    core._tool_event(
                        path="LocalPlayer.Backpack.Sword",
                        feature="combat",
                        tooltip="Slash",
                        state_key="Data.Hits",
                        before=30,
                        after=31,
                        workflow_action="attack",
                        transaction="holdout-unlinked-tool",
                        sequence=1,
                    ),
                    core._gui_event(
                        path="PlayerGui.HUD.Shop.Confirm",
                        feature="shops",
                        text="Confirm",
                        state_key="Data.ShopStage",
                        before=1,
                        after=2,
                        workflow_action="purchase",
                        transaction="holdout-unlinked-gui",
                        sequence=2,
                    ),
                ],
            ),
        },
        {
            "id": "holdout-missing-dependency-auto-multi",
            "category": "dependencies-and-prerequisites",
            "referenceImplementation": {
                "interfaces": ["Workspace.Eggs.Golden.Prompt"],
                "transitionKeys": ["leaderstats.Hatches"],
            },
            "expected": {
                "systems": ["companion_collection"],
                "requestStatus": "generated-bounded-subset",
                "generatedKinds": ["proximity-prompt-trial"],
                "workflowAvailable": False,
            },
            "plan": core._fixture_plan(
                "holdout-missing-dependency-auto-multi",
                place,
                "Automatically hatch the selected egg in triple mode",
                [core._feature("pets", 1, 1)],
                [
                    core._prompt_event(
                        path="Workspace.Eggs.Golden.Prompt",
                        feature="pets",
                        action_text="Hatch",
                        object_text="Golden Egg",
                        state_key="leaderstats.Hatches",
                        before=55,
                        after=56,
                        workflow_action="hatch",
                        transaction="holdout-egg-dependency",
                        sequence=1,
                    )
                ],
            ),
        },
        {
            "id": "holdout-review-only-gui-transitions",
            "category": "failure-and-recovery",
            "referenceImplementation": {
                "interfaces": [],
                "transitionKeys": [],
            },
            "expected": {
                "systems": ["navigation"],
                "requestStatus": "evidence-only-no-replay-contract",
                "generatedKinds": [],
                "workflowAvailable": False,
            },
            "plan": core._fixture_plan(
                "holdout-review-only-gui-transitions",
                place,
                "Open and confirm the observed panel transition",
                [core._feature("ui_navigation", 2, 0)],
                [
                    _gui_review_transition_event(
                        path="PlayerGui.HUD.Panels.Open",
                        text="Open",
                        transaction="holdout-review-only",
                        sequence=1,
                        feature="ui_navigation",
                        action="open",
                    ),
                    _gui_review_transition_event(
                        path="PlayerGui.HUD.Panels.Confirm",
                        text="Confirm",
                        transaction="holdout-review-only",
                        sequence=2,
                        feature="ui_navigation",
                        action="confirm",
                    ),
                ],
            ),
        },
        {
            "id": "holdout-failure-recovery-retry",
            "category": "state-transitions",
            "referenceImplementation": {
                "interfaces": [
                    "Workspace.Rewards.Daily.Prompt",
                    "PlayerGui.HUD.Rewards.Retry",
                ],
                "transitionKeys": ["Data.DailyClaims", "Data.ClaimRetryCount"],
            },
            "expected": {
                "systems": ["reward_collection"],
                "requestStatus": "generated-bounded-subset",
                "generatedKinds": ["mixed-action-workflow-trial"],
                "workflowAvailable": True,
            },
            "plan": core._fixture_plan(
                "holdout-failure-recovery-retry",
                place,
                "Run the observed reward claim and retry recovery flow",
                [core._feature("rewards", 2, 1)],
                [
                    core._prompt_event(
                        path="Workspace.Rewards.Daily.Prompt",
                        feature="rewards",
                        action_text="Claim",
                        object_text="Daily Reward",
                        state_key="Data.DailyClaims",
                        before=12,
                        after=13,
                        workflow_action="claim",
                        transaction="holdout-retry-flow",
                        sequence=1,
                    ),
                    core._gui_event(
                        path="PlayerGui.HUD.Rewards.Retry",
                        feature="rewards",
                        text="Retry",
                        state_key="Data.ClaimRetryCount",
                        before=0,
                        after=1,
                        workflow_action="retry",
                        transaction="holdout-retry-flow",
                        sequence=2,
                    ),
                ],
            ),
        },
    ]


def holdout_benchmark() -> dict[str, Any]:
    fixtures = holdout_architectures()
    results = [core._evaluate_fixture(fixture) for fixture in fixtures]

    aggregate = {
        "architectureCount": len(results),
        "functionality": core._score([item["metrics"]["functionality"] for item in results]),
        "completeness": core._score([item["metrics"]["completeness"] for item in results]),
        "accuracy": core._score([item["metrics"]["accuracy"] for item in results]),
        "reliability": core._score([item["metrics"]["reliability"] for item in results]),
        "compatibility": core._score([item["metrics"]["compatibility"] for item in results]),
        "codeQuality": core._score([item["metrics"]["codeQuality"] for item in results]),
        "avgRenderMilliseconds": core._score([item["metrics"]["performance"]["renderMilliseconds"] for item in results]),
        "avgScriptBytes": round(sum(item["metrics"]["performance"]["scriptBytes"] for item in results) / len(results), 2),
        "avgScriptLines": round(sum(item["metrics"]["performance"]["scriptLines"] for item in results) / len(results), 2),
    }

    return {
        "schemaVersion": SCHEMA_VERSION,
        "benchmarkName": "developer-controlled-script-generation-quality-holdout",
        "architectures": results,
        "aggregate": aggregate,
        "qualityLimitations": core._categorize_limitations(results),
        "notes": {
            "purpose": "Holdout fixtures are not used by implementation tuning loops.",
            "coverage": [item["id"] for item in fixtures],
            "negativeScenariosIncluded": [
                "missing dependencies",
                "review-only GUI transitions",
                "unlinked asynchronous actions",
                "failure and recovery sequence",
            ],
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = holdout_benchmark()
    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
