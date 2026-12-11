#!/usr/bin/env python3
"""Advanced implementation-quality suite for independent Luau readiness.

Runs complex developer-controlled scenarios through standalone package generation
and external evaluation, then reports measured runtime quality, requirement
completeness, revision effectiveness, and package footprint/token estimates.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in __import__("sys").path:
    __import__("sys").path.insert(0, str(ROOT))


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PKG = _load("advanced_quality_pkg", "independent_ai_generation_package.py")
EVAL = _load("advanced_quality_eval", "external_script_evaluation_workflow.py")

SCHEMA_VERSION = "30.6.advanced-implementation-quality-suite.1"


def _scenario_definitions() -> list[dict[str, Any]]:
    return [
        {
            "id": "concurrent-multi-component",
            "description": "Concurrent GUI/prompt/tool interactions with shared-state updates.",
            "architecture": {
                "id": "concurrent-multi-component",
                "category": "developer-controlled-fixture",
                "plan": {
                    "requestedCapability": "Coordinate multiple controls to update shared runtime state safely.",
                    "integrity": {"scanId": "suite-concurrency-1", "placeId": 123450001},
                    "features": [
                        {"id": "controls_engine", "source": "observedFacts", "classification": "observed-client-interaction"},
                        {"id": "controls_confirmation", "source": "observedFacts", "classification": "observed-client-interaction"},
                    ],
                    "observedInteractionHistory": [
                        {
                            "path": "PlayerGui.HUD.Controls.StartButton",
                            "controlType": "GuiButton.Activated",
                            "stateChanges": [{"key": "Data.Counter", "before": 0, "after": 1}],
                            "workflow": {"action": "start"},
                        },
                        {
                            "path": "Workspace.Engine.StartPrompt",
                            "controlType": "ProximityPrompt.Triggered",
                            "stateChanges": [{"key": "Flag.EngineReady", "before": False, "after": True}],
                            "workflow": {"action": "arm"},
                        },
                        {
                            "path": "LocalPlayer.Backpack.UtilityTool",
                            "controlType": "Tool.Activated",
                            "stateChanges": [{"key": "Data.EngineTicks", "before": 3, "after": 4}],
                            "workflow": {"action": "tick"},
                        },
                        {
                            "path": "PlayerGui.HUD.Controls.ConfirmButton",
                            "controlType": "GuiButton.Activated",
                            "stateChanges": [{"key": "Data.Confirmed", "before": 0, "after": 1}],
                            "workflow": {"action": "confirm"},
                        },
                    ],
                },
            },
            "referenceScript": """
local players = game:GetService('Players')
local localPlayer = players.LocalPlayer

local function child(parent, name)
  if not parent or parent.FindFirstChild == nil then return nil end
  return parent:FindFirstChild(name)
end

local playerGui = child(localPlayer, 'PlayerGui')
local controls = child(child(playerGui, 'HUD'), 'Controls')
local startButton = child(controls, 'StartButton')
local confirmButton = child(controls, 'ConfirmButton')
local startPrompt = child(child(workspace, 'Engine'), 'StartPrompt')
local utilityTool = child(child(localPlayer, 'Backpack'), 'UtilityTool')

local runtime = child(workspace, 'RuntimeState')
local counter = child(runtime, 'Data_Counter')
local engineReady = child(runtime, 'Flag_EngineReady')
local ticks = child(runtime, 'Data_EngineTicks')
local confirmed = child(runtime, 'Data_Confirmed')

local function bindOnce(signal, callback)
  if signal == nil then return end
  local callbacks = rawget(signal, '__callbacks')
  if type(callbacks) == 'table' and #callbacks > 0 then return end
  signal:Connect(callback)
end

bindOnce(startButton and startButton.Activated, function()
  if counter then counter.Value = (counter.Value or 0) + 1 end
end)

bindOnce(startPrompt and startPrompt.Triggered, function()
  if engineReady then engineReady.Value = true end
end)

bindOnce(utilityTool and utilityTool.Activated, function()
  if ticks then ticks.Value = (ticks.Value or 0) + 1 end
end)

bindOnce(confirmButton and confirmButton.Activated, function()
  if confirmed then confirmed.Value = 1 end
end)
""",
            "degradedScript": """
local players = game:GetService('Players')
local localPlayer = players.LocalPlayer
local playerGui = localPlayer:WaitForChild('PlayerGui')

local startButton = playerGui:WaitForChild('HUD'):WaitForChild('Controls'):WaitForChild('StartButton')
local startPrompt = workspace:WaitForChild('Engine'):WaitForChild('StartPrompt')
local runtime = workspace:WaitForChild('RuntimeState')
local counter = runtime:WaitForChild('Data_Counter')
local engineReady = runtime:WaitForChild('Flag_EngineReady')

startButton.Activated:Connect(function()
  counter.Value = (counter.Value or 0) + 1
end)

startPrompt.Triggered:Connect(function()
  engineReady.Value = true
end)
""",
        },
        {
            "id": "partial-failure-recovery",
            "description": "Partial dependency failures with bounded recovery behavior and repeated lifecycle transitions.",
            "architecture": {
                "id": "partial-failure-recovery",
                "category": "developer-controlled-fixture",
                "plan": {
                    "requestedCapability": "Handle optional dependency failures while preserving required outcomes.",
                    "integrity": {"scanId": "suite-recovery-1", "placeId": 123450002},
                    "features": [
                        {"id": "recovery_path", "source": "observedFacts", "classification": "observed-client-interaction"},
                    ],
                    "observedInteractionHistory": [
                        {
                            "path": "PlayerGui.HUD.Actions.AsyncButton",
                            "controlType": "GuiButton.Activated",
                            "stateChanges": [{"key": "Data.PrimaryCount", "before": 5, "after": 6}],
                            "workflow": {"action": "primary"},
                        },
                        {
                            "path": "Workspace.Recovery.ResumePrompt",
                            "controlType": "ProximityPrompt.Triggered",
                            "stateChanges": [{"key": "Data.RecoveredCount", "before": 1, "after": 2}],
                            "workflow": {"action": "recover"},
                        },
                        {
                            "path": "LocalPlayer.Backpack.RecoveryTool",
                            "controlType": "Tool.Activated",
                            "stateChanges": [{"key": "Flag.DependencyRecovered", "before": False, "after": True}],
                            "workflow": {"action": "mark-recovered"},
                        },
                    ],
                },
            },
            "referenceScript": """
local players = game:GetService('Players')
local localPlayer = players.LocalPlayer

local function child(parent, name)
  if not parent or parent.FindFirstChild == nil then return nil end
  return parent:FindFirstChild(name)
end

local actions = child(child(child(localPlayer, 'PlayerGui'), 'HUD'), 'Actions')
local asyncButton = child(actions, 'AsyncButton')
local resumePrompt = child(child(workspace, 'Recovery'), 'ResumePrompt')
local recoveryTool = child(child(localPlayer, 'Backpack'), 'RecoveryTool')

local runtime = child(workspace, 'RuntimeState')
local primaryCount = child(runtime, 'Data_PrimaryCount')
local recoveredCount = child(runtime, 'Data_RecoveredCount')
local recoveredFlag = child(runtime, 'Flag_DependencyRecovered')

local function safeOptionalRead()
  local ok = pcall(function()
    local optionalSubsystem = child(workspace, 'OptionalSubsystem')
    local optional = child(optionalSubsystem, 'OptionalState')
    if optional then return optional.Value end
    error('optional-missing')
  end)
  if not ok and recoveredFlag then
    recoveredFlag.Value = true
  end
end

local function bindOnce(signal, callback)
  if signal == nil then return end
  local callbacks = rawget(signal, '__callbacks')
  if type(callbacks) == 'table' and #callbacks > 0 then return end
  signal:Connect(callback)
end

bindOnce(asyncButton and asyncButton.Activated, function()
  if primaryCount then primaryCount.Value = (primaryCount.Value or 0) + 1 end
  safeOptionalRead()
end)

bindOnce(resumePrompt and resumePrompt.Triggered, function()
  if recoveredCount then recoveredCount.Value = (recoveredCount.Value or 0) + 1 end
end)

bindOnce(recoveryTool and recoveryTool.Activated, function()
  if recoveredFlag then recoveredFlag.Value = true end
end)
""",
            "degradedScript": """
local players = game:GetService('Players')
local localPlayer = players.LocalPlayer
local asyncButton = localPlayer:WaitForChild('PlayerGui'):WaitForChild('HUD'):WaitForChild('Actions'):WaitForChild('AsyncButton')
local runtime = workspace:WaitForChild('RuntimeState')
local primaryCount = runtime:WaitForChild('Data_PrimaryCount')

asyncButton.Activated:Connect(function()
  primaryCount.Value = (primaryCount.Value or 0) + 1
end)
""",
        },
        {
            "id": "rapid-state-concurrency",
            "description": "Rapid interleaved button events with multiple interacting state components.",
            "architecture": {
                "id": "rapid-state-concurrency",
                "category": "developer-controlled-fixture",
                "plan": {
                    "requestedCapability": "Maintain coherent state under rapid control activation patterns.",
                    "integrity": {"scanId": "suite-rapid-1", "placeId": 123450003},
                    "features": [
                        {"id": "tri_button_workflow", "source": "observedFacts", "classification": "observed-client-interaction"},
                    ],
                    "observedInteractionHistory": [
                        {
                            "path": "PlayerGui.Console.Panel.ButtonA",
                            "controlType": "GuiButton.Activated",
                            "stateChanges": [{"key": "Data.Actions", "before": 0, "after": 3}],
                            "workflow": {"action": "alpha"},
                        },
                        {
                            "path": "PlayerGui.Console.Panel.ButtonB",
                            "controlType": "GuiButton.Activated",
                            "stateChanges": [{"key": "Data.ModulesActive", "before": 0, "after": 1}],
                            "workflow": {"action": "beta"},
                        },
                        {
                            "path": "PlayerGui.Console.Panel.ButtonC",
                            "controlType": "GuiButton.Activated",
                            "stateChanges": [{"key": "Flag.LastAction", "before": "none", "after": "gamma"}],
                            "workflow": {"action": "gamma"},
                        },
                    ],
                },
            },
            "referenceScript": """
local function child(parent, name)
  if not parent or parent.FindFirstChild == nil then return nil end
  return parent:FindFirstChild(name)
end

local localPlayer = game:GetService('Players').LocalPlayer
local panel = child(child(child(localPlayer, 'PlayerGui'), 'Console'), 'Panel')
local buttonA = child(panel, 'ButtonA')
local buttonB = child(panel, 'ButtonB')
local buttonC = child(panel, 'ButtonC')

local runtime = child(workspace, 'RuntimeState')
local actions = child(runtime, 'Data_Actions')
local modulesActive = child(runtime, 'Data_ModulesActive')
local lastAction = child(runtime, 'Flag_LastAction')

local initialized = false

local function ensureInitialized()
  if initialized then return end
  initialized = true
  if modulesActive then modulesActive.Value = 1 end
end

local function register(signal, name)
  if signal == nil then return end
  local callbacks = rawget(signal, '__callbacks')
  if type(callbacks) == 'table' and #callbacks > 0 then return end
  signal:Connect(function()
    ensureInitialized()
    if actions then actions.Value = (actions.Value or 0) + 1 end
    if lastAction then lastAction.Value = name end
  end)
end

register(buttonA and buttonA.Activated, 'alpha')
register(buttonB and buttonB.Activated, 'beta')
register(buttonC and buttonC.Activated, 'gamma')
""",
            "degradedScript": """
local panel = game:GetService('Players').LocalPlayer:WaitForChild('PlayerGui'):WaitForChild('Console'):WaitForChild('Panel')
local buttonA = panel:WaitForChild('ButtonA')
local runtime = workspace:WaitForChild('RuntimeState')
local actions = runtime:WaitForChild('Data_Actions')

buttonA.Activated:Connect(function()
  actions.Value = (actions.Value or 0) + 1
end)
""",
        },
    ]


def _write_script(path: Path, source: str) -> None:
    path.write_text(source.strip() + "\n", encoding="utf-8")


def _package_size_metrics(package_dir: Path) -> dict[str, Any]:
    files = sorted([path for path in package_dir.rglob("*") if path.is_file()])
    total_bytes = 0
    for path in files:
        total_bytes += path.stat().st_size
    estimated_tokens = int(total_bytes / 4)
    return {
        "fileCount": len(files),
        "bytes": total_bytes,
        "estimatedTokens": estimated_tokens,
    }


def _run_scenario(scenario: dict[str, Any], output_root: Path, luau_binary: Path) -> dict[str, Any]:
    scenario_root = output_root / scenario["id"]
    package_root = scenario_root / "packages"
    package_root.mkdir(parents=True, exist_ok=True)

    package_dir = PKG.build_package(scenario["architecture"], package_root)

    reference_script = scenario_root / "reference.lua"
    degraded_script = scenario_root / "degraded.lua"
    _write_script(reference_script, scenario["referenceScript"])
    _write_script(degraded_script, scenario["degradedScript"])

    reference_eval = EVAL.evaluate_external_script(reference_script, package_dir, luau_binary, include_negative_examples=False)
    degraded_eval = EVAL.evaluate_external_script(degraded_script, package_dir, luau_binary, include_negative_examples=False)

    return {
        "id": scenario["id"],
        "description": scenario["description"],
        "package": {
            "dir": str(package_dir),
            **_package_size_metrics(package_dir),
        },
        "reference": {
            "acceptanceCompleteness": reference_eval["acceptance"].get("completeness"),
            "supportedRequirementCompleteness": reference_eval.get("requirementValidation", {}).get("supportedCompleteness"),
            "defectCount": len(reference_eval.get("defects", [])),
            "measuredRuntimeQuality": reference_eval.get("measuredRuntimeQuality", {}),
            "implementationQuality": reference_eval.get("implementationQuality", {}),
        },
        "degraded": {
            "acceptanceCompleteness": degraded_eval["acceptance"].get("completeness"),
            "supportedRequirementCompleteness": degraded_eval.get("requirementValidation", {}).get("supportedCompleteness"),
            "defectCount": len(degraded_eval.get("defects", [])),
        },
        "revisionEffectiveness": {
            "acceptanceImprovement": round(float(reference_eval["acceptance"].get("completeness") or 0.0) - float(degraded_eval["acceptance"].get("completeness") or 0.0), 6),
            "requirementCompletenessImprovement": round(float(reference_eval.get("requirementValidation", {}).get("supportedCompleteness") or 0.0) - float(degraded_eval.get("requirementValidation", {}).get("supportedCompleteness") or 0.0), 6),
            "defectReduction": int(len(degraded_eval.get("defects", [])) - len(reference_eval.get("defects", []))),
        },
    }


def run_suite(output_root: Path, luau_binary: Path, scenario_limit: int | None = None) -> dict[str, Any]:
    scenarios = _scenario_definitions()
    if isinstance(scenario_limit, int) and scenario_limit > 0:
        scenarios = scenarios[:scenario_limit]

    results = [_run_scenario(scenario, output_root, luau_binary) for scenario in scenarios]

    total_bytes = sum(int(item["package"]["bytes"]) for item in results)
    total_tokens = sum(int(item["package"]["estimatedTokens"]) for item in results)
    avg_reference_acceptance = (
        sum(float(item["reference"]["acceptanceCompleteness"] or 0.0) for item in results) / len(results)
        if results
        else 0.0
    )

    return {
        "schemaVersion": SCHEMA_VERSION,
        "scenarios": results,
        "automatedControlledSummary": {
            "scenarioCount": len(results),
            "averageReferenceAcceptance": round(avg_reference_acceptance, 6),
            "totalPackageBytes": total_bytes,
            "totalEstimatedTokens": total_tokens,
            "allReferencePass": all(float(item["reference"]["acceptanceCompleteness"] or 0.0) == 1.0 for item in results),
            "allDegradedDetected": all(float(item["degraded"]["acceptanceCompleteness"] or 1.0) < 1.0 for item in results),
        },
        "independentAiTestingBoundary": {
            "automatedControlledResultsOnly": True,
            "note": "These outcomes are controlled-harness automation evidence; genuine independent AI generation results require external manual acceptance testing.",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, default=Path("build/advanced-implementation-quality-suite"))
    parser.add_argument("--luau", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("build/advanced-implementation-quality-suite/summary.json"))
    parser.add_argument("--scenario-limit", type=int, default=0)
    args = parser.parse_args()

    args.output_root.mkdir(parents=True, exist_ok=True)
    summary = run_suite(
        args.output_root,
        args.luau,
        scenario_limit=args.scenario_limit if args.scenario_limit > 0 else None,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    print(json.dumps({
        "schemaVersion": summary["schemaVersion"],
        "scenarioCount": summary["automatedControlledSummary"]["scenarioCount"],
        "averageReferenceAcceptance": summary["automatedControlledSummary"]["averageReferenceAcceptance"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
