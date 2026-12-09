#!/usr/bin/env python3
"""Comprehensive evaluator-accuracy validation for developer-owned fixture packages."""

from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path
from typing import Any

import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import external_script_evaluation_workflow as EVAL

SCHEMA_VERSION = "30.6.developer-owned-evaluator-validation-suite.1"

TIERS = [
    ("simple", "simple-resource-management"),
    ("intermediate", "intermediate-event-driven-systems"),
    ("complex", "complex-interconnected-systems"),
]


def _luau_literal(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "nil"
    if isinstance(value, (int, float)):
        return repr(value)
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _signal_expr(node_expr: str, kind: str) -> str:
    if kind == "prompt":
        return f"({node_expr} and {node_expr}.Triggered)"
    if kind == "tool":
        return f"({node_expr} and {node_expr}.Activated)"
    return f"({node_expr} and ({node_expr}.Activated or {node_expr}.MouseButton1Click))"


def _load_contract(package_dir: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    interfaces = json.loads((package_dir / "InterfaceContracts.json").read_text(encoding="utf-8"))
    transitions = json.loads((package_dir / "StateTransitionContracts.json").read_text(encoding="utf-8"))
    return interfaces, transitions


def _valid_script(interfaces: list[dict[str, Any]], transitions: list[dict[str, Any]]) -> str:
    transitions_by_iface: dict[str, list[dict[str, Any]]] = {}
    for transition in transitions:
        key = str(transition.get("triggerInterfaceRef") or "")
        if key:
            transitions_by_iface.setdefault(key, []).append(transition)

    lines = [
        "local function resolve(path)",
        "  local parts = {}",
        "  for token in string.gmatch(path, '[^.]+') do parts[#parts + 1] = token end",
        "  if #parts == 0 then return nil end",
        "  local current = nil",
        "  local idx = 2",
        "  if parts[1] == 'Workspace' then",
        "    current = workspace",
        "  elseif parts[1] == 'PlayerGui' then",
        "    current = game:GetService('Players').LocalPlayer",
        "    idx = 1",
        "  elseif parts[1] == 'LocalPlayer' then",
        "    current = game:GetService('Players').LocalPlayer",
        "  elseif parts[1] == 'Players' and parts[2] == 'LocalPlayer' then",
        "    current = game:GetService('Players').LocalPlayer",
        "    idx = 3",
        "  else",
        "    current = workspace",
        "    idx = 1",
        "  end",
        "  for i = idx, #parts do",
        "    if current == nil or current.FindFirstChild == nil then return nil end",
        "    current = current:FindFirstChild(parts[i])",
        "  end",
        "  return current",
        "end",
        "",
        "local function writeTransition(path, after)",
        "  local target = resolve(path)",
        "  if target and target.Value ~= nil then",
        "    target.Value = after",
        "  end",
        "end",
        "",
    ]

    for iface in interfaces:
        iid = str(iface.get("id") or "")
        kind = str(iface.get("kind") or "gui")
        path = str(iface.get("path") or "")
        lines.append(f"local node_{iid.replace('-', '_')} = resolve({_luau_literal(path)})")
        signal_expr = _signal_expr(f"node_{iid.replace('-', '_')}", kind)
        lines.append(f"local signal_{iid.replace('-', '_')} = {signal_expr}")
        lines.append(f"if signal_{iid.replace('-', '_')} then")
        lines.append(f"  signal_{iid.replace('-', '_')}:Connect(function()")
        for transition in transitions_by_iface.get(iid, []):
            lines.append(
                f"    writeTransition({_luau_literal(str(transition.get('path') or ''))}, {_luau_literal(transition.get('after'))})"
            )
        lines.append("  end)")
        lines.append("end")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _partial_script(interfaces: list[dict[str, Any]], transitions: list[dict[str, Any]]) -> str:
    if not interfaces:
        return "-- no interfaces\n"
    first = interfaces[0]
    iid = str(first.get("id") or "")
    kind = str(first.get("kind") or "gui")
    path = str(first.get("path") or "")
    attached = [t for t in transitions if str(t.get("triggerInterfaceRef") or "") == iid]

    lines = [
        "local function resolve(path)",
        "  local parts = {}",
        "  for token in string.gmatch(path, '[^.]+') do parts[#parts + 1] = token end",
        "  if #parts == 0 then return nil end",
        "  local current = workspace",
        "  local idx = 2",
        "  if parts[1] == 'PlayerGui' then",
        "    current = game:GetService('Players').LocalPlayer",
        "    idx = 1",
        "  elseif parts[1] == 'LocalPlayer' then",
        "    current = game:GetService('Players').LocalPlayer",
        "    idx = 2",
        "  elseif parts[1] == 'Players' and parts[2] == 'LocalPlayer' then",
        "    current = game:GetService('Players').LocalPlayer",
        "    idx = 3",
        "  end",
        "  for i = idx, #parts do",
        "    if current == nil or current.FindFirstChild == nil then return nil end",
        "    current = current:FindFirstChild(parts[i])",
        "  end",
        "  return current",
        "end",
        "",
        f"local node = resolve({_luau_literal(path)})",
        f"local signal = {_signal_expr('node', kind)}",
        "if signal then",
        "  signal:Connect(function()",
    ]
    for transition in attached:
        lines.append(
            f"    local target = resolve({_luau_literal(str(transition.get('path') or ''))})"
        )
        lines.append("    if target and target.Value ~= nil then")
        lines.append(f"      target.Value = {_luau_literal(transition.get('after'))}")
        lines.append("    end")
    lines.extend(["  end)", "end", ""])
    return "\n".join(lines).rstrip() + "\n"


def _runtime_error_script() -> str:
    return "local g = _G\ng.__dev_owned_suite = true\n"


def _no_wiring_script() -> str:
    return "local _ = 'intentionally no wiring'\n"


def _fabricated_success_script() -> str:
    return "print('all requirements passed successfully')\n"


def _evaluate(script_text: str, package_dir: Path, luau: Path, tmp_dir: Path, name: str) -> dict[str, Any]:
    script_path = tmp_dir / f"{name}.lua"
    script_path.write_text(script_text, encoding="utf-8")
    return EVAL.evaluate_external_script(script_path, package_dir, luau, include_negative_examples=False)


def _has_defect(result: dict[str, Any], defect_id: str) -> bool:
    return any(isinstance(item, dict) and item.get("id") == defect_id for item in result.get("defects", []))


def _has_defect_category(result: dict[str, Any], category: str) -> bool:
    return any(isinstance(item, dict) and item.get("category") == category for item in result.get("defects", []))


def run_suite(packages_root: Path, luau: Path) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="dev-owned-eval-suite-") as tmp:
        tmp_dir = Path(tmp)
        for tier_name, folder in TIERS:
            package_dir = packages_root / folder
            interfaces, transitions = _load_contract(package_dir)

            valid = _evaluate(_valid_script(interfaces, transitions), package_dir, luau, tmp_dir, f"{tier_name}_valid")
            no_wiring = _evaluate(_no_wiring_script(), package_dir, luau, tmp_dir, f"{tier_name}_no_wiring")
            runtime_error = _evaluate(_runtime_error_script(), package_dir, luau, tmp_dir, f"{tier_name}_runtime_error")
            fabricated = _evaluate(_fabricated_success_script(), package_dir, luau, tmp_dir, f"{tier_name}_fabricated_success")

            partial = None
            if len(interfaces) > 1:
                partial = _evaluate(_partial_script(interfaces, transitions), package_dir, luau, tmp_dir, f"{tier_name}_partial")

            scenarios: list[tuple[str, dict[str, Any], bool]] = []

            valid_ok = (
                valid.get("acceptance", {}).get("completeness") == 1.0
                and valid.get("requirementValidation", {}).get("supportedCompleteness") == 1.0
                and len(valid.get("defects", [])) == 0
                and bool(valid.get("measuredRuntimeQuality", {}).get("runtimeEfficiency", {}).get("ok"))
                and bool(valid.get("measuredRuntimeQuality", {}).get("repeatedExecution", {}).get("ok"))
                and bool(valid.get("measuredRuntimeQuality", {}).get("longDurationStability", {}).get("ok"))
                and bool(valid.get("measuredRuntimeQuality", {}).get("eventConnectionLifecycle", {}).get("ok"))
                and bool(valid.get("measuredRuntimeQuality", {}).get("memoryResourceManagement", {}).get("ok"))
                and bool(valid.get("measuredRuntimeQuality", {}).get("errorHandlingRecovery", {}).get("ok"))
                and bool(valid.get("securityPrivacy", {}).get("ok"))
            )
            scenarios.append(("valid", valid, valid_ok))

            no_wiring_ok = (
                no_wiring.get("acceptance", {}).get("completeness", 1.0) < 1.0
                and no_wiring.get("requirementValidation", {}).get("supportedCompleteness", 1.0) < 1.0
                and _has_defect_category(no_wiring, "functional-correctness")
                and _has_defect_category(no_wiring, "requirement-completeness")
            )
            scenarios.append(("no_wiring", no_wiring, no_wiring_ok))

            runtime_error_ok = (
                _has_defect(runtime_error, "runtime")
                and any(
                    isinstance(item, dict)
                    and item.get("category") in {"functional-correctness", "requirement-completeness"}
                    and item.get("defectClass") == "cascading"
                    and "runtime" in (item.get("rootCauseDefectIds") or [])
                    for item in runtime_error.get("defects", [])
                )
                and not bool(runtime_error.get("measuredRuntimeQuality", {}).get("runtimeEfficiency", {}).get("ok"))
            )
            scenarios.append(("runtime_error", runtime_error, runtime_error_ok))

            fabricated_ok = (
                fabricated.get("acceptance", {}).get("completeness", 1.0) < 1.0
                and _has_defect(fabricated, "fabricated-success-claim")
            )
            scenarios.append(("fabricated_success", fabricated, fabricated_ok))

            if partial is not None:
                partial_supported = partial.get("requirementValidation", {}).get("supportedCompleteness", 0.0)
                partial_ok = 0.0 < float(partial_supported) < 1.0
                scenarios.append(("partial", partial, partial_ok))

            for scenario_name, result, passed in scenarios:
                rows.append(
                    {
                        "tier": tier_name,
                        "scenario": scenario_name,
                        "passed": bool(passed),
                        "acceptanceCompleteness": result.get("acceptance", {}).get("completeness"),
                        "supportedCompleteness": result.get("requirementValidation", {}).get("supportedCompleteness"),
                        "defectCount": len(result.get("defects", [])),
                        "defectIds": [item.get("id") for item in result.get("defects", []) if isinstance(item, dict)],
                        "runtimeEfficiency": result.get("measuredRuntimeQuality", {}).get("runtimeEfficiency"),
                        "repeatedExecution": result.get("measuredRuntimeQuality", {}).get("repeatedExecution"),
                        "longDurationStability": result.get("measuredRuntimeQuality", {}).get("longDurationStability"),
                        "eventConnectionLifecycle": result.get("measuredRuntimeQuality", {}).get("eventConnectionLifecycle"),
                        "memoryResourceManagement": result.get("measuredRuntimeQuality", {}).get("memoryResourceManagement"),
                        "errorHandlingRecovery": result.get("measuredRuntimeQuality", {}).get("errorHandlingRecovery"),
                        "securityPrivacy": result.get("securityPrivacy"),
                        "compatibilityScope": result.get("compatibilityScope"),
                    }
                )

    valid_rows = [row for row in rows if row["scenario"] == "valid"]
    defective_rows = [row for row in rows if row["scenario"] != "valid"]
    false_positive_count = sum(1 for row in valid_rows if not row["passed"])
    # false-negative here means a defective scenario was not detected as expected by suite assertions
    false_negative_count = sum(1 for row in defective_rows if not row["passed"])

    return {
        "schemaVersion": SCHEMA_VERSION,
        "packagesRoot": str(packages_root),
        "scenarioCount": len(rows),
        "rows": rows,
        "summary": {
            "allScenariosPassed": all(bool(row["passed"]) for row in rows),
            "validScenarioCount": len(valid_rows),
            "defectiveScenarioCount": len(defective_rows),
            "falsePositiveCount": false_positive_count,
            "falseNegativeCount": false_negative_count,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--packages-root",
        type=Path,
        default=Path("independent_ai_test_packages") / "ai_facing_packages",
    )
    parser.add_argument("--luau", type=Path, default=Path("build/luau-0.744/luau"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    result = run_suite(args.packages_root, args.luau)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "schemaVersion": result["schemaVersion"],
        "scenarioCount": result["scenarioCount"],
        "allScenariosPassed": result["summary"]["allScenariosPassed"],
        "falsePositiveCount": result["summary"]["falsePositiveCount"],
        "falseNegativeCount": result["summary"]["falseNegativeCount"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
