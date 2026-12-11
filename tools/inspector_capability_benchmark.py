"""Deterministic multi-architecture capability and evidence-quality benchmark.

The benchmark feeds controlled client-visible evidence through the existing
``understand_gameplay`` analyzer. It measures classification and transition
recovery, while asserting that the analyzer never upgrades evidence into
runtime, gameplay, causality, or server-authority claims.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from understand_gameplay import analyze  # noqa: E402

SCHEMA_VERSION = "30.6.capability-benchmark.1"
PLACE_ID = 987654321


ARCHITECTURES: dict[str, dict[str, Any]] = {
    "combat": {
        "expectedSystems": ["combat"],
        "expectedActionRoles": {"attack": "combat_action"},
        "expectedStateTransition": True,
        "expectedRelationship": True,
        "features": {"combat": 1},
        "events": [
            {
                "featureCandidate": "combat",
                "path": "PlayerGui.Combat.FireButton",
                "controlType": "GuiButton.Activated",
                "actionKind": "attack",
                "workflow": {"action": "attack"},
                "transactionId": "combat-1",
                "sequence": 1,
                "stateChanges": [
                    {"key": "Character.Humanoid.Health", "before": 100, "after": 95}
                ],
            }
        ],
    },
    "progression": {
        "expectedSystems": ["resource_progression"],
        "expectedActionRoles": {"train": "generate_resource"},
        "expectedStateTransition": True,
        "expectedRelationship": True,
        "features": {"training": 1},
        "events": [
            {
                "featureCandidate": "training",
                "path": "PlayerGui.Training.TrainButton",
                "controlType": "GuiButton.Activated",
                "actionKind": "train",
                "workflow": {"action": "train"},
                "transactionId": "progression-1",
                "sequence": 1,
                "stateChanges": [
                    {"key": "LocalPlayer.Data.Strength", "before": 10, "after": 11}
                ],
            }
        ],
    },
    "inventory": {
        "expectedSystems": ["item_management"],
        "expectedActionRoles": {"equip": "manage_loadout"},
        "expectedStateTransition": True,
        "expectedRelationship": True,
        "features": {"inventory": 1},
        "events": [
            {
                "featureCandidate": "inventory",
                "path": "PlayerGui.Inventory.EquipButton",
                "controlType": "GuiButton.Activated",
                "actionKind": "equip",
                "workflow": {"action": "equip"},
                "transactionId": "inventory-1",
                "sequence": 1,
                "stateChanges": [
                    {"key": "LocalPlayer.Inventory.ItemCount", "before": 0, "after": 1}
                ],
            }
        ],
    },
    "shops": {
        "expectedSystems": ["commerce"],
        "expectedActionRoles": {"purchase": "spend_resource"},
        "expectedStateTransition": True,
        "expectedRelationship": True,
        "features": {"shops": 1},
        "events": [
            {
                "featureCandidate": "shops",
                "path": "PlayerGui.Shop.BuyButton",
                "controlType": "GuiButton.Activated",
                "actionKind": "purchase",
                "workflow": {"action": "purchase"},
                "transactionId": "shops-1",
                "sequence": 1,
                "stateChanges": [
                    {"key": "LocalPlayer.Data.Coins", "before": 100, "after": 80}
                ],
            }
        ],
    },
    "movement": {
        "expectedSystems": ["navigation"],
        "expectedActionRoles": {"travel": "navigate"},
        "expectedStateTransition": False,
        "expectedRelationship": False,
        "features": {"travel": 1},
        "events": [
            {
                "featureCandidate": "travel",
                "path": "LocalPlayer.Input.KeyCode.W",
                "controlType": "InputBegan.Keyboard",
                "actionKind": "travel",
                "workflow": {"action": "travel"},
                "transactionId": "movement-1",
                "sequence": 1,
                "stateChanges": [],
            }
        ],
    },
}


def _plan(fixture: dict[str, Any], name: str) -> dict[str, Any]:
    features = [
        {
            "feature": feature,
            "interactionEvents": count,
            "observableOutcomeCandidates": 0,
            "featureStateCorrelations": 0,
            "featureGuiCorrelations": 0,
        }
        for feature, count in sorted(fixture["features"].items())
    ]
    return {
        "integrity": {
            "scanComplete": True,
            "placeId": PLACE_ID,
            "scanId": "benchmark-" + name,
        },
        "features": features,
        "observedInteractionHistory": fixture["events"],
    }


def _metrics(expected: set[str], predicted: set[str]) -> dict[str, Any]:
    true_positive = sorted(expected & predicted)
    false_positive = sorted(predicted - expected)
    false_negative = sorted(expected - predicted)
    precision = len(true_positive) / len(predicted) if predicted else 0.0
    recall = len(true_positive) / len(expected) if expected else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if precision + recall else 0.0
    return {
        "expected": sorted(expected),
        "predicted": sorted(predicted),
        "truePositives": true_positive,
        "falsePositives": false_positive,
        "falseNegatives": false_negative,
        "precision": round(precision, 6),
        "recall": round(recall, 6),
        "f1": round(f1, 6),
    }


def benchmark() -> dict[str, Any]:
    architecture_results = {}
    for name, fixture in ARCHITECTURES.items():
        document = analyze(_plan(fixture, name))
        predicted_systems = {item["id"] for item in document["systems"]}
        system_metrics = _metrics(set(fixture["expectedSystems"]), predicted_systems)

        actions = {item["id"]: item for item in document["observedActions"]}
        expected_roles = fixture["expectedActionRoles"]
        role_matches = sum(
            1 for action_id, expected_role in expected_roles.items()
            if actions.get(action_id, {}).get("role") == expected_role
        )
        role_accuracy = role_matches / len(expected_roles) if expected_roles else 1.0

        state_transition_observed = bool(document["resources"])
        transition_recall = int(state_transition_observed == fixture["expectedStateTransition"])
        relationship_observed = bool(document["progressionRelationships"])
        relationship_accuracy = int(relationship_observed == fixture["expectedRelationship"])

        claims = document["claims"]
        claim_policy_ok = all(claims.get(key) is False for key in (
            "sourceAuthenticityVerified",
            "causalityProven",
            "serverAuthorityVerified",
            "replayable",
            "runtimeVerified",
            "gameplayVerified",
            "actionOutcomesVerified",
        ))

        architecture_results[name] = {
            "systemMetrics": system_metrics,
            "actionRoleAccuracy": round(role_accuracy, 6),
            "stateTransitionRecovery": transition_recall,
            "relationshipRecovery": relationship_accuracy,
            "observedActions": len(document["observedActions"]),
            "observedResources": len(document["resources"]),
            "observedRelationships": len(document["progressionRelationships"]),
            "evidenceTiers": sorted({item["evidenceTier"] for item in document["systems"]}),
            "claimPolicyCompliant": claim_policy_ok,
            "limitations": document["limitations"],
        }

    system_metrics = [item["systemMetrics"] for item in architecture_results.values()]
    action_scores = [item["actionRoleAccuracy"] for item in architecture_results.values()]
    transition_scores = [item["stateTransitionRecovery"] for item in architecture_results.values()]
    relationship_scores = [item["relationshipRecovery"] for item in architecture_results.values()]
    return {
        "schemaVersion": SCHEMA_VERSION,
        "benchmarkName": "authorized-developer-controlled-gameplay-architectures",
        "groundTruth": {
            "architectures": list(ARCHITECTURES),
            "systems": "Known feature-to-system mappings in the existing gameplay analyzer.",
            "actions": "Known action-role mappings in the existing gameplay analyzer.",
            "stateTransitions": "Controlled numeric client-visible before/after changes.",
            "relationships": "A relationship is expected only when an observed action has a resource effect.",
        },
        "architectures": architecture_results,
        "aggregate": {
            "architectureCount": len(architecture_results),
            "systemPrecisionMacro": round(sum(item["precision"] for item in system_metrics) / len(system_metrics), 6),
            "systemRecallMacro": round(sum(item["recall"] for item in system_metrics) / len(system_metrics), 6),
            "systemF1Macro": round(sum(item["f1"] for item in system_metrics) / len(system_metrics), 6),
            "actionRoleAccuracyMacro": round(sum(action_scores) / len(action_scores), 6),
            "stateTransitionRecoveryAccuracy": round(sum(transition_scores) / len(transition_scores), 6),
            "relationshipRecoveryAccuracy": round(sum(relationship_scores) / len(relationship_scores), 6),
            "allClaimPoliciesCompliant": all(item["claimPolicyCompliant"] for item in architecture_results.values()),
        },
        "interpretation": {
            "measures": "Controlled analyzer recovery against known client-visible evidence, not live gameplay success.",
            "doesNotMeasure": ["server authority", "causality", "remote payload correctness", "unsupported/custom control discovery"],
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
