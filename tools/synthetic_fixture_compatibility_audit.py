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


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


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

    return {
        "package": str(package_dir),
        "issueCount": len(issues),
        "issues": issues,
        "allChecksPassed": not issues,
    }


def audit_packages(packages_root: Path) -> dict[str, Any]:
    runtime_inventory = runtime_compatibility_inventory()
    rows = []
    for package_dir in sorted(path for path in packages_root.iterdir() if path.is_dir()):
        rows.append(_audit_package(package_dir, runtime_inventory))

    audited_rows = [row for row in rows if not bool(row.get("skipped"))]
    skipped_rows = [row for row in rows if bool(row.get("skipped"))]

    return {
        "schemaVersion": "30.6.synthetic-fixture-compatibility-audit.1",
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
