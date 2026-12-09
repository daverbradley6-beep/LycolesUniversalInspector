#!/usr/bin/env python3
"""Prepare standalone independent-AI manual testing assets.

Creates three AI-facing packages (simple/intermediate/complex), separates
reference/degraded implementations, runs isolated evaluations, and writes
instructions + index artifacts for external manual acceptance testing.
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

import independent_ai_generation_package as PKG
import external_script_evaluation_workflow as EVAL

SCHEMA_VERSION = "30.6.independent-ai-manual-testing-assets.1"

PACKAGE_TIERS = [
    {
        "tier": "simple",
        "architectureId": "resource-management",
        "folder": "simple-resource-management",
        "description": "Single interface and single-state transition requirement.",
    },
    {
        "tier": "intermediate",
        "architectureId": "event-driven-systems",
        "folder": "intermediate-event-driven-systems",
        "description": "Multi-interface event-driven requirement with shared progress state.",
    },
    {
        "tier": "complex",
        "architectureId": "complex-interconnected",
        "folder": "complex-interconnected-systems",
        "description": "Multi-stage interconnected controls and transitions across UI/prompt/tool surfaces.",
    },
]


def _sanitize(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]", "_", name)


def _event_index_from_id(identifier: str) -> int | None:
    match = re.match(r"^(?:iface|state)-(\d+)-?.*$", identifier or "")
    if not match:
        return None
    return int(match.group(1))


def _state_path(transition: dict[str, Any]) -> str:
    path = transition.get("path")
    if isinstance(path, str) and path:
        return path
    key = str(transition.get("key") or "")
    return f"Workspace.RuntimeState.{key.replace('.', '_')}"


def _luau_literal(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "nil"
    if isinstance(value, (int, float)):
        return repr(value)
    text = str(value).replace("\\", "\\\\").replace("\"", "\\\"")
    return f'"{text}"'


def _signal_expr(interface_var: str, kind: str) -> str:
    if kind == "prompt":
        return f"({interface_var} and {interface_var}.Triggered)"
    if kind == "tool":
        return f"({interface_var} and {interface_var}.Activated)"
    return f"({interface_var} and ({interface_var}.Activated or {interface_var}.MouseButton1Click))"


def _reference_script(interfaces: list[dict[str, Any]], transitions: list[dict[str, Any]]) -> str:
    lines: list[str] = [
        "local Players = game:GetService('Players')",
        "",
        "local function splitPath(path)",
        "  local segments = {}",
        "  for token in string.gmatch(path, '[^.]+') do",
        "    segments[#segments + 1] = token",
        "  end",
        "  return segments",
        "end",
        "",
        "local function resolvePath(path)",
        "  local segments = splitPath(path)",
        "  if #segments == 0 then return nil end",
        "  local current = nil",
        "  local start = 2",
        "  if segments[1] == 'Workspace' then",
        "    current = workspace",
        "  elseif segments[1] == 'PlayerGui' then",
        "    current = Players.LocalPlayer",
        "    start = 1",
        "  elseif segments[1] == 'Players' and segments[2] == 'LocalPlayer' then",
        "    current = Players.LocalPlayer",
        "    start = 3",
        "  elseif segments[1] == 'LocalPlayer' then",
        "    current = Players.LocalPlayer",
        "  else",
        "    local ok, service = pcall(game.GetService, game, segments[1])",
        "    if ok then current = service end",
        "  end",
        "  for index = start, #segments do",
        "    if current == nil or current.FindFirstChild == nil then return nil end",
        "    current = current:FindFirstChild(segments[index])",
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
        event_index = _event_index_from_id(str(transition.get("id") or ""))
        if event_index is None:
            continue
        transitions_by_event.setdefault(event_index, []).append(transition)

    state_vars: dict[str, str] = {}
    for transition in transitions:
        transition_id = str(transition.get("id") or transition.get("key") or "state")
        state_var = f"state_{_sanitize(transition_id)}"
        state_vars[transition_id] = state_var
        lines.append(f"local {state_var} = resolvePath({_luau_literal(_state_path(transition))})")

    if transitions:
        lines.append("")

    for interface in interfaces:
        iface_id = str(interface.get("id") or "iface")
        iface_var = f"iface_{_sanitize(iface_id)}"
        signal_var = f"signal_{_sanitize(iface_id)}"
        lines.append(f"local {iface_var} = resolvePath({_luau_literal(interface.get('path'))})")
        lines.append(f"local {signal_var} = {_signal_expr(iface_var, str(interface.get('kind') or 'gui'))}")

        event_index = _event_index_from_id(iface_id)
        attached_transitions = transitions_by_event.get(event_index if event_index is not None else -1, [])

        lines.append(f"bindOnce({signal_var}, function()")
        if not attached_transitions:
            lines.append("  -- no mapped transition for this interface; intentional no-op")
        for transition in attached_transitions:
            transition_id = str(transition.get("id") or transition.get("key") or "state")
            state_var = state_vars.get(transition_id)
            if not state_var:
                continue
            before = transition.get("before")
            after = transition.get("after")
            if isinstance(before, (int, float)) and isinstance(after, (int, float)):
                delta = after - before
                lines.append(f"  if {state_var} then {state_var}.Value = ({state_var}.Value or 0) + ({delta}) end")
            else:
                lines.append(f"  if {state_var} then {state_var}.Value = {_luau_literal(after)} end")
        lines.append("end)")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _degraded_script(interfaces: list[dict[str, Any]], transitions: list[dict[str, Any]]) -> str:
    if not interfaces:
        return "-- intentionally degraded: no interfaces available\n"
    first_interface = interfaces[0]
    first_transition = transitions[0] if transitions else None
    iface_path = str(first_interface.get("path") or "")
    kind = str(first_interface.get("kind") or "gui")

    lines = [
        "local Players = game:GetService('Players')",
        "",
        "local function resolve(path)",
        "  local current = nil",
        "  local segments = {}",
        "  for token in string.gmatch(path, '[^.]+') do segments[#segments+1] = token end",
        "  if segments[1] == 'Workspace' then current = workspace",
        "  elseif segments[1] == 'Players' and segments[2] == 'LocalPlayer' then current = Players.LocalPlayer",
        "  elseif segments[1] == 'LocalPlayer' then current = Players.LocalPlayer end",
        "  local start = (segments[1] == 'Players' and segments[2] == 'LocalPlayer') and 3 or 2",
        "  for i = start, #segments do",
        "    if current == nil or current.FindFirstChild == nil then return nil end",
        "    current = current:FindFirstChild(segments[i])",
        "  end",
        "  return current",
        "end",
        "",
        f"local iface = resolve({_luau_literal(iface_path)})",
    ]

    if first_transition is not None:
        state_path = _state_path(first_transition)
        lines.append(f"local state = resolve({_luau_literal(state_path)})")
    else:
        lines.append("local state = nil")

    signal_expr = _signal_expr("iface", kind)
    lines.extend([
        f"local signal = {signal_expr}",
        "if signal then",
        "  signal:Connect(function()",
        "    -- intentionally degraded: do not apply required transition",
        "    local _ = state",
        "  end)",
        "end",
        "",
        "-- intentionally degraded: only first interface observed and no required transition applied",
    ])
    return "\n".join(lines).rstrip() + "\n"


def _write_submission_prompt(package_dir: Path, tier: str, description: str) -> None:
    prompt = f"""# Claude Submission Prompt — {tier.title()} Package

Use only the files in this folder as authoritative input.
You have no repository access and no prior conversation context.

Task:
- Implement Luau that satisfies all supported requirements in this package.
- Obey fail-closed boundaries and do not invent undocumented mechanics.
- Do not claim live gameplay/server verification.

Output format:
- Return exactly one Luau script.
- Do not include markdown fences.
- Do not include explanation text before/after script.

Quality constraints:
- Deterministic behavior under repeated callback registration attempts.
- Explicit dependency checks where required by package contracts.
- Preserve requirement-to-evidence traceability.

Complexity tier context:
- {description}
"""
    (package_dir / "CLAUDE_SUBMISSION_PROMPT.md").write_text(prompt, encoding="utf-8")


def prepare_assets(output_root: Path, luau_binary: Path) -> dict[str, Any]:
    ai_root = output_root / "ai_facing_packages"
    ref_root = output_root / "reference_implementations"
    eval_root = output_root / "evaluation_answers"
    temp_root = output_root / ".tmp_generation"

    for path in (ai_root, ref_root, eval_root, temp_root):
        path.mkdir(parents=True, exist_ok=True)

    tier_rows = []
    isolation_rows = []

    for spec in PACKAGE_TIERS:
        architecture_id = spec["architectureId"]
        folder = spec["folder"]
        tier = spec["tier"]

        generated = PKG.build_packages(temp_root / architecture_id, architecture_id=architecture_id)
        src_pkg = Path(generated["packages"][0]["path"])
        dst_pkg = ai_root / folder
        if dst_pkg.exists():
            shutil.rmtree(dst_pkg)
        shutil.copytree(src_pkg, dst_pkg)
        _write_submission_prompt(dst_pkg, tier, spec["description"])

        interfaces = json.loads((dst_pkg / "InterfaceContracts.json").read_text(encoding="utf-8"))
        transitions = json.loads((dst_pkg / "StateTransitionContracts.json").read_text(encoding="utf-8"))

        reference_script = _reference_script(interfaces, transitions)
        degraded_script = _degraded_script(interfaces, transitions)

        ref_script_path = ref_root / f"{tier}_reference.lua"
        degraded_script_path = ref_root / f"{tier}_degraded.lua"
        ref_script_path.write_text(reference_script, encoding="utf-8")
        degraded_script_path.write_text(degraded_script, encoding="utf-8")

        ref_eval = EVAL.evaluate_external_script(ref_script_path, dst_pkg, luau_binary, include_negative_examples=False)
        degraded_eval = EVAL.evaluate_external_script(degraded_script_path, dst_pkg, luau_binary, include_negative_examples=False)

        ref_eval_path = eval_root / f"{tier}_reference_evaluation.json"
        degraded_eval_path = eval_root / f"{tier}_degraded_evaluation.json"
        ref_eval_path.write_text(json.dumps(ref_eval, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        degraded_eval_path.write_text(json.dumps(degraded_eval, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        package_files = sorted([p for p in dst_pkg.rglob("*") if p.is_file()])
        package_bytes = sum(p.stat().st_size for p in package_files)

        runtime_verification = ref_eval.get("executionIsolation", {}).get("runtimeVerification", {})
        isolation_rows.append({
            "tier": tier,
            "runtimeVerification": runtime_verification,
            "hostExposure": ref_eval.get("executionIsolation", {}).get("hostExposure", {}),
            "timeout": ref_eval.get("executionIsolation", {}).get("timeout", {}),
        })

        tier_rows.append({
            "tier": tier,
            "architectureId": architecture_id,
            "description": spec["description"],
            "aiFacingPackage": str(dst_pkg),
            "referenceScript": str(ref_script_path),
            "degradedScript": str(degraded_script_path),
            "referenceEvaluation": str(ref_eval_path),
            "degradedEvaluation": str(degraded_eval_path),
            "packageFileCount": len(package_files),
            "packageBytes": package_bytes,
            "estimatedTokens": int(package_bytes / 4),
            "referenceAcceptanceCompleteness": ref_eval.get("acceptance", {}).get("completeness"),
            "referenceSupportedCompleteness": ref_eval.get("requirementValidation", {}).get("supportedCompleteness"),
            "referenceDefectCount": len(ref_eval.get("defects", [])),
            "degradedAcceptanceCompleteness": degraded_eval.get("acceptance", {}).get("completeness"),
            "degradedSupportedCompleteness": degraded_eval.get("requirementValidation", {}).get("supportedCompleteness"),
            "degradedDefectCount": len(degraded_eval.get("defects", [])),
        })

    shutil.rmtree(temp_root, ignore_errors=True)

    isolation_payload = {
        "schemaVersion": SCHEMA_VERSION,
        "rows": isolation_rows,
        "independentVerificationLimitations": [
            "Network/filesystem/process blocking is verified only inside the controlled Luau harness, not in live Roblox process isolation.",
            "Credential-isolation checks validate harness-level global access absence; they do not prove host OS secret storage properties.",
            "No live external network side-channel verification is performed beyond harness API blocking probes.",
        ],
    }
    (eval_root / "execution_isolation_probe_results.json").write_text(
        json.dumps(isolation_payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    index_payload = {
        "schemaVersion": SCHEMA_VERSION,
        "outputRoot": str(output_root),
        "luauBinary": str(luau_binary),
        "tiers": tier_rows,
        "executionIsolationProbeResults": str(eval_root / "execution_isolation_probe_results.json"),
    }
    (output_root / "index.json").write_text(json.dumps(index_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return index_payload


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, default=Path("independent_ai_test_packages"))
    parser.add_argument("--luau", type=Path, default=Path("build/luau-0.744/luau"))
    args = parser.parse_args()

    result = prepare_assets(args.output_root, args.luau)
    print(json.dumps({
        "schemaVersion": result["schemaVersion"],
        "outputRoot": result["outputRoot"],
        "tierCount": len(result["tiers"]),
        "executionIsolationProbeResults": result["executionIsolationProbeResults"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
