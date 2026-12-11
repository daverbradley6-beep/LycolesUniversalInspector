#!/usr/bin/env python3
"""Verify increasing complexity and scenario coverage across independent AI packages."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "30.6.independent-fixture-complexity-report.1"

TIERS = [
    ("simple", "simple-resource-management", "simple_reference_evaluation.json"),
    ("intermediate", "intermediate-event-driven-systems", "intermediate_reference_evaluation.json"),
    ("complex", "complex-interconnected-systems", "complex_reference_evaluation.json"),
]


@dataclass
class TierData:
    tier: str
    package_name: str
    metrics: dict[str, Any]


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _path_root(path: str) -> str:
    parts = [p for p in str(path).split(".") if p]
    if not parts:
        return "<unknown>"
    return parts[0]


def _domain(path: str) -> str:
    parts = [p for p in str(path).split(".") if p]
    if len(parts) >= 3 and parts[0] == "Workspace" and parts[1] == "DevOwnedFixture":
        return parts[2]
    if len(parts) >= 2:
        return ".".join(parts[:2])
    return parts[0] if parts else "<unknown>"


def _collect_tier(
    packages_root: Path,
    eval_root: Path,
    tier: str,
    package_name: str,
    eval_name: str,
) -> TierData:
    package_dir = packages_root / package_name
    interfaces = [item for item in _json(package_dir / "InterfaceContracts.json") if isinstance(item, dict)]
    transitions = [item for item in _json(package_dir / "StateTransitionContracts.json") if isinstance(item, dict)]
    ownership = [item for item in _json(package_dir / "StateOwnershipContracts.json") if isinstance(item, dict)]
    dependencies = _json(package_dir / "DependenciesAndPrerequisites.json")
    requirements = [item for item in _json(package_dir / "SupportedRequirements.json") if isinstance(item, dict)]
    acceptance = [item for item in _json(package_dir / "FunctionalAcceptanceCriteria.json") if isinstance(item, dict)]

    reference_eval = _json(eval_root / eval_name)
    stress_runs = [item for item in (reference_eval.get("runtimeCompatibility", {}).get("stressRuns", [])) if isinstance(item, dict)]
    stress_ids = {str(item.get("id") or "") for item in stress_runs}

    interface_roots = sorted({_path_root(str(item.get("path") or "")) for item in interfaces})
    interface_domains = sorted({_domain(str(item.get("path") or "")) for item in interfaces})
    state_domains = sorted({_domain(str(item.get("path") or "")) for item in transitions})

    ownership_ids = {str(item.get("id") or "") for item in ownership}
    transitions_with_ownership = sum(
        1
        for item in transitions
        if isinstance(item.get("ownershipRef"), str) and item.get("ownershipRef") in ownership_ids
    )

    expected_ordering_profiles = {
        "repeated-initialization-cleanup",
        "high-event-volume",
        "rapid-state-changes",
    }

    metrics = {
        "requiredPlaceId": dependencies.get("requiredPlaceId"),
        "interfaceCount": len(interfaces),
        "transitionCount": len(transitions),
        "stateOwnershipCount": len(ownership),
        "supportedRequirementCount": sum(1 for item in requirements if item.get("status") == "supported"),
        "acceptanceCriteriaCount": len(acceptance),
        "requiredInterfaceCount": len(dependencies.get("requiredInterfaces", [])) if isinstance(dependencies.get("requiredInterfaces"), list) else 0,
        "requiredStatePathCount": len(dependencies.get("requiredStatePaths", [])) if isinstance(dependencies.get("requiredStatePaths"), list) else 0,
        "interfaceRoots": interface_roots,
        "interfaceRootCount": len(interface_roots),
        "interfaceDomains": interface_domains,
        "stateDomains": state_domains,
        "stateDomainCount": len(state_domains),
        "distinctInterfaceKinds": sorted({str(item.get("kind") or "") for item in interfaces}),
        "ownershipCoverage": {
            "transitionsWithOwnershipRef": transitions_with_ownership,
            "ownershipMapped": transitions_with_ownership == len(transitions),
        },
        "interconnectedDependencies": {
            "crossRootInterfaces": len(interface_roots) > 1,
            "crossDomainStateMutations": len(state_domains) > 1,
            "crossSystemInteraction": len(interface_domains) > 1,
        },
        "eventOrderingCoverage": {
            "expectedProfiles": sorted(expected_ordering_profiles),
            "presentProfiles": sorted(stress_ids),
            "allOrderingProfilesPresent": expected_ordering_profiles.issubset(stress_ids),
            "eventConnectionLifecycleOk": bool(reference_eval.get("measuredRuntimeQuality", {}).get("eventConnectionLifecycle", {}).get("ok")),
        },
        "dependencyFailureCoverage": {
            "dependencyFailureProfilePresent": "dependency-failure" in stress_ids,
            "dependencyFailureScriptOk": bool(next((item.get("scriptOk") for item in stress_runs if item.get("id") == "dependency-failure"), False)),
            "errorHandlingRecoveryOk": bool(reference_eval.get("measuredRuntimeQuality", {}).get("errorHandlingRecovery", {}).get("ok")),
        },
        "recoveryBehaviorCoverage": {
            "initializationShutdownOk": bool(reference_eval.get("measuredRuntimeQuality", {}).get("initializationShutdown", {}).get("ok")),
            "repeatedExecutionOk": bool(reference_eval.get("measuredRuntimeQuality", {}).get("repeatedExecution", {}).get("ok")),
            "longDurationStabilityOk": bool(reference_eval.get("measuredRuntimeQuality", {}).get("longDurationStability", {}).get("ok")),
        },
        "referenceEvaluation": {
            "acceptanceCompleteness": reference_eval.get("acceptance", {}).get("completeness"),
            "supportedCompleteness": reference_eval.get("requirementValidation", {}).get("supportedCompleteness"),
            "defectCount": len(reference_eval.get("defects", [])),
        },
        "complexityScore": (
            len(interfaces) * 3
            + len(transitions) * 3
            + len(ownership) * 2
            + len(interface_roots)
            + len(interface_domains)
            + len(state_domains)
        ),
    }

    return TierData(tier=tier, package_name=package_name, metrics=metrics)


def verify(packages_root: Path, eval_root: Path) -> dict[str, Any]:
    rows = [
        _collect_tier(packages_root, eval_root, tier, package, eval_name)
        for tier, package, eval_name in TIERS
    ]

    ordered = rows
    monotonic_checks = {
        "interfaceCount": all(ordered[i].metrics["interfaceCount"] < ordered[i + 1].metrics["interfaceCount"] for i in range(len(ordered) - 1)),
        "transitionCount": all(ordered[i].metrics["transitionCount"] < ordered[i + 1].metrics["transitionCount"] for i in range(len(ordered) - 1)),
        "stateOwnershipCount": all(ordered[i].metrics["stateOwnershipCount"] < ordered[i + 1].metrics["stateOwnershipCount"] for i in range(len(ordered) - 1)),
        "requiredInterfaceCount": all(ordered[i].metrics["requiredInterfaceCount"] < ordered[i + 1].metrics["requiredInterfaceCount"] for i in range(len(ordered) - 1)),
        "requiredStatePathCount": all(ordered[i].metrics["requiredStatePathCount"] < ordered[i + 1].metrics["requiredStatePathCount"] for i in range(len(ordered) - 1)),
        "complexityScore": all(ordered[i].metrics["complexityScore"] < ordered[i + 1].metrics["complexityScore"] for i in range(len(ordered) - 1)),
    }

    coverage_checks = []
    for row in ordered:
        metrics = row.metrics
        coverage_checks.extend(
            [
                metrics["ownershipCoverage"]["ownershipMapped"],
                metrics["eventOrderingCoverage"]["allOrderingProfilesPresent"],
                metrics["eventOrderingCoverage"]["eventConnectionLifecycleOk"],
                metrics["dependencyFailureCoverage"]["dependencyFailureProfilePresent"],
                metrics["dependencyFailureCoverage"]["errorHandlingRecoveryOk"],
                metrics["recoveryBehaviorCoverage"]["initializationShutdownOk"],
                metrics["recoveryBehaviorCoverage"]["repeatedExecutionOk"],
                metrics["recoveryBehaviorCoverage"]["longDurationStabilityOk"],
                metrics["referenceEvaluation"]["acceptanceCompleteness"] == 1.0,
                metrics["referenceEvaluation"]["supportedCompleteness"] == 1.0,
                metrics["referenceEvaluation"]["defectCount"] == 0,
            ]
        )

    progression = {
        "simple": ordered[0].metrics,
        "intermediate": ordered[1].metrics,
        "complex": ordered[2].metrics,
    }

    return {
        "schemaVersion": SCHEMA_VERSION,
        "packagesRoot": str(packages_root),
        "evaluationAnswersRoot": str(eval_root),
        "complexityProgression": progression,
        "monotonicIncreaseChecks": monotonic_checks,
        "coverageChecksAllPassed": all(coverage_checks),
        "allMonotonicIncreaseChecksPassed": all(monotonic_checks.values()),
        "overallPass": all(coverage_checks) and all(monotonic_checks.values()),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packages-root", type=Path, default=Path("independent_ai_test_packages") / "ai_facing_packages")
    parser.add_argument("--evaluation-answers-root", type=Path, default=Path("independent_ai_test_packages") / "evaluation_answers")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    report = verify(args.packages_root, args.evaluation_answers_root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "schemaVersion": report["schemaVersion"],
        "overallPass": report["overallPass"],
        "allMonotonicIncreaseChecksPassed": report["allMonotonicIncreaseChecksPassed"],
        "coverageChecksAllPassed": report["coverageChecksAllPassed"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
