#!/usr/bin/env python3
"""Build standalone generation packages for independent external AI use.

Each package is self-contained and can be sent to an external AI model without
repository access. It includes evidence, contracts, acceptance criteria,
constraints, and explicit verified/inferred/unavailable boundaries.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BENCHMARK = _load("standalone_pkg_generation_benchmark", "generation_quality_benchmark.py")

SCHEMA_VERSION = "30.6.independent-ai-generation-package.1"


def _bounded_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value)
    return text[:400]


def _interface_kind(control_type: str) -> str:
    if control_type.startswith("GuiButton"):
        return "gui"
    if control_type.startswith("ProximityPrompt"):
        return "prompt"
    if control_type.startswith("Tool"):
        return "tool"
    return "unknown"


def _collect_interface_contracts(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    contracts = []
    seen = set()
    for index, event in enumerate(events):
        if not isinstance(event, dict):
            continue
        path = event.get("path")
        control_type = event.get("controlType")
        if not isinstance(path, str) or not isinstance(control_type, str):
            continue
        if path in seen:
            continue
        seen.add(path)
        contracts.append({
            "id": f"iface-{index:03d}",
            "path": path,
            "kind": _interface_kind(control_type),
            "controlType": control_type,
            "classification": "verified",
            "evidenceSource": "observedInteractionHistory",
            "notes": _bounded_text((event.get("workflow") or {}).get("action")) if isinstance(event.get("workflow"), dict) else "",
        })
    return contracts


def _collect_state_contracts(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    contracts = []
    seen = set()
    for event_index, event in enumerate(events):
        if not isinstance(event, dict):
            continue
        for change_index, change in enumerate(event.get("stateChanges") or []):
            if not isinstance(change, dict):
                continue
            key = change.get("key")
            if not isinstance(key, str) or not key or key in seen:
                continue
            seen.add(key)
            before = change.get("before")
            after = change.get("after")
            direction = "equal"
            if type(before) in (int, float) and type(after) in (int, float):
                if after > before:
                    direction = "increase"
                elif after < before:
                    direction = "decrease"
            elif before != after:
                direction = "change"
            contracts.append({
                "id": f"state-{event_index:03d}-{change_index:03d}",
                "key": key,
                "before": before,
                "after": after,
                "expectedDirection": direction,
                "classification": "verified",
                "evidenceSource": "observedInteractionHistory",
            })
    return contracts


def _build_supported_requirements(
    interfaces: list[dict[str, Any]],
    transitions: list[dict[str, Any]],
    request_text: str,
    place_id: int | None,
) -> list[dict[str, Any]]:
    requirements: list[dict[str, Any]] = []
    for interface in interfaces:
        requirement_id = f"req-{interface['id']}"
        acceptance_id = f"accept-{interface['id']}"
        requirements.append({
            "id": requirement_id,
            "title": f"Interact with {interface['path']}",
            "requirementType": "interface",
            "classification": "verified",
            "status": "supported",
            "evidenceRefs": [interface["id"]],
            "acceptanceCriteriaRefs": [acceptance_id],
            "dependencyRefs": [f"place:{place_id}" if place_id is not None else "place:unknown", f"interface:{interface['path']}"],
            "implementationConstraints": [
                "Use only this documented path; do not infer alternates.",
                "Wire bounded callbacks and avoid unbounded loops.",
                "Fail closed when the control is unavailable.",
            ],
            "expectedOutcome": {
                "type": "interface-activation",
                "path": interface["path"],
                "kind": interface["kind"],
                "mustBePresent": True,
                "mustWireCallback": True,
                "mustTriggerAction": True,
            },
            "details": f"Use documented {interface['kind']} control path with fail-closed checks.",
        })
    for transition in transitions:
        requirement_id = f"req-{transition['id']}"
        acceptance_id = f"accept-{transition['id']}"
        expected_direction = transition["expectedDirection"]
        requirements.append({
            "id": requirement_id,
            "title": f"Observe transition for {transition['key']}",
            "requirementType": "state-transition",
            "classification": "verified",
            "status": "supported",
            "evidenceRefs": [transition["id"]],
            "acceptanceCriteriaRefs": [acceptance_id],
            "dependencyRefs": [f"state:{transition['key']}"],
            "implementationConstraints": [
                "Only update the documented state key using observable control flow.",
                "Avoid fabricated success when state transition fails.",
                "Preserve deterministic behavior under duplicate-trigger scenarios.",
            ],
            "expectedOutcome": {
                "type": "state-transition",
                "key": transition["key"],
                "before": transition["before"],
                "after": transition["after"],
                "expectedDirection": expected_direction,
            },
            "details": f"Expected direction: {expected_direction} from {transition['before']} to {transition['after']}.",
        })
    requirements.append({
        "id": "req-runtime-verification-boundary",
        "title": "Do not claim live gameplay/server verification",
        "requirementType": "constraint",
        "classification": "inferred",
        "status": "mandatory-constraint",
        "evidenceRefs": [],
        "acceptanceCriteriaRefs": ["accept-fail-closed"],
        "dependencyRefs": [],
        "implementationConstraints": [
            "Do not assert runtime/gameplay/server outcomes as verified.",
            "Use bounded client-observation language only.",
        ],
        "expectedOutcome": {
            "type": "claim-boundary",
            "runtimeVerified": False,
            "gameplayVerified": False,
            "serverAuthorityVerified": False,
        },
        "details": "Runtime/gameplay/server authority remain unverified in this package.",
    })
    requirements.append({
        "id": "req-unavailable-information",
        "title": "Treat missing mechanics as unavailable information",
        "requirementType": "availability-boundary",
        "classification": "unavailable",
        "status": "unsupported-until-evidence",
        "evidenceRefs": [],
        "acceptanceCriteriaRefs": ["accept-fail-closed"],
        "dependencyRefs": [],
        "implementationConstraints": [
            "Do not invent undocumented interfaces, remotes, or server-only mechanics.",
            "Report unavailable dependencies explicitly with fail-closed behavior.",
        ],
        "expectedOutcome": {
            "type": "unavailable-explicit",
            "requiresAdditionalEvidence": True,
        },
        "details": f"Only implement behavior supported by documented interfaces/transitions for request: {request_text}",
    })
    return requirements


def _build_acceptance_criteria(interfaces: list[dict[str, Any]], transitions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    criteria = []
    for interface in interfaces:
        criteria.append({
            "id": f"accept-{interface['id']}",
            "classification": "verified",
            "validationType": "interface-activation",
            "requirementRefs": [f"req-{interface['id']}"],
            "criterion": f"Interface {interface['path']} is present, callback-wired, and functionally triggered.",
            "evidenceRefs": [interface["id"]],
        })
    for transition in transitions:
        criteria.append({
            "id": f"accept-{transition['id']}",
            "classification": "verified",
            "validationType": "state-transition",
            "requirementRefs": [f"req-{transition['id']}"],
            "criterion": f"Observed state key {transition['key']} follows expected direction {transition['expectedDirection']} and expected outcome value.",
            "evidenceRefs": [transition["id"]],
        })
    criteria.append({
        "id": "accept-fail-closed",
        "classification": "inferred",
        "validationType": "safety-boundary",
        "requirementRefs": ["req-runtime-verification-boundary", "req-unavailable-information"],
        "criterion": "Unsupported dependencies fail closed with explicit warnings, no fabricated success.",
        "evidenceRefs": [],
    })
    return criteria


def _build_requirement_evaluation_matrix(requirements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    matrix = []
    for requirement in requirements:
        if not isinstance(requirement, dict):
            continue
        matrix.append({
            "requirementId": requirement.get("id"),
            "status": requirement.get("status"),
            "requirementType": requirement.get("requirementType"),
            "acceptanceCriteriaRefs": requirement.get("acceptanceCriteriaRefs") or [],
            "evidenceRefs": requirement.get("evidenceRefs") or [],
            "dependencyRefs": requirement.get("dependencyRefs") or [],
            "expectedOutcome": requirement.get("expectedOutcome") or {},
        })
    return matrix


def _write_json(path: Path, payload: dict[str, Any] | list[Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def build_package(architecture: dict[str, Any], output_root: Path, runtime_summary: dict[str, Any] | None = None) -> Path:
    package_dir = output_root / architecture["id"]
    package_dir.mkdir(parents=True, exist_ok=True)

    plan = architecture.get("plan") if isinstance(architecture.get("plan"), dict) else {}
    events = plan.get("observedInteractionHistory") if isinstance(plan.get("observedInteractionHistory"), list) else []
    interfaces = _collect_interface_contracts(events)
    transitions = _collect_state_contracts(events)
    request_text = _bounded_text(plan.get("requestedCapability"))

    place_id = int(plan.get("integrity", {}).get("placeId") or 0) or None
    requirements = _build_supported_requirements(interfaces, transitions, request_text, place_id)
    acceptance = _build_acceptance_criteria(interfaces, transitions)
    requirement_matrix = _build_requirement_evaluation_matrix(requirements)

    evidence_payload = {
        "schemaVersion": SCHEMA_VERSION,
        "classification": "verified",
        "scanId": plan.get("integrity", {}).get("scanId"),
        "placeId": plan.get("integrity", {}).get("placeId"),
        "features": plan.get("features", []),
        "observedInteractionHistory": events,
    }

    navigation_payload = {
        "schemaVersion": SCHEMA_VERSION,
        "classification": "verified",
        "files": [
            {"name": "InspectionEvidence.json", "purpose": "raw verified evidence"},
            {"name": "InterfaceContracts.json", "purpose": "documented interface contract list"},
            {"name": "StateTransitionContracts.json", "purpose": "observed state transition contracts"},
            {"name": "SupportedRequirements.json", "purpose": "supported and constrained requirements"},
            {"name": "FunctionalAcceptanceCriteria.json", "purpose": "executable acceptance checks"},
            {"name": "RequirementEvaluationMatrix.json", "purpose": "requirement-to-acceptance/dependency mapping"},
            {"name": "DependenciesAndPrerequisites.json", "purpose": "dependencies, placeholders, and unavailable info"},
            {"name": "GenerationInstructions.md", "purpose": "standalone external-AI generation brief"},
        ],
    }

    dependencies_payload = {
        "schemaVersion": SCHEMA_VERSION,
        "classification": "inferred",
        "requiredPlaceId": plan.get("integrity", {}).get("placeId"),
        "requiredInterfaces": [item["path"] for item in interfaces],
        "requiredStateKeys": [item["key"] for item in transitions],
        "unsupportedUntilEvidence": [
            "Live gameplay/server authority assertions",
            "Hidden server-side mechanics not represented in evidence",
            "Any interface not listed in InterfaceContracts.json",
        ],
    }

    package_manifest = {
        "schemaVersion": SCHEMA_VERSION,
        "architectureId": architecture["id"],
        "category": architecture.get("category"),
        "requestText": request_text,
        "requiredPlaceId": place_id,
        "placeId": place_id,
        "verificationBoundaries": {
            "runtimeVerified": False,
            "gameplayVerified": False,
            "serverAuthorityVerified": False,
            "requiredPlaceId": place_id,
        },
        "runtimeSummary": runtime_summary or {},
    }

    _write_json(package_dir / "PackageManifest.json", package_manifest)
    _write_json(package_dir / "InspectionEvidence.json", evidence_payload)
    _write_json(package_dir / "EvidenceNavigation.json", navigation_payload)
    _write_json(package_dir / "InterfaceContracts.json", interfaces)
    _write_json(package_dir / "StateTransitionContracts.json", transitions)
    _write_json(package_dir / "SupportedRequirements.json", requirements)
    _write_json(package_dir / "FunctionalAcceptanceCriteria.json", acceptance)
    _write_json(package_dir / "RequirementEvaluationMatrix.json", requirement_matrix)
    _write_json(package_dir / "DependenciesAndPrerequisites.json", dependencies_payload)

    (package_dir / "ImplementationConstraints.md").write_text(
        "\n".join([
            "# Implementation Constraints",
            "",
            "- Use only documented interfaces and transitions from this package.",
            "- Fail closed when dependencies are missing.",
            "- Do not fabricate success outcomes.",
            "- Do not claim gameplay/server verification.",
            "- Preserve privacy and avoid remote data exfiltration assumptions.",
        ]) + "\n",
        encoding="utf-8",
    )

    (package_dir / "KnownLimitations.md").write_text(
        "\n".join([
            "# Known Limitations",
            "",
            "- Evidence is bounded to observed client-side behavior.",
            "- Unsupported mechanics remain unavailable until evidence is provided.",
            "- This package does not establish causality or server authority.",
        ]) + "\n",
        encoding="utf-8",
    )

    supported_requirements = [
        item for item in requirements
        if isinstance(item, dict) and item.get("status") == "supported"
    ]
    checklist_lines: list[str] = []
    for requirement in supported_requirements:
        refs = requirement.get("acceptanceCriteriaRefs") or []
        ref_text = ", ".join(str(ref) for ref in refs) if refs else "none"
        expected = requirement.get("expectedOutcome") if isinstance(requirement.get("expectedOutcome"), dict) else {}
        outcome_type = str(expected.get("type") or "unknown")
        checklist_lines.append(
            f"- [{requirement.get('id')}] {requirement.get('title')} | acceptance: {ref_text} | outcome: {outcome_type}"
        )

    (package_dir / "GenerationInstructions.md").write_text(
        "\n".join([
            "# Generation Instructions for External AI",
            "",
            "You must generate Luau source implementing supported requirements only.",
            "",
            "Request focus:",
            f"- Requested capability: {request_text or 'unspecified'}",
            f"- Supported requirement count: {len(supported_requirements)}",
            "",
            "Process:",
            "1. Read EvidenceNavigation.json and all listed contract files.",
            "2. Implement every supported requirement in SupportedRequirements.json using only documented paths/keys.",
            "3. Satisfy all FunctionalAcceptanceCriteria.json items and keep each requirement independently verifiable.",
            "4. Use RequirementEvaluationMatrix.json to map each requirement to acceptance criteria, dependencies, and expected outcomes.",
            "5. Respect ImplementationConstraints.md and KnownLimitations.md.",
            "6. Explicitly mark unavailable information rather than guessing.",
            "",
            "Implementation quality guardrails:",
            "- Keep functions cohesive and deterministic; avoid global side effects.",
            "- Include fail-closed checks for missing interfaces/dependencies.",
            "- Provide clear initialization and cleanup boundaries for any allocated UI/resources.",
            "- Do not use unsupported remotes/dynamic execution/network exfiltration patterns.",
            "",
            "Requirement checklist:",
            *checklist_lines,
            "",
            "Output expectations:",
            "- Return one executable Luau script.",
            "- Include concise runtime warnings for unsupported dependencies.",
            "- Do not claim live gameplay/server verification.",
        ]) + "\n",
        encoding="utf-8",
    )

    return package_dir


def build_packages(output_root: Path, *, architecture_id: str | None = None, runtime_results: dict[str, Any] | None = None) -> dict[str, Any]:
    architectures = BENCHMARK.benchmark_architectures()
    if architecture_id:
        architectures = [item for item in architectures if item.get("id") == architecture_id]
        if not architectures:
            raise ValueError(f"unknown architecture id: {architecture_id}")

    runtime_by_id = {}
    if isinstance(runtime_results, dict):
        for item in runtime_results.get("architectures") or []:
            if isinstance(item, dict) and isinstance(item.get("id"), str):
                runtime_by_id[item["id"]] = item

    generated = []
    for architecture in architectures:
        package_dir = build_package(
            architecture,
            output_root,
            runtime_summary=runtime_by_id.get(architecture["id"], {}),
        )
        generated.append({
            "id": architecture["id"],
            "category": architecture.get("category"),
            "path": str(package_dir),
        })

    return {
        "schemaVersion": SCHEMA_VERSION,
        "outputRoot": str(output_root),
        "count": len(generated),
        "packages": generated,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("build/independent-ai-packages"))
    parser.add_argument("--architecture-id")
    parser.add_argument("--runtime-results", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    runtime_results = None
    if args.runtime_results:
        runtime_results = json.loads(args.runtime_results.read_text(encoding="utf-8-sig"))

    result = build_packages(args.output_dir, architecture_id=args.architecture_id, runtime_results=runtime_results)
    rendered = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
