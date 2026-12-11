#!/usr/bin/env python3
"""Audit synthetic fixture package contracts against controlled runtime inventory."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from controlled_luau_v108 import runtime_compatibility_inventory


CAPABILITY_KEYS = (
    "gameGetServiceSupported",
    "diagnosticGlobalsSupported",
    "instanceMethodsSupported",
    "signalMethodsSupported",
    "readablePropertiesSupported",
    "writablePropertiesSupported",
)


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _collect_semantic_contract_issues(
    package_dir: Path,
    capabilities: dict[str, Any],
) -> list[str]:
    issues: list[str] = []

    readable = capabilities.get("readablePropertiesSupported")
    readable_set = {str(item) for item in readable} if isinstance(readable, list) else set()

    writable = capabilities.get("writablePropertiesSupported")
    writable_set = {str(item) for item in writable} if isinstance(writable, list) else set()

    interfaces_payload = _load_json(package_dir / "InterfaceContracts.json")
    interfaces = interfaces_payload if isinstance(interfaces_payload, list) else []
    for item in interfaces:
        if not isinstance(item, dict):
            continue
        control_type = str(item.get("controlType") or "")
        if "." not in control_type:
            continue
        member_name = control_type.split(".", 1)[1].strip()
        if not member_name:
            continue
        if member_name not in readable_set:
            issues.append(
                "semantic contract mismatch: missing readablePropertiesSupported entry "
                f"for required control member {control_type} (interface {item.get('id')})"
            )

    requirements_payload = _load_json(package_dir / "SupportedRequirements.json")
    requirements = requirements_payload if isinstance(requirements_payload, list) else []
    supported_transition_ids = {
        str(item.get("id"))
        for item in requirements
        if isinstance(item, dict)
        and item.get("status") == "supported"
        and item.get("requirementType") == "state-transition"
        and isinstance(item.get("id"), str)
    }

    if "Value" not in writable_set and supported_transition_ids:
        transitions_payload = _load_json(package_dir / "StateTransitionContracts.json")
        transitions = transitions_payload if isinstance(transitions_payload, list) else []
        for item in transitions:
            if not isinstance(item, dict):
                continue
            transition_id = str(item.get("id") or "")
            if transition_id and transition_id not in supported_transition_ids:
                continue
            issues.append(
                "semantic contract mismatch: missing writablePropertiesSupported entry Value "
                f"required by supported transition {item.get('id')} ({item.get('path')})"
            )

    return issues


def _reference_script_path(package_dir: Path) -> Path | None:
    reference_root = package_dir.parent.parent / "reference_implementations"
    package_name = package_dir.name
    if package_name.startswith("simple-"):
        target = reference_root / "simple_reference.lua"
    elif package_name.startswith("intermediate-"):
        target = reference_root / "intermediate_reference.lua"
    elif package_name.startswith("complex-"):
        target = reference_root / "complex_reference.lua"
    else:
        return None
    return target if target.is_file() else None


def _collect_reference_usage_issues(
    package_dir: Path,
    capabilities: dict[str, Any],
) -> list[str]:
    reference_path = _reference_script_path(package_dir)
    if reference_path is None:
        return []

    readable = capabilities.get("readablePropertiesSupported")
    readable_set = {str(item) for item in readable} if isinstance(readable, list) else set()

    writable = capabilities.get("writablePropertiesSupported")
    writable_set = {str(item) for item in writable} if isinstance(writable, list) else set()

    issues: list[str] = []
    lines = reference_path.read_text(encoding="utf-8").splitlines()

    for line_number, line in enumerate(lines, start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        for member_name in ("Triggered", "Activated", "MouseButton1Click"):
            if f".{member_name}" in stripped and member_name not in readable_set:
                issues.append(
                    "reference usage mismatch: operation "
                    f"{member_name} used at {reference_path.name}:{line_number} "
                    "without explicit readablePropertiesSupported declaration"
                )
        if ".Value" in stripped and "=" in stripped and "Value" not in writable_set:
            issues.append(
                "reference usage mismatch: operation Value write used at "
                f"{reference_path.name}:{line_number} without explicit writablePropertiesSupported declaration"
            )

    return issues


def _audit_package(package_dir: Path, runtime_inventory: dict[str, Any]) -> dict[str, Any]:
    env_path = package_dir / "ExecutionEnvironmentRequirements.json"
    if not env_path.is_file():
        return {
            "package": str(package_dir),
            "skipped": True,
            "skipReason": "missing ExecutionEnvironmentRequirements.json",
            "issueCount": 0,
            "issues": [],
            "allChecksPassed": True,
        }

    payload = _load_json(env_path)
    provenance = payload.get("fixtureProvenance") if isinstance(payload.get("fixtureProvenance"), dict) else {}
    if provenance.get("sourceType") != "developer-owned-roblox-studio-fixture":
        return {
            "package": str(package_dir),
            "skipped": True,
            "skipReason": "not developer-owned synthetic fixture package",
            "issueCount": 0,
            "issues": [],
            "allChecksPassed": True,
        }
    capabilities = payload.get("harnessCapabilities") if isinstance(payload.get("harnessCapabilities"), dict) else {}
    unsupported_policy = payload.get("harnessUnsupportedPolicy") if isinstance(payload.get("harnessUnsupportedPolicy"), dict) else {}
    issues: list[str] = []

    for key in CAPABILITY_KEYS:
        expected = runtime_inventory.get(key)
        actual = capabilities.get(key)
        if not isinstance(actual, list):
            issues.append(f"missing harnessCapabilities.{key}")
            continue
        expected_set = {str(item) for item in expected} if isinstance(expected, list) else set()
        actual_set = {str(item) for item in actual}
        if expected_set != actual_set:
            issues.append(f"capability mismatch for {key}")

    runtime_policy = runtime_inventory.get("unsupportedOperationPolicy") if isinstance(runtime_inventory.get("unsupportedOperationPolicy"), dict) else {}
    runtime_known = runtime_inventory.get("knownUnsupportedOperations") if isinstance(runtime_inventory.get("knownUnsupportedOperations"), list) else []
    if str(unsupported_policy.get("default") or "") != str(runtime_policy.get("default") or ""):
        issues.append("unsupported policy default mismatch")
    documented_known = unsupported_policy.get("knownUnsupportedOperations")
    documented_known_set = {str(item) for item in documented_known} if isinstance(documented_known, list) else set()
    runtime_known_set = {str(item) for item in runtime_known}
    if documented_known_set != runtime_known_set:
        issues.append("known unsupported operation list mismatch")

    semantic_issues = _collect_semantic_contract_issues(package_dir, capabilities)
    reference_usage_issues = _collect_reference_usage_issues(package_dir, capabilities)
    issues.extend(semantic_issues)
    issues.extend(reference_usage_issues)

    return {
        "package": str(package_dir),
        "issueCount": len(issues),
        "issues": issues,
        "allChecksPassed": not issues,
        "semanticIssueCount": len(semantic_issues),
        "referenceUsageIssueCount": len(reference_usage_issues),
    }


def audit_packages(packages_root: Path) -> dict[str, Any]:
    runtime_inventory = runtime_compatibility_inventory()
    rows = []
    for package_dir in sorted(path for path in packages_root.iterdir() if path.is_dir()):
        rows.append(_audit_package(package_dir, runtime_inventory))

    audited_rows = [row for row in rows if not bool(row.get("skipped"))]
    skipped_rows = [row for row in rows if bool(row.get("skipped"))]

    return {
        "schemaVersion": "30.6.synthetic-fixture-compatibility-audit.2",
        "packagesRoot": str(packages_root),
        "runtimeInventory": runtime_inventory,
        "rows": rows,
        "auditedPackageCount": len(audited_rows),
        "skippedPackageCount": len(skipped_rows),
        "issueCount": sum(int(row.get("issueCount") or 0) for row in audited_rows),
        "overallPass": all(bool(row.get("allChecksPassed")) for row in audited_rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--packages-root",
        type=Path,
        default=Path("independent_ai_test_packages/ai_facing_packages"),
        help="Path containing AI-facing synthetic fixture packages.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Output JSON path.",
    )
    args = parser.parse_args()

    result = audit_packages(args.packages_root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "overallPass": result["overallPass"],
        "issueCount": result["issueCount"],
        "packageCount": len(result["rows"]),
    }))


if __name__ == "__main__":
    main()
