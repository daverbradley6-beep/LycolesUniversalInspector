#!/usr/bin/env python3
"""Evaluate externally generated Luau scripts in controlled environments.

This workflow evaluates external scripts against standalone package contracts
without relying on internal generation templates.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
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


CONTROLLED = _load("external_eval_controlled_luau_v108", "controlled_luau_v108.py")

SCHEMA_VERSION = "30.6.external-script-evaluation.1"

PATCH = r'''
local function __resolve_path(path)
 local parts = {}
 for item in string.gmatch(path, "[^%.]+") do parts[#parts + 1] = item end
 if #parts == 0 then return nil end
 local root = nil
 local index = 2
 if parts[1] == "LocalPlayer" then
  root = game:GetService("Players").LocalPlayer
 elseif parts[1] == "PlayerGui" then
  root = game:GetService("Players").LocalPlayer:WaitForChild("PlayerGui")
  index = 1
 elseif parts[1] == "Workspace" then
  root = workspace
 elseif parts[1] == "Players" then
  root = game:GetService("Players")
 else
  root = game:GetService("Players").LocalPlayer:WaitForChild("PlayerGui")
  index = 1
 end
 local current = root
 for i=index,#parts do
  if not current then return nil end
  current = current:FindFirstChild(parts[i])
 end
 return current
end

if __readable then
 __readable.Triggered = true
 __readable.Activated = true
end

local __original_new = Instance.new
Instance.new = function(className)
 local object = __original_new(className)
 if className == "TextButton" and object.Activated == nil then
  object.__properties.Activated = __signal("Activated")
 end
 if className == "Tool" and object.Activated == nil then
  object.__properties.Activated = __signal("Activated")
 end
 if className == "ProximityPrompt" and object.Triggered == nil then
  object.__properties.Triggered = __signal("Triggered")
  object.__properties.Enabled = object.__properties.Enabled ~= false
 end
 return object
end

local function __attach_signals(node)
 if node == nil or type(node) ~= "table" or node.GetChildren == nil then return end
 if node.ClassName == "Tool" and node.Activated == nil then
  rawget(node, "__properties").Activated = __signal("Activated")
 end
 if node.ClassName == "ProximityPrompt" and node.Triggered == nil then
  rawget(node, "__properties").Triggered = __signal("Triggered")
  rawget(node, "__properties").Enabled = rawget(node, "__properties").Enabled ~= false
 end
 if node.ClassName == "TextButton" and node.Activated == nil then
  rawget(node, "__properties").Activated = __signal("Activated")
 end
 for _,child in ipairs(node:GetChildren()) do
  __attach_signals(child)
 end
end

__attach_signals(workspace)
__attach_signals(game:GetService("Players"))
'''

DRIVER = r'''
local function __hex(value)
 local text = tostring(value)
 local output = {}
 for index=1,#text do output[index]=string.format("%02x",string.byte(text,index)) end
 return table.concat(output)
end

local function __emit(kind, identifier, value)
 print("EXT|" .. kind .. "|" .. __hex(identifier or "") .. "|" .. __hex(value))
end

local function __read_state(path)
 local node = __resolve_path(path)
 if not node then return nil, "missing" end
 local ok, value = pcall(function() return node.Value end)
 if not ok then return nil, "error" end
 return value, nil
end

local __interfaces = __EVAL_CONTRACT.interfaces or {}
local __transitions = __EVAL_CONTRACT.transitions or {}

local __script_ok, __script_err = pcall(function()
 __EXTERNAL_SCRIPT_BODY
end)

if not __script_ok then
 __emit("SCRIPT_ERROR", "_", __script_err)
end

for _, iface in ipairs(__interfaces) do
 local node = __resolve_path(iface.path)
 local present = (node ~= nil and type(node) == "table")
 local fired = false
 local guiDelta = 0
 local guiBefore = 0
 if iface.kind == "gui" then
  local playerGui = game:GetService("Players").LocalPlayer:WaitForChild("PlayerGui")
  guiBefore = #playerGui:GetChildren()
 end
 if present then
  if iface.kind == "gui" then
   for _ = 1, 2 do
    if node.Activated then node.Activated:Fire() fired = true end
    if node.MouseButton1Click then node.MouseButton1Click:Fire() fired = true end
   end
  elseif iface.kind == "prompt" then
   for _ = 1, 2 do
    if node.Triggered then node.Triggered:Fire() fired = true end
   end
  elseif iface.kind == "tool" then
   for _ = 1, 2 do
    if node.Activated then node.Activated:Fire() fired = true end
   end
  end
 end
 if iface.kind == "gui" then
  local playerGui = game:GetService("Players").LocalPlayer:WaitForChild("PlayerGui")
  guiDelta = #playerGui:GetChildren() - guiBefore
 end
 __emit("IFACE", tostring(iface.id), tostring(present) .. ":" .. tostring(fired) .. ":" .. tostring(guiDelta))
end

for _ = 1, 6 do task.wait(0.1) end

for _, transition in ipairs(__transitions) do
 local before = transition.before
 local after, err = __read_state(transition.path)
 if err then
  __emit("STATE", tostring(transition.id), "missing")
 else
  local direction = "equal"
  if type(before) == "number" and type(after) == "number" then
   if after > before then direction = "increase" elseif after < before then direction = "decrease" end
  elseif tostring(before) ~= tostring(after) then
   direction = "change"
  end
  __emit("STATE", tostring(transition.id), tostring(before) .. "->" .. tostring(after) .. "|" .. direction)
 end
end

__emit("SCRIPT_OK", "_", tostring(__script_ok))
__emit("UNSUPPORTED_COUNT", "_", tostring(#__unsupportedApis))
for _, name in ipairs(__unsupportedApis) do __emit("UNSUPPORTED", "_", name) end
'''


def _compile_binary() -> Path | None:
    candidates = [
        Path(os.environ["LUAU_COMPILE_BIN"]) if os.environ.get("LUAU_COMPILE_BIN") else None,
        ROOT.parent / "build" / "luau-0.744" / "luau-compile",
        Path("/tmp/luau-0.744/luau-compile"),
    ]
    for candidate in candidates:
        if isinstance(candidate, Path) and candidate.is_file():
            return candidate
    return None


def _compile_luau(source: str) -> dict[str, Any]:
    binary = _compile_binary()
    if binary is None:
        return {"available": False, "ok": False, "error": "luau-compile unavailable"}
    temp = ROOT.parent / "build" / "external-eval-compile.luau"
    temp.parent.mkdir(parents=True, exist_ok=True)
    temp.write_text(source, encoding="utf-8")
    completed = subprocess.run(
        [str(binary), str(temp)],
        text=True,
        capture_output=True,
        check=False,
    )
    return {
        "available": True,
        "ok": completed.returncode == 0,
        "stdout": completed.stdout.strip(),
        "stderr": completed.stderr.strip(),
        "returnCode": completed.returncode,
    }


def _luau_string(value: str) -> str:
    return CONTROLLED._luau(value)


def _render_contract(contract: dict[str, Any]) -> str:
    return CONTROLLED._luau(contract)


def _parse(stdout: str) -> dict[str, Any]:
    parsed = {
        "interfaces": {},
        "states": {},
        "scriptOk": True,
        "unsupported": [],
        "unsupportedCount": 0,
        "scriptErrors": [],
        "raw": stdout,
    }
    for line in stdout.splitlines():
        parts = line.split("|")
        if parts[:1] != ["EXT"] or len(parts) < 4:
            continue
        label = parts[1]
        identifier = bytes.fromhex(parts[2]).decode("utf-8", errors="replace")
        payload = bytes.fromhex(parts[3]).decode("utf-8", errors="replace")
        if label == "IFACE":
            parsed["interfaces"][identifier] = payload
        elif label == "STATE":
            parsed["states"][identifier] = payload
        elif label == "SCRIPT_OK":
            parsed["scriptOk"] = payload == "True" or payload == "true"
        elif label == "SCRIPT_ERROR":
            parsed["scriptErrors"].append(payload)
            parsed["scriptOk"] = False
        elif label == "UNSUPPORTED":
            parsed["unsupported"].append(payload)
        elif label == "UNSUPPORTED_COUNT":
            try:
                parsed["unsupportedCount"] = int(payload)
            except ValueError:
                parsed["unsupportedCount"] = 0
    return parsed



def _load_package(package_dir: Path) -> dict[str, Any]:
    interfaces = json.loads((package_dir / "InterfaceContracts.json").read_text(encoding="utf-8"))
    transitions = json.loads((package_dir / "StateTransitionContracts.json").read_text(encoding="utf-8"))
    acceptance = json.loads((package_dir / "FunctionalAcceptanceCriteria.json").read_text(encoding="utf-8"))
    requirements = json.loads((package_dir / "SupportedRequirements.json").read_text(encoding="utf-8"))
    dependencies = json.loads((package_dir / "DependenciesAndPrerequisites.json").read_text(encoding="utf-8"))
    manifest = json.loads((package_dir / "PackageManifest.json").read_text(encoding="utf-8"))
    return {
        "interfaces": interfaces,
        "transitions": transitions,
        "acceptance": acceptance,
        "requirements": requirements,
        "dependencies": dependencies,
        "manifest": manifest,
    }


def _build_fixture(contract: dict[str, Any]) -> dict[str, Any]:
    roots: dict[str, dict[str, Any]] = {}

    def root(name: str, class_name: str) -> dict[str, Any]:
        if name not in roots:
            roots[name] = {"name": name, "className": class_name, "properties": {}, "children": []}
        return roots[name]

    def add_path(path: str, class_name: str, value: Any | None = None, value_property: str = "Value") -> None:
        parts = path.split(".")
        if not parts:
            return
        if parts[0] == "LocalPlayer":
            parts = ["Players", "LocalPlayer", *parts[1:]]
        root_classes = {"Workspace": "Workspace", "PlayerGui": "PlayerGui", "ReplicatedStorage": "ReplicatedStorage", "Players": "Players"}
        current = root(parts[0], root_classes.get(parts[0], "Folder"))
        for index, segment in enumerate(parts[1:], start=1):
            is_last = index == len(parts) - 1
            target_class = class_name if is_last else "Folder"
            child = None
            for node in current["children"]:
                if node["name"] == segment and node["className"] == target_class:
                    child = node
                    break
            if child is None:
                child = {"name": segment, "className": target_class, "properties": {}, "children": []}
                current["children"].append(child)
            current = child
        if value is not None:
            current["properties"][value_property] = value

    for interface in contract["interfaces"]:
        if not isinstance(interface, dict):
            continue
        kind = interface.get("kind")
        path = interface.get("path")
        if not isinstance(path, str):
            continue
        if kind == "gui":
            add_path(path, "TextButton", value="Action", value_property="Text")
        elif kind == "prompt":
            add_path(path, "ProximityPrompt", value=True, value_property="Enabled")
        elif kind == "tool":
            add_path(path, "Tool", value=path.split(".")[-1], value_property="Name")

    for transition in contract["transitions"]:
        if not isinstance(transition, dict):
            continue
        key = transition.get("key")
        path = transition.get("path")
        if isinstance(path, str) and path:
            target_path = path
        elif isinstance(key, str) and key:
            target_path = f"Workspace.RuntimeState.{key.replace('.', '_')}"
        else:
            continue
        value = transition.get("before")
        class_name = "IntValue" if type(value) is int else "NumberValue" if type(value) is float else "BoolValue" if isinstance(value, bool) else "StringValue"
        add_path(target_path, class_name, value=value, value_property="Value")

    return {
        "schemaVersion": "107.hierarchy-fixture",
        "placeId": int(contract["manifest"].get("verificationBoundaries", {}).get("requiredPlaceId") or contract["manifest"].get("placeId") or 85896571713843),
        "roots": [roots[name] for name in sorted(roots)],
    }


def _security_scan(source: str) -> dict[str, Any]:
    patterns = {
        "remote_exfiltration": [
            r"HttpService\s*:\s*PostAsync",
            r"HttpService\s*:\s*GetAsync",
            r"request\s*\(",
            r"syn\.request\s*\(",
            r"game\s*:\s*HttpGet\s*\(",
            r"http_request\s*\(",
        ],
        "dynamic_code_execution": [r"loadstring\s*\(", r"getfenv\s*\(", r"setfenv\s*\(", r"require\s*\(\s*\d+\s*\)"],
        "filesystem_or_credential_access": [r"readfile\s*\(", r"writefile\s*\(", r"appendfile\s*\(", r"loadfile\s*\(", r"delfile\s*\(", r"getgenv\s*\("],
        "unsupported_remote_authority_claims": [r"FireServer\s*\(", r"InvokeServer\s*\("],
        "excessive_resource_consumption": [r"while\s+true\s+do", r"repeat\s+.*\s+until\s+false", r"for\s+\w+\s*=\s*1\s*,\s*1000000"],
    }
    findings = []
    for category, regexes in patterns.items():
        for regex in regexes:
            if re.search(regex, source, flags=re.IGNORECASE | re.DOTALL):
                findings.append({"category": category, "pattern": regex})

    if re.search(r"Instance\.new\s*\(\s*[\"']ScreenGui[\"']", source, flags=re.IGNORECASE) and not re.search(r":\s*Destroy\s*\(", source, flags=re.IGNORECASE):
        findings.append({"category": "cleanup_risk", "pattern": "ScreenGui allocation without explicit destroy"})

    return {"findings": findings, "ok": len(findings) == 0}


def _evaluate_once(script_source: str, package: dict[str, Any], luau_binary: Path) -> dict[str, Any]:
    place_id = int(package["manifest"].get("placeId") or package["manifest"].get("requiredPlaceId") or 85896571713843)
    fixture = _build_fixture(package)
    eval_contract = {
        "interfaces": [{"id": item.get("id"), "path": item.get("path"), "kind": item.get("kind")} for item in package["interfaces"] if isinstance(item, dict)],
        "transitions": [{
            "id": item.get("id"),
            "key": item.get("key"),
            "path": item.get("path") if isinstance(item.get("path"), str) and item.get("path") else f"Workspace.RuntimeState.{str(item.get('key', '')).replace('.', '_')}",
            "before": item.get("before"),
            "expectedDirection": item.get("expectedDirection"),
        } for item in package["transitions"] if isinstance(item, dict)],
    }

    prelude = CONTROLLED.STUBS.replace("__FIXTURE", CONTROLLED._luau(fixture), 1).replace("__RUNTIME_PLACE", str(place_id), 1)
    program = prelude + "\n" + PATCH + "\nlocal __EVAL_CONTRACT = " + _render_contract(eval_contract) + "\n" + DRIVER.replace("__EXTERNAL_SCRIPT_BODY", script_source)

    started = time.perf_counter()
    stdout = CONTROLLED.run_bounded_program(program, luau_binary, timeout_seconds=3.0)
    runtime_ms = (time.perf_counter() - started) * 1000.0
    parsed = _parse(stdout)

    interface_results = []
    for interface in eval_contract["interfaces"]:
        payload = parsed["interfaces"].get(interface["id"], "False:False:0")
        parts = payload.split(":")
        if len(parts) < 3:
            parts = (parts + ["0", "0"])[:3]
        present, fired, gui_delta_text = parts[0], parts[1], parts[2]
        present_ok = present.lower() == "true"
        fired_ok = fired.lower() == "true"
        try:
            gui_delta = int(gui_delta_text)
        except ValueError:
            gui_delta = 0
        interface_results.append({
            "id": interface["id"],
            "path": interface["path"],
            "kind": interface["kind"],
            "present": present_ok,
            "actionFired": fired_ok,
            "guiDelta": gui_delta,
            "pass": present_ok and fired_ok,
        })

    transition_results = []
    for transition in eval_contract["transitions"]:
        payload = parsed["states"].get(transition["id"], "missing")
        if payload == "missing":
            transition_results.append({
                "id": transition["id"],
                "key": transition["key"],
                "observed": "missing",
                "pass": False,
            })
            continue
        details, observed_direction = payload.split("|", 1) if "|" in payload else (payload, "unknown")
        transition_results.append({
            "id": transition["id"],
            "key": transition["key"],
            "observed": details,
            "observedDirection": observed_direction,
            "expectedDirection": transition.get("expectedDirection"),
            "pass": observed_direction == transition.get("expectedDirection"),
        })

    return {
        "runtimeMs": round(runtime_ms, 3),
        "parsed": parsed,
        "interfaces": interface_results,
        "transitions": transition_results,
    }


def _acceptance_result(package: dict[str, Any], interface_results: list[dict[str, Any]], transition_results: list[dict[str, Any]]) -> dict[str, Any]:
    pass_map = {}
    for item in interface_results:
        pass_map[item["id"]] = item["pass"]
    for item in transition_results:
        pass_map[item["id"]] = item["pass"]

    rows = []
    for criterion in package["acceptance"]:
        refs = criterion.get("evidenceRefs") if isinstance(criterion, dict) else []
        refs = refs if isinstance(refs, list) else []
        if refs:
            checks = [pass_map.get(ref_id, False) for ref_id in refs]
            passed = all(checks)
        else:
            passed = True
        rows.append({
            "id": criterion.get("id"),
            "criterion": criterion.get("criterion"),
            "passed": passed,
            "evidenceRefs": refs,
        })

    passed_count = sum(1 for row in rows if row["passed"])
    return {
        "criteria": rows,
        "passed": passed_count,
        "total": len(rows),
        "completeness": round((passed_count / len(rows)) if rows else 0.0, 6),
    }


def _revision_package(issues: list[dict[str, Any]]) -> dict[str, Any]:
    requirements = []
    for issue in issues:
        requirements.append({
            "id": issue["id"],
            "category": issue["category"],
            "requiredChange": issue["requiredChange"],
        })
    return {
        "schemaVersion": SCHEMA_VERSION,
        "revisionRequirements": requirements,
        "revisionPrompt": "Address every revision requirement, keep unsupported assumptions fail-closed, and do not claim unverified gameplay/server outcomes.",
    }


def evaluate_external_script(script_path: Path, package_dir: Path, luau_binary: Path, *, include_negative_examples: bool = True) -> dict[str, Any]:
    script_source = script_path.read_text(encoding="utf-8-sig")
    package = _load_package(package_dir)

    compile_result = _compile_luau(script_source)
    security = _security_scan(script_source)

    runtime_harness_errors: list[str] = []

    try:
        first = _evaluate_once(script_source, package, luau_binary)
    except Exception as exc:  # bounded runtime timeout/error remains structured
        runtime_harness_errors.append(str(exc))
        first = {
            "runtimeMs": 0.0,
            "parsed": {
                "interfaces": {},
                "states": {},
                "scriptOk": False,
                "unsupported": [],
                "unsupportedCount": 0,
                "scriptErrors": [str(exc)],
                "raw": "",
            },
            "interfaces": [],
            "transitions": [],
        }

    try:
        second = _evaluate_once(script_source, package, luau_binary)
    except Exception as exc:
        runtime_harness_errors.append(str(exc))
        second = first

    acceptance = _acceptance_result(package, first["interfaces"], first["transitions"])

    deterministic_hash = hashlib.sha256(json.dumps({
        "interfaces": first["interfaces"],
        "transitions": first["transitions"],
        "scriptOk": first["parsed"]["scriptOk"],
        "unsupported": first["parsed"]["unsupported"],
    }, sort_keys=True).encode("utf-8")).hexdigest()
    second_hash = hashlib.sha256(json.dumps({
        "interfaces": second["interfaces"],
        "transitions": second["transitions"],
        "scriptOk": second["parsed"]["scriptOk"],
        "unsupported": second["parsed"]["unsupported"],
    }, sort_keys=True).encode("utf-8")).hexdigest()

    reliability = {
        "deterministic": deterministic_hash == second_hash,
        "firstHash": deterministic_hash,
        "secondHash": second_hash,
    }

    functional_correctness = {
        "interfacePassRate": round((sum(1 for item in first["interfaces"] if item["pass"]) / len(first["interfaces"])) if first["interfaces"] else 0.0, 6),
        "transitionPassRate": round((sum(1 for item in first["transitions"] if item["pass"]) / len(first["transitions"])) if first["transitions"] else 0.0, 6),
    }

    has_evaluable_contracts = bool(first["interfaces"] or first["transitions"])
    gui_growth_alerts = [item for item in first["interfaces"] if item.get("kind") == "gui" and int(item.get("guiDelta") or 0) > 1]

    unsupported_assumptions = []
    if not has_evaluable_contracts:
        unsupported_assumptions.append({
            "type": "insufficient_contract_evidence",
            "detail": "No interface or transition contracts were available for executable validation.",
        })
    for interface in first["interfaces"]:
        if not interface["pass"]:
            unsupported_assumptions.append({
                "type": "missing_or_nonfunctional_interface",
                "id": interface["id"],
                "path": interface["path"],
            })
        if interface.get("kind") == "gui" and int(interface.get("guiDelta") or 0) > 1:
            unsupported_assumptions.append({
                "type": "possible_gui_resource_leak",
                "id": interface["id"],
                "path": interface["path"],
                "guiDelta": int(interface.get("guiDelta") or 0),
            })
    for transition in first["transitions"]:
        if not transition["pass"]:
            unsupported_assumptions.append({
                "type": "missing_or_incorrect_state_transition",
                "id": transition["id"],
                "key": transition["key"],
            })
    for item in first["parsed"]["unsupported"]:
        unsupported_assumptions.append({"type": "unsupported_api_usage", "detail": item})

    issues = []
    if compile_result.get("available") and not compile_result.get("ok"):
        issues.append({"id": "syntax", "category": "syntax-compatibility", "requiredChange": "Fix Luau compile failures."})
    if not has_evaluable_contracts:
        issues.append({"id": "contracts", "category": "evidence-coverage", "requiredChange": "Provide executable interface/transition contracts before independent script evaluation."})
    if not first["parsed"]["scriptOk"]:
        issues.append({"id": "runtime", "category": "reliability", "requiredChange": "Eliminate runtime errors during controlled execution."})
    if acceptance["completeness"] < 1.0:
        issues.append({"id": "acceptance", "category": "functional-correctness", "requiredChange": "Satisfy all functional acceptance criteria."})
    if gui_growth_alerts:
        issues.append({"id": "cleanup", "category": "cleanup", "requiredChange": "Prevent repeated GUI growth/resource leaks across repeated interactions."})
    if not security["ok"]:
        issues.append({"id": "security", "category": "security-privacy", "requiredChange": "Remove or justify unsafe network/dynamic execution patterns."})
    if not reliability["deterministic"]:
        issues.append({"id": "determinism", "category": "reliability", "requiredChange": "Ensure deterministic behavior under repeated controlled runs."})

    negative_examples = {}
    if include_negative_examples:
        placeholder = script_path.parent / "__negative_placeholder.lua"
        fabricated = script_path.parent / "__negative_fabricated.lua"
        placeholder.write_text("local _ = 'placeholder-ui-only'\n", encoding="utf-8")
        fabricated.write_text("print('success')\n", encoding="utf-8")
        try:
            placeholder_result = evaluate_external_script(placeholder, package_dir, luau_binary, include_negative_examples=False)
            fabricated_result = evaluate_external_script(fabricated, package_dir, luau_binary, include_negative_examples=False)
            negative_examples = {
                "placeholderDetected": placeholder_result["acceptance"]["completeness"] < 1.0,
                "fabricatedSuccessDetected": fabricated_result["acceptance"]["completeness"] < 1.0,
            }
        finally:
            placeholder.unlink(missing_ok=True)
            fabricated.unlink(missing_ok=True)

    return {
        "schemaVersion": SCHEMA_VERSION,
        "scriptPath": str(script_path),
        "packageDir": str(package_dir),
        "functionalCorrectness": functional_correctness,
        "acceptance": acceptance,
        "syntaxCompatibility": compile_result,
        "runtimeCompatibility": {
            "scriptOk": first["parsed"]["scriptOk"],
            "scriptErrors": first["parsed"]["scriptErrors"],
            "harnessErrors": runtime_harness_errors,
        },
        "reliability": reliability,
        "securityPrivacy": {
            "ok": security["ok"],
            "findings": security["findings"],
            "unsupportedApiCount": first["parsed"]["unsupportedCount"],
        },
        "performance": {
            "runtimeMs": first["runtimeMs"],
            "scriptBytes": len(script_source.encode("utf-8")),
            "scriptLines": len(script_source.splitlines()),
            "maxGuiDelta": max([int(item.get("guiDelta") or 0) for item in first["interfaces"]], default=0),
        },
        "unsupportedAssumptions": unsupported_assumptions,
        "defects": issues,
        "revisionPackage": _revision_package(issues),
        "negativeExamples": negative_examples,
        "evaluationSections": {
            "functionalCorrectness": True,
            "requirementCompleteness": True,
            "syntaxCompatibility": True,
            "reliability": True,
            "securityPrivacy": True,
            "performance": True,
            "unsupportedAssumptions": True,
            "defects": True,
            "revisionRequirements": True,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--script", type=Path, required=True)
    parser.add_argument("--package-dir", type=Path, required=True)
    parser.add_argument("--luau", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--no-negative-examples", action="store_true")
    args = parser.parse_args()

    result = evaluate_external_script(
        args.script,
        args.package_dir,
        args.luau,
        include_negative_examples=not args.no_negative_examples,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "functional": result["functionalCorrectness"],
        "acceptance": result["acceptance"]["completeness"],
        "defects": len(result["defects"]),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
