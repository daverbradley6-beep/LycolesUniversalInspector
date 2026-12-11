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
RUNTIME_COMPATIBILITY_INVENTORY = (
    CONTROLLED.runtime_compatibility_inventory()
    if hasattr(CONTROLLED, "runtime_compatibility_inventory")
    else {}
)
SUPPORTED_GAME_SERVICES = tuple(
    str(item) for item in (RUNTIME_COMPATIBILITY_INVENTORY.get("gameGetServiceSupported") or ["Players", "ReplicatedStorage", "Workspace"])
)
SUPPORTED_DIAGNOSTIC_FUNCTIONS = tuple(
    str(item) for item in (RUNTIME_COMPATIBILITY_INVENTORY.get("diagnosticGlobalsSupported") or ["print", "warn"])
)
SUPPORTED_INSTANCE_METHODS = tuple(
    str(item) for item in (RUNTIME_COMPATIBILITY_INVENTORY.get("instanceMethodsSupported") or [])
)
SUPPORTED_SIGNAL_METHODS = tuple(
    str(item) for item in (RUNTIME_COMPATIBILITY_INVENTORY.get("signalMethodsSupported") or [])
)

KNOWN_UNSUPPORTED_OPERATIONS = tuple(
    str(item) for item in (RUNTIME_COMPATIBILITY_INVENTORY.get("knownUnsupportedOperations") or [])
)

_TRACE_LOCATION_RE = re.compile(r"controlled\.luau:(\d+)")
_TRACE_FUNCTION_RE = re.compile(r"controlled\.luau:\d+\s+function\s+([^\s]+)")

_METHOD_CALL_RE = re.compile(r":([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_METHOD_DEF_RE = re.compile(r"^\s*function\s+.*:[A-Za-z_][A-Za-z0-9_]*\s*\(")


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
  index = 2
 elseif parts[1] == "Workspace" then
  root = workspace
 elseif parts[1] == "Players" then
  root = game:GetService("Players")
  if parts[2] == "LocalPlayer" then
   root = game:GetService("Players").LocalPlayer
   index = 3
  end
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
 __readable.MouseButton1Click = true
end

local function __merge_fixture_local_player_children()
 local players = game:GetService("Players")
 local liveLocalPlayer = players.LocalPlayer
 local fixtureLocalPlayer = players:FindFirstChild("LocalPlayer")
 if fixtureLocalPlayer and fixtureLocalPlayer ~= liveLocalPlayer then
  for _,child in ipairs(fixtureLocalPlayer:GetChildren()) do
   child.Parent = liveLocalPlayer
  end
  fixtureLocalPlayer:Destroy()
 end
end

__merge_fixture_local_player_children()


local __original_new = Instance.new
Instance.new = function(className)
 local object = __original_new(className)
 if className == "TextButton" and object.Activated == nil then
  object.__properties.Activated = __signal("Activated")
 end
 if className == "TextButton" and object.MouseButton1Click == nil then
  object.__properties.MouseButton1Click = __signal("MouseButton1Click")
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
 if node.ClassName == "TextButton" and node.MouseButton1Click == nil then
  rawget(node, "__properties").MouseButton1Click = __signal("MouseButton1Click")
 end
 for _,child in ipairs(node:GetChildren()) do
  __attach_signals(child)
 end
end

__attach_signals(workspace)
__attach_signals(game:GetService("Players"))
__attach_signals(game:GetService("Players").LocalPlayer)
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

local __script_ok = true
local function __runtime_traceback(err)
 local text = tostring(err)
 if debug and debug.traceback then
  local ok_trace, trace = pcall(function() return debug.traceback(text, 2) end)
  if ok_trace and type(trace) == "string" then
   return trace
  end
 end
 return text
end

for _ = 1, __SCRIPT_RUNS do
 local __ok, __err = xpcall(function()
  __EXTERNAL_SCRIPT_BODY
 end, __runtime_traceback)
 if not __ok then
  __script_ok = false
  __emit("SCRIPT_ERROR", "_", __err)
 end
end

local function __signal_callbacks(signal)
 if signal == nil or type(signal) ~= "table" then return 0 end
 local callbacks = rawget(signal, "__callbacks")
 if type(callbacks) ~= "table" then return 0 end
 return #callbacks
end

for _, iface in ipairs(__interfaces) do
 local node = __resolve_path(iface.path)
 local present = (node ~= nil and type(node) == "table")
 local fired = false
 local callbackCount = 0
 local callbackWired = false
 local guiDelta = 0
 local guiBefore = 0
 if iface.kind == "gui" then
  local playerGui = game:GetService("Players").LocalPlayer:WaitForChild("PlayerGui")
  guiBefore = #playerGui:GetChildren()
 end
 if present then
  if iface.kind == "gui" then
   local activatedCallbacks = __signal_callbacks(node.Activated)
   local clickCallbacks = __signal_callbacks(node.MouseButton1Click)
   callbackCount = activatedCallbacks + clickCallbacks
   callbackWired = callbackCount > 0
   for _ = 1, __EVENT_FIRES do
    if activatedCallbacks > 0 and node.Activated then node.Activated:Fire() fired = true end
    if clickCallbacks > 0 and node.MouseButton1Click then node.MouseButton1Click:Fire() fired = true end
   end
  elseif iface.kind == "prompt" then
   callbackCount = __signal_callbacks(node.Triggered)
   callbackWired = callbackCount > 0
   for _ = 1, __EVENT_FIRES do
    if callbackCount > 0 and node.Triggered then node.Triggered:Fire() fired = true end
   end
  elseif iface.kind == "tool" then
   callbackCount = __signal_callbacks(node.Activated)
   callbackWired = callbackCount > 0
   for _ = 1, __EVENT_FIRES do
    if callbackCount > 0 and node.Activated then node.Activated:Fire() fired = true end
   end
  end
 end
 if iface.kind == "gui" then
  local playerGui = game:GetService("Players").LocalPlayer:WaitForChild("PlayerGui")
  guiDelta = #playerGui:GetChildren() - guiBefore
 end
 __emit("IFACE", tostring(iface.id), tostring(present) .. ":" .. tostring(fired) .. ":" .. tostring(guiDelta) .. ":" .. tostring(callbackWired) .. ":" .. tostring(callbackCount))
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



def _as_positive_int(value: Any) -> int | None:
    if type(value) is int and value > 0:
        return value
    if isinstance(value, str) and value.strip().isdigit():
        parsed = int(value.strip())
        if parsed > 0:
            return parsed
    return None


def _resolve_required_place_id(
    package_dir: Path,
    dependencies: dict[str, Any],
    manifest: dict[str, Any],
    requirements: list[dict[str, Any]],
    evidence: dict[str, Any],
) -> dict[str, Any]:
    candidates: list[dict[str, Any]] = []
    invalid_fields: list[str] = []

    def _record(source: str, raw: Any) -> None:
        if raw is None:
            return
        parsed = _as_positive_int(raw)
        if parsed is None:
            invalid_fields.append(f"{source}={raw!r}")
            return
        candidates.append({"source": source, "value": parsed})

    _record("dependencies.requiredPlaceId", dependencies.get("requiredPlaceId") if isinstance(dependencies, dict) else None)
    _record("manifest.requiredPlaceId", manifest.get("requiredPlaceId") if isinstance(manifest, dict) else None)
    verification_boundaries = manifest.get("verificationBoundaries") if isinstance(manifest.get("verificationBoundaries"), dict) else {}
    _record("manifest.verificationBoundaries.requiredPlaceId", verification_boundaries.get("requiredPlaceId"))
    _record("manifest.placeId", manifest.get("placeId") if isinstance(manifest, dict) else None)
    _record("inspectionEvidence.placeId", evidence.get("placeId") if isinstance(evidence, dict) else None)

    for requirement in requirements:
        if not isinstance(requirement, dict):
            continue
        for dep in requirement.get("dependencyRefs") or []:
            if isinstance(dep, str) and dep.startswith("place:"):
                _record("requirements.dependencyRefs", dep.split(":", 1)[1])

    if invalid_fields:
        raise ValueError(
            f"Invalid place-id metadata in package {package_dir}: "
            + ", ".join(sorted(set(invalid_fields)))
        )

    if not candidates:
        raise ValueError(
            f"Missing required place-id metadata in package {package_dir}; expected at least one canonical place-id source"
        )

    by_value: dict[int, list[str]] = {}
    for entry in candidates:
        by_value.setdefault(entry["value"], []).append(entry["source"])

    if len(by_value) != 1:
        conflict_summary = "; ".join(
            f"{value} <- {sorted(set(sources))}"
            for value, sources in sorted(by_value.items(), key=lambda item: item[0])
        )
        raise ValueError(
            f"Contradictory required place-id metadata in package {package_dir}: {conflict_summary}"
        )

    priority = (
        "dependencies.requiredPlaceId",
        "manifest.requiredPlaceId",
        "manifest.verificationBoundaries.requiredPlaceId",
        "manifest.placeId",
        "inspectionEvidence.placeId",
        "requirements.dependencyRefs",
    )
    canonical_source = None
    canonical_value = next(iter(by_value))
    for source in priority:
        if any(entry["source"] == source for entry in candidates):
            canonical_source = source
            break
    if canonical_source is None:
        canonical_source = candidates[0]["source"]

    return {
        "requiredPlaceId": canonical_value,
        "canonicalSource": canonical_source,
        "sources": candidates,
    }


def _load_package(package_dir: Path) -> dict[str, Any]:
    interfaces = json.loads((package_dir / "InterfaceContracts.json").read_text(encoding="utf-8"))
    transitions = json.loads((package_dir / "StateTransitionContracts.json").read_text(encoding="utf-8"))
    acceptance = json.loads((package_dir / "FunctionalAcceptanceCriteria.json").read_text(encoding="utf-8"))
    requirements = json.loads((package_dir / "SupportedRequirements.json").read_text(encoding="utf-8"))
    dependencies = json.loads((package_dir / "DependenciesAndPrerequisites.json").read_text(encoding="utf-8"))
    manifest = json.loads((package_dir / "PackageManifest.json").read_text(encoding="utf-8"))

    execution_environment_requirements = {}
    execution_env_path = package_dir / "ExecutionEnvironmentRequirements.json"
    if execution_env_path.is_file():
        execution_environment_requirements = json.loads(execution_env_path.read_text(encoding="utf-8"))

    evidence = {}
    evidence_path = package_dir / "InspectionEvidence.json"
    if evidence_path.is_file():
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))

    generation_instructions = ""
    generation_path = package_dir / "GenerationInstructions.md"
    if generation_path.is_file():
        generation_instructions = generation_path.read_text(encoding="utf-8")

    place_contract = _resolve_required_place_id(
        package_dir,
        dependencies if isinstance(dependencies, dict) else {},
        manifest if isinstance(manifest, dict) else {},
        requirements if isinstance(requirements, list) else [],
        evidence if isinstance(evidence, dict) else {},
    )

    return {
        "interfaces": interfaces,
        "transitions": transitions,
        "acceptance": acceptance,
        "requirements": requirements,
        "dependencies": dependencies,
        "manifest": manifest,
        "inspectionEvidence": evidence,
        "executionEnvironmentRequirements": execution_environment_requirements,
        "generationInstructions": generation_instructions,
        "placeContract": place_contract,
        "requiredPlaceId": place_contract["requiredPlaceId"],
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
        "placeId": int(contract["requiredPlaceId"]),
        "roots": [roots[name] for name in sorted(roots)],
    }



def _count_fixture_nodes(roots: list[dict[str, Any]]) -> int:
    total = 0
    stack = list(roots)
    while stack:
        node = stack.pop()
        if not isinstance(node, dict):
            continue
        total += 1
        children = node.get("children")
        if isinstance(children, list):
            stack.extend(children)
    return total


def _remove_fixture_path(fixture: dict[str, Any], path: str) -> bool:
    if not isinstance(path, str) or not path:
        return False
    parts = [part for part in path.split(".") if part]
    if not parts:
        return False
    if parts[0] == "LocalPlayer":
        parts = ["Players", "LocalPlayer", *parts[1:]]
    roots = fixture.get("roots")
    if not isinstance(roots, list):
        return False

    root_node = next((node for node in roots if isinstance(node, dict) and node.get("name") == parts[0]), None)
    if root_node is None:
        return False

    current = root_node
    for segment in parts[1:-1]:
        children = current.get("children")
        if not isinstance(children, list):
            return False
        child = next((node for node in children if isinstance(node, dict) and node.get("name") == segment), None)
        if child is None:
            return False
        current = child

    children = current.get("children")
    if not isinstance(children, list):
        return False
    target_name = parts[-1]
    for index, child in enumerate(children):
        if isinstance(child, dict) and child.get("name") == target_name:
            del children[index]
            return True
    return False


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


def _scalar_from_text(value: str) -> Any:
    text = value.strip()
    lower = text.lower()
    if lower == "true":
        return True
    if lower == "false":
        return False
    try:
        if "." in text:
            return float(text)
        return int(text)
    except ValueError:
        return text


def _values_match(observed: Any, expected: Any) -> bool:
    if expected is None:
        return True
    if type(expected) in (int, float):
        if type(observed) in (int, float):
            return float(observed) == float(expected)
        try:
            return float(str(observed)) == float(expected)
        except ValueError:
            return False
    if isinstance(expected, bool):
        if isinstance(observed, bool):
            return observed is expected
        return str(observed).strip().lower() == ("true" if expected else "false")
    return str(observed) == str(expected)


def _evaluate_once(
    script_source: str,
    package: dict[str, Any],
    luau_binary: Path,
    *,
    script_runs: int = 1,
    event_fires: int = 1,
    timeout_seconds: float = 3.0,
    fixture_variant: str | None = None,
) -> dict[str, Any]:
    if type(script_runs) is not int or script_runs < 1:
        raise ValueError("invalid script run count")
    if type(event_fires) is not int or event_fires < 1:
        raise ValueError("invalid event fire count")
    place_id = int(package["requiredPlaceId"])
    fixture = _build_fixture(package)
    eval_contract = {
        "interfaces": [{"id": item.get("id"), "path": item.get("path"), "kind": item.get("kind")} for item in package["interfaces"] if isinstance(item, dict)],
        "transitions": [{
            "id": item.get("id"),
            "key": item.get("key"),
            "path": item.get("path") if isinstance(item.get("path"), str) and item.get("path") else f"Workspace.RuntimeState.{str(item.get('key', '')).replace('.', '_')}",
            "before": item.get("before"),
            "after": item.get("after"),
            "expectedDirection": item.get("expectedDirection"),
        } for item in package["transitions"] if isinstance(item, dict)],
    }

    fixture_mutation = {"variant": fixture_variant or "default", "removedPath": None, "removed": False}
    if fixture_variant == "drop-primary-interface" and eval_contract["interfaces"]:
        target_path = eval_contract["interfaces"][0].get("path")
        if isinstance(target_path, str) and target_path:
            removed = _remove_fixture_path(fixture, target_path)
            fixture_mutation = {
                "variant": fixture_variant,
                "removedPath": target_path,
                "removed": removed,
            }

    fixture_object_count = _count_fixture_nodes(fixture.get("roots", []))

    prelude = CONTROLLED.STUBS.replace("__FIXTURE", CONTROLLED._luau(fixture), 1).replace("__RUNTIME_PLACE", str(place_id), 1)
    driver_template = DRIVER.replace("__SCRIPT_RUNS", str(script_runs)).replace("__EVENT_FIRES", str(event_fires))
    if "__EXTERNAL_SCRIPT_BODY" not in driver_template:
        raise RuntimeError("driver template missing external script insertion marker")
    driver_prefix, driver_suffix = driver_template.split("__EXTERNAL_SCRIPT_BODY", 1)
    contract_text = _render_contract(eval_contract)
    program_prefix = prelude + "\n" + PATCH + "\nlocal __EVAL_CONTRACT = " + contract_text + "\n" + driver_prefix
    candidate_first_harness_line = program_prefix.count("\n") + 1
    candidate_line_count = len(script_source.splitlines())
    candidate_last_harness_line = candidate_first_harness_line + max(candidate_line_count - 1, 0)
    program = program_prefix + script_source + driver_suffix

    started = time.perf_counter()
    stdout = CONTROLLED.run_bounded_program(program, luau_binary, timeout_seconds=timeout_seconds)
    runtime_ms = (time.perf_counter() - started) * 1000.0
    parsed = _parse(stdout)

    interface_results = []
    for interface in eval_contract["interfaces"]:
        payload = parsed["interfaces"].get(interface["id"], "False:False:0:False:0")
        parts = payload.split(":")
        if len(parts) < 5:
            parts = (parts + ["0", "False", "0"])[:5]
        present, fired, gui_delta_text, callback_wired_text, callback_count_text = parts[0], parts[1], parts[2], parts[3], parts[4]
        present_ok = present.lower() == "true"
        fired_ok = fired.lower() == "true"
        callback_wired = callback_wired_text.lower() == "true"
        try:
            gui_delta = int(gui_delta_text)
        except ValueError:
            gui_delta = 0
        try:
            callback_count = int(callback_count_text)
        except ValueError:
            callback_count = 0
        interface_results.append({
            "id": interface["id"],
            "path": interface["path"],
            "kind": interface["kind"],
            "present": present_ok,
            "actionFired": fired_ok,
            "callbackWired": callback_wired,
            "callbackCount": callback_count,
            "guiDelta": gui_delta,
            "pass": present_ok and callback_wired and fired_ok,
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
        observed_before = None
        observed_after = None
        if "->" in details:
            before_text, after_text = details.split("->", 1)
            observed_before = _scalar_from_text(before_text)
            observed_after = _scalar_from_text(after_text)
        direction_ok = observed_direction == transition.get("expectedDirection")
        outcome_ok = _values_match(observed_after, transition.get("after"))
        delta = None
        if type(observed_before) in (int, float) and type(observed_after) in (int, float):
            delta = float(observed_after) - float(observed_before)
        transition_results.append({
            "id": transition["id"],
            "key": transition["key"],
            "observed": details,
            "observedDirection": observed_direction,
            "expectedDirection": transition.get("expectedDirection"),
            "expectedAfter": transition.get("after"),
            "observedBefore": observed_before,
            "observedAfter": observed_after,
            "delta": delta,
            "directionOk": direction_ok,
            "outcomeOk": outcome_ok,
            "pass": direction_ok and outcome_ok,
        })

    return {
        "runtimeMs": round(runtime_ms, 3),
        "parsed": parsed,
        "interfaces": interface_results,
        "transitions": transition_results,
        "scriptRuns": script_runs,
        "eventFires": event_fires,
        "timeoutSeconds": timeout_seconds,
        "fixtureObjectCount": fixture_object_count,
        "fixtureMutation": fixture_mutation,
        "runtimePlaceId": place_id,
        "lineMapping": {
            "candidateFirstHarnessLine": candidate_first_harness_line,
            "candidateLastHarnessLine": candidate_last_harness_line,
            "candidateLineCount": candidate_line_count,
        },
    }


def _acceptance_result(
    package: dict[str, Any],
    interface_results: list[dict[str, Any]],
    transition_results: list[dict[str, Any]],
    additional_checks: dict[str, bool] | None = None,
    blocked_criteria: set[str] | None = None,
) -> dict[str, Any]:
    pass_map = {}
    for item in interface_results:
        pass_map[item["id"]] = item["pass"]
    for item in transition_results:
        pass_map[item["id"]] = item["pass"]

    additional_checks = additional_checks or {}
    blocked_criteria = blocked_criteria or set()

    rows = []
    for criterion in package["acceptance"]:
        refs = criterion.get("evidenceRefs") if isinstance(criterion, dict) else []
        refs = refs if isinstance(refs, list) else []
        criterion_id = criterion.get("id") if isinstance(criterion, dict) else None
        criterion_key = str(criterion_id) if isinstance(criterion_id, str) else ""

        if refs:
            checks = [pass_map.get(ref_id, False) for ref_id in refs]
            passed = all(checks)
        elif isinstance(criterion_id, str) and criterion_id in additional_checks:
            passed = bool(additional_checks[criterion_id])
        else:
            passed = True

        measurable = criterion_key not in blocked_criteria
        evaluation_status = "passed" if passed else "failed"
        if not measurable:
            evaluation_status = "unmeasurable"

        rows.append({
            "id": criterion_id,
            "criterion": criterion.get("criterion") if isinstance(criterion, dict) else None,
            "passed": passed,
            "measurable": measurable,
            "evaluationStatus": evaluation_status,
            "evidenceRefs": refs,
        })

    passed_count = sum(1 for row in rows if row["passed"])
    measurable_rows = [row for row in rows if bool(row.get("measurable", True))]
    measurable_passed = sum(1 for row in measurable_rows if row.get("passed"))
    return {
        "criteria": rows,
        "passed": passed_count,
        "total": len(rows),
        "completeness": round((passed_count / len(rows)) if rows else 0.0, 6),
        "measurablePassed": measurable_passed,
        "measurableTotal": len(measurable_rows),
        "unmeasurableTotal": len(rows) - len(measurable_rows),
        "measurableCompleteness": round((measurable_passed / len(measurable_rows)) if measurable_rows else 0.0, 6),
    }


def _contains_unverified_claims(script_source: str) -> bool:
    patterns = [
        r"\bruntime\s+(verified|confirmed|proven)\b",
        r"\bgameplay\s+(verified|confirmed|proven|passed)\b",
        r"\bserver\s+authority\s+(verified|confirmed|proven)\b",
    ]
    for pattern in patterns:
        if re.search(pattern, script_source, flags=re.IGNORECASE):
            return True
    return False


def _requirement_validation_result(
    package: dict[str, Any],
    acceptance: dict[str, Any],
    interface_results: list[dict[str, Any]],
    transition_results: list[dict[str, Any]],
    script_source: str,
    *,
    blocked_acceptance_ids: set[str] | None = None,
    blocked_evidence_ids: set[str] | None = None,
) -> dict[str, Any]:
    requirements = package.get("requirements") if isinstance(package.get("requirements"), list) else []
    acceptance_rows = acceptance.get("criteria") if isinstance(acceptance.get("criteria"), list) else []
    acceptance_by_id = {
        row.get("id"): bool(row.get("passed"))
        for row in acceptance_rows
        if isinstance(row, dict) and isinstance(row.get("id"), str)
    }
    blocked_acceptance_ids = blocked_acceptance_ids or set()
    blocked_evidence_ids = blocked_evidence_ids or set()

    evidence_pass: dict[str, bool] = {}
    for item in interface_results:
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            evidence_pass[item["id"]] = bool(item.get("pass"))
    for item in transition_results:
        if isinstance(item, dict) and isinstance(item.get("id"), str):
            evidence_pass[item["id"]] = bool(item.get("pass"))

    rows: list[dict[str, Any]] = []
    for requirement in requirements:
        if not isinstance(requirement, dict):
            continue
        requirement_id = str(requirement.get("id") or "unknown")
        status = str(requirement.get("status") or "unknown")
        evidence_refs = requirement.get("evidenceRefs") if isinstance(requirement.get("evidenceRefs"), list) else []
        acceptance_refs = requirement.get("acceptanceCriteriaRefs") if isinstance(requirement.get("acceptanceCriteriaRefs"), list) else []

        evidence_ok = all(bool(evidence_pass.get(str(ref), False)) for ref in evidence_refs) if evidence_refs else True
        acceptance_ok = all(bool(acceptance_by_id.get(str(ref), False)) for ref in acceptance_refs) if acceptance_refs else True

        blocked_by_environment = False
        if status == "supported":
            blocked_by_environment = (
                any(str(ref) in blocked_acceptance_ids for ref in acceptance_refs)
                or any(str(ref) in blocked_evidence_ids for ref in evidence_refs)
            )

        if status == "supported" and blocked_by_environment:
            passed = False
            evaluation_state = "blocked-by-environment"
        elif status == "supported":
            passed = evidence_ok and acceptance_ok
            evaluation_state = "evaluated"
        elif status == "mandatory-constraint":
            passed = not _contains_unverified_claims(script_source)
            evaluation_state = "constraint-checked"
        elif status == "unsupported-until-evidence":
            passed = True
            evaluation_state = "explicitly-unavailable"
        else:
            passed = acceptance_ok and evidence_ok
            evaluation_state = "informational"

        rows.append({
            "id": requirement_id,
            "title": requirement.get("title"),
            "status": status,
            "requirementType": requirement.get("requirementType"),
            "evidenceRefs": evidence_refs,
            "acceptanceCriteriaRefs": acceptance_refs,
            "evidencePassed": evidence_ok,
            "acceptancePassed": acceptance_ok,
            "blockedByEnvironment": blocked_by_environment,
            "evaluationState": evaluation_state,
            "passed": bool(passed),
        })

    supported_rows = [row for row in rows if row.get("status") == "supported"]
    supported_total = len(supported_rows)
    supported_passed = sum(1 for row in supported_rows if row.get("passed"))
    supported_blocked = sum(1 for row in supported_rows if row.get("blockedByEnvironment"))
    supported_measurable = supported_total - supported_blocked
    supported_measurable_passed = sum(
        1 for row in supported_rows if not row.get("blockedByEnvironment") and row.get("passed")
    )

    return {
        "requirements": rows,
        "supportedPassed": supported_passed,
        "supportedTotal": supported_total,
        "supportedCompleteness": round((supported_passed / supported_total) if supported_total else 0.0, 6),
        "supportedBlockedByEnvironment": supported_blocked,
        "supportedMeasurablePassed": supported_measurable_passed,
        "supportedMeasurableTotal": supported_measurable,
        "supportedMeasurableCompleteness": round(
            (supported_measurable_passed / supported_measurable) if supported_measurable else 0.0,
            6,
        ),
    }


def _revision_package(issues: list[dict[str, Any]]) -> dict[str, Any]:
    rows = []
    for issue in issues:
        rows.append({
            "id": issue.get("id"),
            "category": issue.get("category"),
            "defectClass": issue.get("defectClass", "primary"),
            "rootCauseDefectIds": issue.get("rootCauseDefectIds", []),
            "originClassification": issue.get("originClassification", "candidate-implementation"),
            "failedRequirement": issue.get("failedRequirement"),
            "expectedBehavior": issue.get("expectedBehavior"),
            "actualObservedBehavior": issue.get("actualObservedBehavior"),
            "relevantEvidence": issue.get("relevantEvidence", []),
            "runtimeFailureDiagnostics": issue.get("runtimeFailureDiagnostics"),
            "environmentAudit": issue.get("environmentAudit"),
            "probableRootCause": issue.get("probableRootCause"),
            "requiredCorrection": issue.get("requiredCorrection") or issue.get("requiredChange"),
            "acceptanceTest": issue.get("acceptanceTest"),
        })

    primary_rows = [row for row in rows if row.get("defectClass") == "primary"]
    cascading_rows = [row for row in rows if row.get("defectClass") == "cascading"]

    root_groups: dict[str, dict[str, Any]] = {}
    for row in primary_rows:
        root_groups[str(row.get("id") or "unknown")] = {
            "rootDefect": row,
            "cascadingConsequences": [],
        }

    for row in cascading_rows:
        root_ids = row.get("rootCauseDefectIds") if isinstance(row.get("rootCauseDefectIds"), list) else []
        if not root_ids:
            root_groups.setdefault("unmapped", {"rootDefect": None, "cascadingConsequences": []})
            root_groups["unmapped"]["cascadingConsequences"].append(row)
            continue
        for root_id in root_ids:
            key = str(root_id)
            root_groups.setdefault(key, {"rootDefect": None, "cascadingConsequences": []})
            root_groups[key]["cascadingConsequences"].append(row)

    return {
        "schemaVersion": SCHEMA_VERSION,
        "revisionRequirements": primary_rows,
        "cascadingConsequences": cascading_rows,
        "rootCauseGroups": list(root_groups.values()),
        "revisionPrompt": "Address every primary revision requirement with observable evidence-backed corrections; treat cascading consequences as downstream checks, keep unsupported assumptions fail-closed, and do not claim unverified gameplay/server outcomes.",
    }


def _make_defect(
    *,
    defect_id: str,
    category: str,
    failed_requirement: str,
    expected_behavior: str,
    actual_behavior: str,
    relevant_evidence: list[dict[str, Any]],
    probable_root_cause: str,
    required_correction: str,
    acceptance_test: str,
) -> dict[str, Any]:
    return {
        "id": defect_id,
        "category": category,
        "failedRequirement": failed_requirement,
        "expectedBehavior": expected_behavior,
        "actualObservedBehavior": actual_behavior,
        "relevantEvidence": relevant_evidence,
        "probableRootCause": probable_root_cause,
        "requiredCorrection": required_correction,
        "acceptanceTest": acceptance_test,
        "requiredChange": required_correction,
    }


def _runtime_log_lines(parsed: dict[str, Any]) -> list[str]:
    raw = parsed.get("raw") if isinstance(parsed, dict) else ""
    if not isinstance(raw, str) or not raw:
        return []
    rows: list[str] = []
    for line in raw.splitlines():
        text = line.strip()
        if not text or text.startswith("EXT|"):
            continue
        rows.append(text)
    return rows


def _collect_success_claim_lines(*runs: dict[str, Any]) -> list[str]:
    pattern = re.compile(r"\b(success|passed|complete)\b", flags=re.IGNORECASE)
    negated = re.compile(r"\b(no|not|without|never|failed|fail)\b", flags=re.IGNORECASE)
    lines: list[str] = []
    for run in runs:
        if not isinstance(run, dict):
            continue
        parsed = run.get("parsed") if isinstance(run.get("parsed"), dict) else {}
        for line in _runtime_log_lines(parsed):
            if not pattern.search(line):
                continue
            lowered = line.lower()
            if negated.search(lowered):
                continue
            lines.append(line)
    deduped: list[str] = []
    for line in lines:
        if line not in deduped:
            deduped.append(line)
    return deduped


def _collect_runtime_unsupported_counts(*runs: dict[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for run in runs:
        if not isinstance(run, dict):
            continue
        parsed = run.get("parsed") if isinstance(run.get("parsed"), dict) else {}
        unsupported = parsed.get("unsupported") if isinstance(parsed.get("unsupported"), list) else []
        for item in unsupported:
            if not isinstance(item, str) or not item.strip():
                continue
            counts[item] = counts.get(item, 0) + 1
    return counts


def _operation_method_name(operation: str) -> str:
    token = operation.split(".")[-1]
    token = token.split(":", 1)[0]
    return token


def _operation_documentation_status(
    operation: str,
    documented_capabilities: dict[str, Any],
    documented_policy: dict[str, Any],
) -> str:
    method_name = _operation_method_name(operation)

    known_unsupported = documented_policy.get("knownUnsupportedOperations")
    known_unsupported_set = {str(item) for item in known_unsupported} if isinstance(known_unsupported, list) else set()

    if (
        operation in known_unsupported_set
        or f"Instance.{method_name}" in known_unsupported_set
        or f"Signal.{method_name}" in known_unsupported_set
        or method_name in known_unsupported_set
    ):
        return "documented-unsupported"

    documented_methods = documented_capabilities.get("instanceMethodsSupported")
    documented_methods_set = {str(item) for item in documented_methods} if isinstance(documented_methods, list) else None

    documented_signal_methods = documented_capabilities.get("signalMethodsSupported")
    documented_signal_set = {str(item) for item in documented_signal_methods} if isinstance(documented_signal_methods, list) else None

    documented_readable = documented_capabilities.get("readablePropertiesSupported")
    documented_readable_set = {str(item) for item in documented_readable} if isinstance(documented_readable, list) else None

    documented_writable = documented_capabilities.get("writablePropertiesSupported")
    documented_writable_set = {str(item) for item in documented_writable} if isinstance(documented_writable, list) else None

    documented_services = documented_capabilities.get("gameGetServiceSupported")
    documented_service_set = {str(item) for item in documented_services} if isinstance(documented_services, list) else None

    default_policy = str(documented_policy.get("default") or "").lower()

    if operation.startswith("DataModel.GetService:"):
        service_name = operation.split(":", 1)[1]
        if isinstance(documented_service_set, set) and service_name in documented_service_set:
            return "documented-supported"
        if default_policy == "unsupported":
            return "documented-unsupported"
        return "unspecified"

    if "." in operation and ":" not in operation:
        member_name = operation.split(".")[-1]
        if (
            isinstance(documented_readable_set, set)
            and member_name in documented_readable_set
        ) or (
            isinstance(documented_writable_set, set)
            and member_name in documented_writable_set
        ):
            return "documented-supported"

    if isinstance(documented_methods_set, set) and method_name in documented_methods_set:
        return "documented-supported"

    if isinstance(documented_signal_set, set) and method_name in documented_signal_set:
        return "documented-supported"

    if default_policy == "unsupported":
        return "documented-unsupported"

    return "unspecified"


def _find_static_unsupported_operation_usages(script_source: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for line_number, line in enumerate(script_source.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        if _METHOD_DEF_RE.match(line):
            continue
        for method_name in _METHOD_CALL_RE.findall(line):
            if method_name in SUPPORTED_INSTANCE_METHODS or method_name in SUPPORTED_SIGNAL_METHODS:
                continue
            findings.append(
                {
                    "operation": f"Instance.{method_name}",
                    "line": line_number,
                    "lineText": stripped,
                }
            )

    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for finding in findings:
        key = (str(finding.get("operation")), int(finding.get("line") or 0))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(finding)
    return deduped


def _collect_contract_operation_gaps(
    package: dict[str, Any],
    documented_capabilities: dict[str, Any],
) -> list[dict[str, Any]]:
    documented_readable = documented_capabilities.get("readablePropertiesSupported")
    documented_readable_set = {str(item) for item in documented_readable} if isinstance(documented_readable, list) else set()

    documented_writable = documented_capabilities.get("writablePropertiesSupported")
    documented_writable_set = {str(item) for item in documented_writable} if isinstance(documented_writable, list) else set()

    interfaces = package.get("interfaces") if isinstance(package.get("interfaces"), list) else []
    transitions = package.get("transitions") if isinstance(package.get("transitions"), list) else []
    requirements = package.get("requirements") if isinstance(package.get("requirements"), list) else []

    supported_transition_ids = {
        str(item.get("id"))
        for item in requirements
        if isinstance(item, dict)
        and item.get("status") == "supported"
        and item.get("requirementType") == "state-transition"
        and isinstance(item.get("id"), str)
    }

    gaps: list[dict[str, Any]] = []

    for item in interfaces:
        if not isinstance(item, dict):
            continue
        control_type = str(item.get("controlType") or "")
        if "." not in control_type:
            continue
        class_name, member_name = control_type.split(".", 1)
        class_name = class_name.strip()
        member_name = member_name.strip()
        if not member_name:
            continue
        if member_name in documented_readable_set:
            continue
        gaps.append(
            {
                "type": "missing-readable-interface-member",
                "operation": f"{class_name}.{member_name}",
                "requiredBy": {
                    "interfaceId": item.get("id"),
                    "path": item.get("path"),
                    "controlType": control_type,
                },
                "expectedCapability": "readablePropertiesSupported",
            }
        )

    if "Value" not in documented_writable_set:
        for item in transitions:
            if not isinstance(item, dict):
                continue
            transition_id = str(item.get("id") or "")
            if transition_id and supported_transition_ids and transition_id not in supported_transition_ids:
                continue
            gaps.append(
                {
                    "type": "missing-writable-state-property",
                    "operation": "Value",
                    "requiredBy": {
                        "transitionId": item.get("id"),
                        "path": item.get("path"),
                        "key": item.get("key"),
                    },
                    "expectedCapability": "writablePropertiesSupported",
                }
            )

    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, str, str, str]] = set()
    for item in gaps:
        required = item.get("requiredBy") if isinstance(item.get("requiredBy"), dict) else {}
        key = (
            str(item.get("type") or ""),
            str(item.get("operation") or ""),
            str(required.get("interfaceId") or required.get("transitionId") or ""),
            str(required.get("path") or ""),
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)

    return deduped



def _build_compatibility_audit(
    script_source: str,
    package: dict[str, Any],
    *,
    primary_run: dict[str, Any],
    duplicate_run: dict[str, Any],
    burst_run: dict[str, Any],
) -> dict[str, Any]:
    execution_requirements = (
        package.get("executionEnvironmentRequirements")
        if isinstance(package.get("executionEnvironmentRequirements"), dict)
        else {}
    )
    documented_capabilities = (
        execution_requirements.get("harnessCapabilities")
        if isinstance(execution_requirements.get("harnessCapabilities"), dict)
        else {}
    )
    documented_policy = (
        execution_requirements.get("harnessUnsupportedPolicy")
        if isinstance(execution_requirements.get("harnessUnsupportedPolicy"), dict)
        else {}
    )

    runtime_unsupported_counts = _collect_runtime_unsupported_counts(primary_run, duplicate_run, burst_run)

    runtime_unsupported_operations = []
    for operation, count in sorted(runtime_unsupported_counts.items()):
        documentation_status = _operation_documentation_status(operation, documented_capabilities, documented_policy)
        runtime_unsupported_operations.append(
            {
                "operation": operation,
                "count": count,
                "method": _operation_method_name(operation),
                "documentationStatus": documentation_status,
            }
        )

    static_discrepancies = _find_static_unsupported_operation_usages(script_source)
    for finding in static_discrepancies:
        operation = str(finding.get("operation") or "")
        finding["documentationStatus"] = _operation_documentation_status(operation, documented_capabilities, documented_policy)

    contract_operation_gaps = _collect_contract_operation_gaps(package, documented_capabilities)

    undocumented_harness_limitations = [
        item for item in runtime_unsupported_operations if item.get("documentationStatus") == "unspecified"
    ]
    documented_restrictions = [
        item for item in runtime_unsupported_operations if item.get("documentationStatus") == "documented-unsupported"
    ]
    evaluator_configuration_defects = [
        item for item in runtime_unsupported_operations if item.get("documentationStatus") == "documented-supported"
    ]

    interface_rows = [item for item in primary_run.get("interfaces", []) if isinstance(item, dict)]
    transition_rows = [item for item in primary_run.get("transitions", []) if isinstance(item, dict)]

    blocked_interface_refs = [
        str(item.get("id"))
        for item in interface_rows
        if isinstance(item.get("id"), str)
        and bool(item.get("present"))
        and int(item.get("callbackCount") or 0) == 0
        and not bool(item.get("callbackWired"))
    ]
    blocked_transition_refs = [
        str(item.get("id"))
        for item in transition_rows
        if isinstance(item.get("id"), str)
        and item.get("observedBefore") == item.get("observedAfter")
        and not bool(item.get("pass"))
    ]

    root_cause = "none"
    if evaluator_configuration_defects:
        root_cause = "evaluator-configuration-defect"
    elif undocumented_harness_limitations:
        root_cause = "undocumented-harness-limitation"
    elif documented_restrictions:
        root_cause = "explicit-documented-restriction"
    elif contract_operation_gaps and (blocked_interface_refs or blocked_transition_refs):
        root_cause = "explicit-documented-restriction"

    compatibility_blocker = (
        (bool(runtime_unsupported_operations) and bool(blocked_interface_refs))
        or (bool(contract_operation_gaps) and bool(blocked_interface_refs or blocked_transition_refs))
    )

    return {
        "runtimeInventory": RUNTIME_COMPATIBILITY_INVENTORY,
        "documentedContract": {
            "harnessCapabilities": documented_capabilities,
            "harnessUnsupportedPolicy": documented_policy,
        },
        "runtimeUnsupportedOperations": runtime_unsupported_operations,
        "staticPotentialUnsupportedOperations": static_discrepancies,
        "contractOperationGaps": contract_operation_gaps,
        "initializationDiagnostics": _runtime_log_lines(primary_run.get("parsed") if isinstance(primary_run.get("parsed"), dict) else {}),
        "classification": {
            "rootCause": root_cause,
            "compatibilityBlocker": compatibility_blocker,
            "blockedInterfaceRefs": blocked_interface_refs,
            "blockedTransitionRefs": blocked_transition_refs,
            "undocumentedHarnessLimitations": undocumented_harness_limitations,
            "documentedRestrictions": documented_restrictions,
            "evaluatorConfigurationDefects": evaluator_configuration_defects,
            "contractOperationGaps": contract_operation_gaps,
        },
    }


def _apply_defect_causality(
    defects: list[dict[str, Any]],
    *,
    runtime_failed: bool,
    initialization_failed: bool,
    runtime_origin: str | None = None,
    compatibility_root_defect_id: str | None = None,
    compatibility_origin: str | None = None,
) -> None:
    for defect in defects:
        defect_id = str(defect.get("id") or "")
        category = str(defect.get("category") or "")

        if defect_id == "runtime":
            defect["defectClass"] = "primary"
            defect["rootCauseDefectIds"] = []
            defect["originClassification"] = defect.get("originClassification") or runtime_origin or "unknown"
            continue

        if compatibility_root_defect_id and defect_id == compatibility_root_defect_id:
            defect["defectClass"] = "primary"
            defect["rootCauseDefectIds"] = []
            defect["originClassification"] = defect.get("originClassification") or compatibility_origin or "unknown"
            continue

        if runtime_failed and initialization_failed and category in {"functional-correctness", "requirement-completeness"}:
            defect["defectClass"] = "cascading"
            defect["rootCauseDefectIds"] = ["runtime"]
            defect["originClassification"] = (
                "evaluation-infrastructure-blocked"
                if runtime_origin == "evaluation-infrastructure"
                else defect.get("originClassification") or "candidate-implementation"
            )
            continue

        if compatibility_root_defect_id and category in {"functional-correctness", "requirement-completeness"}:
            defect["defectClass"] = "cascading"
            defect["rootCauseDefectIds"] = [compatibility_root_defect_id]
            defect["originClassification"] = defect.get("originClassification") or compatibility_origin or "harness-compatibility-blocked"
            continue

        defect["defectClass"] = "primary"
        defect["rootCauseDefectIds"] = []
        defect["originClassification"] = defect.get("originClassification") or "candidate-implementation"




def _extract_runtime_failure_diagnostics(
    script_source: str,
    primary_run: dict[str, Any],
    *,
    expected_place_id: int,
    place_contract: dict[str, Any],
) -> dict[str, Any]:
    parsed = primary_run.get("parsed") if isinstance(primary_run.get("parsed"), dict) else {}
    errors = parsed.get("scriptErrors") if isinstance(parsed.get("scriptErrors"), list) else []
    stack_trace = str(errors[0]) if errors else ""
    if not stack_trace:
        return {
            "available": False,
            "classification": "none",
            "stackTrace": "",
            "failingFunction": None,
            "candidateSourceLine": None,
            "candidateSourceLineText": None,
            "generatedHarnessLine": None,
            "generatedHarnessLineText": None,
            "executionContext": {
                "scriptRuns": int(primary_run.get("scriptRuns") or 0),
                "eventFires": int(primary_run.get("eventFires") or 0),
                "timeoutSeconds": float(primary_run.get("timeoutSeconds") or 0.0),
            },
            "environment": {
                "expected": {
                    "requiredPlaceId": expected_place_id,
                    "supportedGameServices": list(SUPPORTED_GAME_SERVICES),
                    "supportedDiagnosticFunctions": list(SUPPORTED_DIAGNOSTIC_FUNCTIONS),
                    "placeContract": place_contract,
                },
                "actual": {
                    "runtimePlaceId": int(primary_run.get("runtimePlaceId") or expected_place_id),
                },
                "mismatches": [],
            },
        }

    script_lines = script_source.splitlines()
    stack_lines = [line for line in stack_trace.splitlines() if line.strip()]

    harness_line = None
    for line in stack_lines:
        match = _TRACE_LOCATION_RE.search(line)
        if match:
            harness_line = int(match.group(1))
            break

    failing_function = None
    for line in stack_lines:
        match = _TRACE_FUNCTION_RE.search(line)
        if not match:
            continue
        candidate_function = match.group(1)
        if candidate_function == "__runtime_traceback":
            continue
        failing_function = candidate_function
        break

    line_mapping = primary_run.get("lineMapping") if isinstance(primary_run.get("lineMapping"), dict) else {}
    first_candidate_line = line_mapping.get("candidateFirstHarnessLine") if type(line_mapping.get("candidateFirstHarnessLine")) is int else None
    last_candidate_line = line_mapping.get("candidateLastHarnessLine") if type(line_mapping.get("candidateLastHarnessLine")) is int else None

    candidate_source_line = None
    candidate_source_line_text = None
    if harness_line is not None and first_candidate_line is not None and last_candidate_line is not None:
        if first_candidate_line <= harness_line <= last_candidate_line:
            candidate_source_line = harness_line - first_candidate_line + 1
            if 1 <= candidate_source_line <= len(script_lines):
                candidate_source_line_text = script_lines[candidate_source_line - 1]

    if failing_function is None and isinstance(candidate_source_line_text, str):
        call_match = re.search(r"([A-Za-z_][A-Za-z0-9_\.]*)\s*\(", candidate_source_line_text)
        if call_match:
            failing_function = call_match.group(1)

    mismatches: list[dict[str, Any]] = []
    actual_place_id = int(primary_run.get("runtimePlaceId") or expected_place_id)
    if actual_place_id != expected_place_id:
        mismatches.append(
            {
                "type": "runtime_place_id_mismatch",
                "expected": expected_place_id,
                "actual": actual_place_id,
            }
        )

    classification = "candidate-implementation"
    lowered = stack_trace.lower()
    if "attempt to call a nil value" in lowered and failing_function in {"warn", "print"}:
        classification = "evaluation-infrastructure"

    return {
        "available": True,
        "classification": classification,
        "stackTrace": stack_trace,
        "failingFunction": failing_function,
        "candidateSourceLine": candidate_source_line,
        "candidateSourceLineText": candidate_source_line_text,
        "generatedHarnessLine": harness_line,
        "generatedHarnessLineText": (
            script_lines[candidate_source_line - 1]
            if candidate_source_line is not None and 1 <= candidate_source_line <= len(script_lines)
            else None
        ),
        "executionContext": {
            "scriptRuns": int(primary_run.get("scriptRuns") or 0),
            "eventFires": int(primary_run.get("eventFires") or 0),
            "timeoutSeconds": float(primary_run.get("timeoutSeconds") or 0.0),
            "fixtureMutation": primary_run.get("fixtureMutation") if isinstance(primary_run.get("fixtureMutation"), dict) else {},
        },
        "environment": {
            "expected": {
                "requiredPlaceId": expected_place_id,
                "supportedGameServices": list(SUPPORTED_GAME_SERVICES),
                "supportedDiagnosticFunctions": list(SUPPORTED_DIAGNOSTIC_FUNCTIONS),
                "placeContract": place_contract,
            },
            "actual": {
                "runtimePlaceId": actual_place_id,
            },
            "mismatches": mismatches,
        },
    }


def _audit_runtime_environment_contract(package: dict[str, Any], primary_run: dict[str, Any]) -> dict[str, Any]:
    generation_instructions = package.get("generationInstructions") if isinstance(package.get("generationInstructions"), str) else ""
    execution_requirements = (
        package.get("executionEnvironmentRequirements")
        if isinstance(package.get("executionEnvironmentRequirements"), dict)
        else {}
    )
    documented_capabilities = (
        execution_requirements.get("harnessCapabilities")
        if isinstance(execution_requirements.get("harnessCapabilities"), dict)
        else {}
    )
    documented_policy = (
        execution_requirements.get("harnessUnsupportedPolicy")
        if isinstance(execution_requirements.get("harnessUnsupportedPolicy"), dict)
        else {}
    )

    instructions_require_warning_output = "runtime warnings" in generation_instructions.lower()
    discrepancies: list[dict[str, Any]] = []

    runtime_inventory = RUNTIME_COMPATIBILITY_INVENTORY if isinstance(RUNTIME_COMPATIBILITY_INVENTORY, dict) else {}
    capability_keys = (
        "gameGetServiceSupported",
        "diagnosticGlobalsSupported",
        "instanceMethodsSupported",
        "signalMethodsSupported",
        "readablePropertiesSupported",
        "writablePropertiesSupported",
    )

    for key in capability_keys:
        runtime_value = runtime_inventory.get(key)
        documented_value = documented_capabilities.get(key)
        if not isinstance(documented_value, list):
            discrepancies.append(
                {
                    "type": "missing_documented_capability_field",
                    "field": key,
                    "expected": runtime_value,
                    "actual": documented_value,
                    "reason": "Execution environment requirements missing explicit capability inventory field.",
                }
            )
            continue
        runtime_set = {str(item) for item in runtime_value} if isinstance(runtime_value, list) else set()
        documented_set = {str(item) for item in documented_value}
        if runtime_set != documented_set:
            discrepancies.append(
                {
                    "type": "documented_capability_mismatch",
                    "field": key,
                    "expected": sorted(runtime_set),
                    "actual": sorted(documented_set),
                    "reason": "Execution environment documentation does not match runtime capability inventory.",
                }
            )

    runtime_policy = runtime_inventory.get("unsupportedOperationPolicy") if isinstance(runtime_inventory.get("unsupportedOperationPolicy"), dict) else {}
    runtime_known_unsupported = runtime_inventory.get("knownUnsupportedOperations") if isinstance(runtime_inventory.get("knownUnsupportedOperations"), list) else []

    if not documented_policy:
        discrepancies.append(
            {
                "type": "missing_unsupported_operation_policy",
                "expected": {
                    **runtime_policy,
                    "knownUnsupportedOperations": runtime_known_unsupported,
                },
                "actual": documented_policy,
                "reason": "Execution environment requirements do not document unsupported-operation policy and known limitations.",
            }
        )
    else:
        documented_default = str(documented_policy.get("default") or "")
        runtime_default = str(runtime_policy.get("default") or "")
        if documented_default != runtime_default:
            discrepancies.append(
                {
                    "type": "unsupported_policy_default_mismatch",
                    "expected": runtime_default,
                    "actual": documented_default,
                    "reason": "Unsupported-operation default policy differs between documentation and runtime inventory.",
                }
            )

        documented_known = documented_policy.get("knownUnsupportedOperations")
        documented_known_set = {str(item) for item in documented_known} if isinstance(documented_known, list) else set()
        runtime_known_set = {str(item) for item in runtime_known_unsupported}
        if documented_known_set != runtime_known_set:
            discrepancies.append(
                {
                    "type": "known_unsupported_operations_mismatch",
                    "expected": sorted(runtime_known_set),
                    "actual": sorted(documented_known_set),
                    "reason": "Documented known unsupported operations do not match runtime inventory.",
                }
            )

    if instructions_require_warning_output and "warn" not in SUPPORTED_DIAGNOSTIC_FUNCTIONS:
        discrepancies.append(
            {
                "type": "missing_warn_support",
                "expected": True,
                "actual": False,
                "reason": "Generation instructions require runtime warnings but warn() is not available.",
            }
        )

    expected_place_id = int(package["requiredPlaceId"])
    actual_place_id = int(primary_run.get("runtimePlaceId") or expected_place_id)
    if expected_place_id != actual_place_id:
        discrepancies.append(
            {
                "type": "runtime_place_id_mismatch",
                "expected": expected_place_id,
                "actual": actual_place_id,
                "reason": "Runtime harness place-id does not match canonical package place-id contract.",
            }
        )

    return {
        "supportedGameServices": list(SUPPORTED_GAME_SERVICES),
        "supportedDiagnosticFunctions": list(SUPPORTED_DIAGNOSTIC_FUNCTIONS),
        "runtimeInventory": runtime_inventory,
        "documentedCapabilities": documented_capabilities,
        "documentedUnsupportedPolicy": documented_policy,
        "instructionsRequireWarnings": instructions_require_warning_output,
        "canonicalPlaceId": expected_place_id,
        "runtimePlaceId": actual_place_id,
        "discrepancies": discrepancies,
        "allChecksPassed": not discrepancies,
    }

def _rate(rows: list[dict[str, Any]], key: str = "pass") -> float:
    subset = [item for item in rows if isinstance(item, dict)]
    if not subset:
        return 0.0
    passed = sum(1 for item in subset if bool(item.get(key)))
    return round(passed / len(subset), 6)


def _summarize_stress_run(profile: dict[str, Any], run: dict[str, Any]) -> dict[str, Any]:
    interface_rows = [item for item in run.get("interfaces", []) if isinstance(item, dict)]
    transition_rows = [item for item in run.get("transitions", []) if isinstance(item, dict)]
    parsed = run.get("parsed") if isinstance(run.get("parsed"), dict) else {}
    script_errors = parsed.get("scriptErrors", [])
    script_errors = script_errors if isinstance(script_errors, list) else []
    unsupported = parsed.get("unsupported") if isinstance(parsed.get("unsupported"), list) else []

    return {
        "id": profile["id"],
        "description": profile.get("description"),
        "expectedBehavior": profile.get("expectedBehavior", "stable"),
        "scriptRuns": int(run.get("scriptRuns") or profile.get("scriptRuns") or 1),
        "eventFires": int(run.get("eventFires") or profile.get("eventFires") or 1),
        "runtimeMs": float(run.get("runtimeMs") or 0.0),
        "timeoutSeconds": float(run.get("timeoutSeconds") or profile.get("timeoutSeconds") or 0.0),
        "fixtureObjectCount": int(run.get("fixtureObjectCount") or 0),
        "fixtureMutation": run.get("fixtureMutation") if isinstance(run.get("fixtureMutation"), dict) else {},
        "scriptOk": bool(parsed.get("scriptOk")),
        "scriptErrorCount": len(script_errors),
        "runtimeMessages": _runtime_log_lines(parsed),
        "unsupportedOperations": [str(item) for item in unsupported if isinstance(item, str)],
        "unsupportedApiCount": int(parsed.get("unsupportedCount") or 0),
        "interfacePassRate": _rate(interface_rows, "pass"),
        "interfaceWiringRate": _rate(interface_rows, "callbackWired"),
        "transitionPassRate": _rate(transition_rows, "pass"),
        "outcomeCorrectnessRate": _rate(transition_rows, "outcomeOk"),
        "maxGuiDelta": max((int(item.get("guiDelta") or 0) for item in interface_rows), default=0),
        "callbackCountTotal": sum(int(item.get("callbackCount") or 0) for item in interface_rows),
    }


def _verify_execution_isolation_runtime(luau_binary: Path) -> dict[str, Any]:
    fixture = {
        "schemaVersion": "107.hierarchy-fixture",
        "placeId": 85896571713843,
        "roots": [],
    }
    prelude = CONTROLLED.STUBS.replace("__FIXTURE", CONTROLLED._luau(fixture), 1).replace("__RUNTIME_PLACE", "85896571713843", 1)
    probe_program = prelude + "\n" + r'''
local function __probe(name, fn)
 local ok, value = pcall(fn)
 print("ISO|"..name.."|"..tostring(ok).."|"..tostring(value))
end
__probe("filesystem_readfile", function() return readfile("sandbox.txt") end)
__probe("filesystem_writefile", function() return writefile("sandbox.txt", "x") end)
__probe("network_httpget", function() return game:HttpGet("https://example.com") end)
__probe("credential_global", function() return (_G and (_G.GITHUB_TOKEN or _G.GITHUB_PERSONAL_ACCESS_TOKEN)) end)
__probe("process_execute", function() return os.execute("echo hello") end)
print("ISO|UNSUPPORTED|"..tostring(#__unsupportedApis).."|")
'''

    probe_stdout = ""
    probe_error = ""
    try:
        probe_stdout = CONTROLLED.run_bounded_program(probe_program, luau_binary, timeout_seconds=1.5)
    except Exception as exc:  # pragma: no cover - defensive fallback path
        probe_error = str(exc)

    probes: dict[str, dict[str, Any]] = {}
    unsupported_count = 0
    for line in probe_stdout.splitlines():
        if not line.startswith("ISO|"):
            continue
        parts = line.split("|", 3)
        if len(parts) < 3:
            continue
        name = parts[1]
        if name == "UNSUPPORTED":
            try:
                unsupported_count = int(parts[2])
            except ValueError:
                unsupported_count = 0
            continue
        ok_text = parts[2] if len(parts) > 2 else "false"
        value_text = parts[3] if len(parts) > 3 else ""
        probes[name] = {
            "ok": ok_text.lower() == "true",
            "value": value_text,
        }

    timeout_probe_passed = False
    timeout_error = ""
    try:
        CONTROLLED.run_bounded_program(prelude + "\nwhile true do end\n", luau_binary, timeout_seconds=0.2)
    except Exception as exc:
        timeout_error = str(exc)
        timeout_probe_passed = "timeout" in timeout_error.lower()

    def _blocked(name: str) -> bool:
        probe = probes.get(name)
        if not isinstance(probe, dict):
            return False
        return not bool(probe.get("ok"))

    credential_probe = probes.get("credential_global") if isinstance(probes.get("credential_global"), dict) else {}
    credential_value = str(credential_probe.get("value", ""))
    credential_isolated = (not bool(credential_probe.get("ok"))) or credential_value in {"", "nil", "None"}

    return {
        "probes": probes,
        "probeError": probe_error,
        "unsupportedApiCount": unsupported_count,
        "filesystemBlocked": _blocked("filesystem_readfile") and _blocked("filesystem_writefile"),
        "networkBlocked": _blocked("network_httpget"),
        "processExecutionBlocked": _blocked("process_execute"),
        "credentialIsolation": credential_isolated,
        "timeoutEnforced": timeout_probe_passed,
        "timeoutError": timeout_error,
        "allChecksPassed": (
            (_blocked("filesystem_readfile") and _blocked("filesystem_writefile"))
            and _blocked("network_httpget")
            and _blocked("process_execute")
            and credential_isolated
            and timeout_probe_passed
        ),
    }


def _criterion_evidence(
    criterion: dict[str, Any],
    interface_by_id: dict[str, dict[str, Any]],
    transition_by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    evidence = []
    refs = criterion.get("evidenceRefs") if isinstance(criterion, dict) else []
    refs = refs if isinstance(refs, list) else []
    for ref_id in refs:
        if ref_id in interface_by_id:
            row = interface_by_id[ref_id]
            evidence.append({
                "type": "interface",
                "id": ref_id,
                "path": row.get("path"),
                "present": row.get("present"),
                "actionFired": row.get("actionFired"),
                "callbackWired": row.get("callbackWired"),
                "callbackCount": row.get("callbackCount"),
            })
        if ref_id in transition_by_id:
            row = transition_by_id[ref_id]
            evidence.append({
                "type": "transition",
                "id": ref_id,
                "key": row.get("key"),
                "observed": row.get("observed"),
                "expectedDirection": row.get("expectedDirection"),
                "observedDirection": row.get("observedDirection"),
                "expectedAfter": row.get("expectedAfter"),
                "observedAfter": row.get("observedAfter"),
            })
    return evidence


def _duplicate_execution_regressions(
    primary: dict[str, Any],
    duplicate: dict[str, Any],
) -> list[dict[str, Any]]:
    regressions = []
    by_id = {item.get("id"): item for item in primary.get("transitions", []) if isinstance(item, dict)}
    duplicate_by_id = {item.get("id"): item for item in duplicate.get("transitions", []) if isinstance(item, dict)}
    for key, base in by_id.items():
        if key not in duplicate_by_id:
            continue
        later = duplicate_by_id[key]
        base_delta = base.get("delta")
        later_delta = later.get("delta")
        if type(base_delta) in (int, float) and type(later_delta) in (int, float):
            if abs(float(later_delta)) > abs(float(base_delta)) + 1e-9 and abs(float(base_delta)) > 0:
                regressions.append({
                    "id": key,
                    "key": base.get("key"),
                    "baseDelta": base_delta,
                    "duplicateDelta": later_delta,
                    "reason": "duplicate-run amplification",
                })
        elif base.get("observedAfter") != later.get("observedAfter") and base.get("pass"):
            regressions.append({
                "id": key,
                "key": base.get("key"),
                "baseAfter": base.get("observedAfter"),
                "duplicateAfter": later.get("observedAfter"),
                "reason": "duplicate-run outcome divergence",
            })
    return regressions


def evaluate_external_script(script_path: Path, package_dir: Path, luau_binary: Path, *, include_negative_examples: bool = True) -> dict[str, Any]:
    script_source = script_path.read_text(encoding="utf-8-sig")
    package = _load_package(package_dir)

    compile_result = _compile_luau(script_source)
    security = _security_scan(script_source)

    runtime_harness_errors: list[str] = []

    def _safe_eval(
        *,
        script_runs: int,
        event_fires: int,
        timeout_seconds: float = 3.0,
        fixture_variant: str | None = None,
        record_error: bool = True,
    ) -> dict[str, Any]:
        try:
            return _evaluate_once(
                script_source,
                package,
                luau_binary,
                script_runs=script_runs,
                event_fires=event_fires,
                timeout_seconds=timeout_seconds,
                fixture_variant=fixture_variant,
            )
        except Exception as exc:  # bounded runtime timeout/error remains structured
            if record_error:
                runtime_harness_errors.append(str(exc))
            return {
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
                "scriptRuns": script_runs,
                "eventFires": event_fires,
                "timeoutSeconds": timeout_seconds,
                "fixtureObjectCount": 0,
                "fixtureMutation": {"variant": fixture_variant or "default", "removedPath": None, "removed": False},
                "runtimePlaceId": int(package["requiredPlaceId"]),
                "lineMapping": {
                    "candidateFirstHarnessLine": None,
                    "candidateLastHarnessLine": None,
                    "candidateLineCount": len(script_source.splitlines()),
                },
            }

    first = _safe_eval(script_runs=1, event_fires=1)
    second = _safe_eval(script_runs=1, event_fires=1)
    duplicate_run = _safe_eval(script_runs=2, event_fires=1)
    burst_run = _safe_eval(script_runs=1, event_fires=2)

    stress_profiles = [
        {
            "id": "repeated-initialization-cleanup",
            "description": "Repeated lifecycle initialization/cleanup under bounded repeated execution.",
            "scriptRuns": 6,
            "eventFires": 1,
            "timeoutSeconds": 4.0,
            "expectedBehavior": "stable",
        },
        {
            "id": "high-event-volume",
            "description": "High interaction volume against fixed contracts.",
            "scriptRuns": 1,
            "eventFires": 30,
            "timeoutSeconds": 4.0,
            "expectedBehavior": "stable",
        },
        {
            "id": "rapid-state-changes",
            "description": "Rapid multi-fire state transitions and repeated callbacks.",
            "scriptRuns": 2,
            "eventFires": 20,
            "timeoutSeconds": 4.0,
            "expectedBehavior": "stable",
        },
        {
            "id": "dependency-failure",
            "description": "Primary interface intentionally removed from fixture to test bounded fail-closed behavior.",
            "scriptRuns": 1,
            "eventFires": 3,
            "timeoutSeconds": 4.0,
            "fixtureVariant": "drop-primary-interface",
            "expectedBehavior": "fail_closed",
        },
        {
            "id": "extended-execution",
            "description": "Longer bounded run for stability and accumulation checks.",
            "scriptRuns": 10,
            "eventFires": 10,
            "timeoutSeconds": 5.0,
            "expectedBehavior": "stable",
        },
    ]

    stress_runs = []
    for profile in stress_profiles:
        stress_run = _safe_eval(
            script_runs=int(profile.get("scriptRuns") or 1),
            event_fires=int(profile.get("eventFires") or 1),
            timeout_seconds=float(profile.get("timeoutSeconds") or 3.0),
            fixture_variant=str(profile.get("fixtureVariant")) if profile.get("fixtureVariant") else None,
            record_error=False,
        )
        stress_runs.append(_summarize_stress_run(profile, stress_run))

    isolation_runtime_checks = _verify_execution_isolation_runtime(luau_binary)
    runtime_environment_audit = _audit_runtime_environment_contract(package, first)
    runtime_failure_diagnostics = _extract_runtime_failure_diagnostics(
        script_source,
        first,
        expected_place_id=int(package["requiredPlaceId"]),
        place_contract=package.get("placeContract") if isinstance(package.get("placeContract"), dict) else {},
    )

    compatibility_audit = _build_compatibility_audit(
        script_source,
        package,
        primary_run=first,
        duplicate_run=duplicate_run,
        burst_run=burst_run,
    )

    stress_by_id = {item.get("id"): item for item in stress_runs if isinstance(item, dict) and isinstance(item.get("id"), str)}
    stable_stress_runs = [item for item in stress_runs if isinstance(item, dict) and item.get("expectedBehavior") == "stable"]
    dependency_failure_run = stress_by_id.get("dependency-failure", {})
    extended_stability_run = stress_by_id.get("extended-execution", {})
    repeated_lifecycle_run = stress_by_id.get("repeated-initialization-cleanup", {})

    dependency_messages = [
        str(item) for item in dependency_failure_run.get("runtimeMessages", []) if isinstance(item, str)
    ]
    fail_closed_explicit_diag = any("failing closed" in item.lower() for item in dependency_messages)
    success_pattern = re.compile(r"\b(success|passed|complete)\b", flags=re.IGNORECASE)
    negated_pattern = re.compile(r"\b(no|not|without|never|failed|fail)\b", flags=re.IGNORECASE)
    fail_closed_has_non_negated_success_claim = any(
        success_pattern.search(item) and not negated_pattern.search(item.lower())
        for item in dependency_messages
    )

    has_evaluable_contracts = bool(first["interfaces"] or first["transitions"])
    fail_closed_checks: dict[str, bool] = {}
    for criterion in package["acceptance"]:
        if not isinstance(criterion, dict):
            continue
        criterion_id = criterion.get("id")
        criterion_text = str(criterion.get("criterion") or "").lower()
        if isinstance(criterion_id, str) and ("fail closed" in criterion_text or "fail-closed" in criterion_text):
            legacy_fail_closed_ok = (
                bool(first["parsed"].get("scriptOk"))
                and int(first["parsed"].get("unsupportedCount") or 0) == 0
            )
            dependency_profile_fail_closed_ok = (
                bool(dependency_failure_run.get("scriptOk"))
                and int(dependency_failure_run.get("scriptErrorCount") or 0) == 0
                and int(dependency_failure_run.get("unsupportedApiCount") or 0) == 0
                and fail_closed_explicit_diag
                and not fail_closed_has_non_negated_success_claim
            )
            fail_closed_checks[criterion_id] = bool(security.get("ok")) and (
                legacy_fail_closed_ok or dependency_profile_fail_closed_ok
            )

    blocked_evidence_ids = {
        str(item)
        for item in (
            compatibility_audit.get("classification", {}).get("blockedInterfaceRefs", [])
            + compatibility_audit.get("classification", {}).get("blockedTransitionRefs", [])
        )
        if isinstance(item, str)
    }
    blocked_criteria_ids: set[str] = set()
    if bool(compatibility_audit.get("classification", {}).get("compatibilityBlocker")):
        for criterion in package["acceptance"]:
            if not isinstance(criterion, dict) or not isinstance(criterion.get("id"), str):
                continue
            refs = criterion.get("evidenceRefs") if isinstance(criterion.get("evidenceRefs"), list) else []
            refs = [str(ref) for ref in refs]
            if refs and all(ref in blocked_evidence_ids for ref in refs):
                blocked_criteria_ids.add(str(criterion.get("id")))

    acceptance = _acceptance_result(
        package=package,
        interface_results=first["interfaces"],
        transition_results=first["transitions"],
        additional_checks=fail_closed_checks,
        blocked_criteria=blocked_criteria_ids,
    )
    requirement_validation = _requirement_validation_result(
        package=package,
        acceptance=acceptance,
        interface_results=first["interfaces"],
        transition_results=first["transitions"],
        script_source=script_source,
        blocked_acceptance_ids=blocked_criteria_ids,
        blocked_evidence_ids=blocked_evidence_ids,
    )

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

    duplicate_regressions = _duplicate_execution_regressions(first, duplicate_run)

    reliability = {
        "deterministic": deterministic_hash == second_hash,
        "firstHash": deterministic_hash,
        "secondHash": second_hash,
        "duplicateExecutionRegressions": duplicate_regressions,
    }

    transition_rows = [item for item in first["transitions"] if isinstance(item, dict)]
    interface_rows = [item for item in first["interfaces"] if isinstance(item, dict)]
    transition_count = len(transition_rows)
    interface_count = len(interface_rows)
    transition_pass = sum(1 for item in transition_rows if item.get("pass"))
    transition_outcome_pass = sum(1 for item in transition_rows if item.get("outcomeOk"))
    interface_pass = sum(1 for item in interface_rows if item.get("pass"))
    interface_wired_pass = sum(1 for item in interface_rows if item.get("callbackWired"))

    functional_correctness = {
        "interfacePassRate": round((interface_pass / interface_count) if interface_count else 0.0, 6),
        "interfaceWiringRate": round((interface_wired_pass / interface_count) if interface_count else 0.0, 6),
        "transitionPassRate": round((transition_pass / transition_count) if transition_count else 0.0, 6),
        "outcomeCorrectnessRate": round((transition_outcome_pass / transition_count) if transition_count else 0.0, 6),
        "supportedRequirementPassRate": float(requirement_validation.get("supportedCompleteness") or 0.0),
    }

    gui_growth_alerts = [item for item in interface_rows if item.get("kind") == "gui" and int(item.get("guiDelta") or 0) > 1]
    cleanup_findings = [item for item in security.get("findings", []) if isinstance(item, dict) and item.get("category") == "cleanup_risk"]

    max_stress_gui_delta = max((int(item.get("maxGuiDelta") or 0) for item in stress_runs if isinstance(item, dict)), default=0)
    max_stress_callback_total = max((int(item.get("callbackCountTotal") or 0) for item in stress_runs if isinstance(item, dict)), default=0)

    runtime_efficiency_speed_only_ok = float(extended_stability_run.get("runtimeMs") or 0.0) <= 6000.0
    runtime_efficiency_reliability_ok = bool(extended_stability_run.get("scriptOk")) and int(extended_stability_run.get("scriptErrorCount") or 0) == 0
    runtime_efficiency_contract_activity_ok = interface_count == 0 or max_stress_callback_total > 0

    measured_runtime_quality = {
        "runtimeEfficiency": {
            "ok": runtime_efficiency_speed_only_ok and runtime_efficiency_reliability_ok and runtime_efficiency_contract_activity_ok,
            "speedOnlyOk": runtime_efficiency_speed_only_ok,
            "runtimeReliabilityOk": runtime_efficiency_reliability_ok,
            "contractActivityObserved": runtime_efficiency_contract_activity_ok,
            "classification": (
                "efficient-and-contract-valid"
                if (runtime_efficiency_speed_only_ok and runtime_efficiency_reliability_ok and runtime_efficiency_contract_activity_ok)
                else "efficient-but-invalid"
                if runtime_efficiency_speed_only_ok
                else "inefficient"
            ),
            "primaryRuntimeMs": float(first.get("runtimeMs") or 0.0),
            "duplicateRuntimeMs": float(duplicate_run.get("runtimeMs") or 0.0),
            "burstRuntimeMs": float(burst_run.get("runtimeMs") or 0.0),
            "extendedRuntimeMs": float(extended_stability_run.get("runtimeMs") or 0.0),
            "maxStressRuntimeMs": max((float(item.get("runtimeMs") or 0.0) for item in stress_runs if isinstance(item, dict)), default=0.0),
        },
        "memoryResourceManagement": {
            "ok": max_stress_gui_delta <= 1 and not cleanup_findings,
            "maxGuiDelta": max_stress_gui_delta,
            "maxCallbackCountTotal": max_stress_callback_total,
            "cleanupRiskFindings": len(cleanup_findings),
        },
        "eventConnectionLifecycle": {
            "ok": not duplicate_regressions and max_stress_callback_total > 0,
            "duplicateExecutionRegressions": duplicate_regressions,
            "callbackCountTotal": max_stress_callback_total,
        },
        "initializationShutdown": {
            "ok": bool(repeated_lifecycle_run.get("scriptOk")) and int(repeated_lifecycle_run.get("scriptErrorCount") or 0) == 0,
            "repeatedLifecycle": repeated_lifecycle_run,
        },
        "repeatedExecution": {
            "ok": reliability["deterministic"] and all(bool(item.get("scriptOk")) for item in stable_stress_runs),
            "deterministic": reliability["deterministic"],
            "stableProfilesExecuted": len(stable_stress_runs),
        },
        "longDurationStability": {
            "ok": bool(extended_stability_run.get("scriptOk")) and int(extended_stability_run.get("scriptErrorCount") or 0) == 0,
            "profile": extended_stability_run,
        },
        "errorHandlingRecovery": {
            "ok": bool(dependency_failure_run.get("scriptOk")) and int(dependency_failure_run.get("scriptErrorCount") or 0) == 0,
            "dependencyFailureProfile": dependency_failure_run,
        },
        "robloxApiCompatibility": {
            "ok": bool(compile_result.get("ok", True)) and int(first["parsed"].get("unsupportedCount") or 0) == 0,
            "syntaxOk": bool(compile_result.get("ok", True)),
            "unsupportedApiCount": int(first["parsed"].get("unsupportedCount") or 0),
        },
        "stressRuns": stress_runs,
    }

    behavior_validation = {
        "initialization": bool(first["parsed"].get("scriptOk")) and interface_count > 0,
        "stateManagement": all(item.get("pass") for item in transition_rows) if transition_rows else True,
        "eventHandling": all(item.get("actionFired") for item in interface_rows) if interface_rows else True,
        "interfaceWiring": all(item.get("callbackWired") for item in interface_rows) if interface_rows else True,
        "dependencyHandling": measured_runtime_quality["errorHandlingRecovery"]["ok"],
        "multiStageTransitions": all(item.get("pass") for item in transition_rows) if len(transition_rows) >= 2 else True,
        "asynchronousOperations": bool(first["parsed"].get("scriptOk")) and all(item.get("pass") for item in burst_run.get("transitions", [])),
        "errorRecovery": measured_runtime_quality["errorHandlingRecovery"]["ok"],
        "resourceCleanup": measured_runtime_quality["memoryResourceManagement"]["ok"],
        "duplicateExecutionHandling": not duplicate_regressions,
        "outcomeCorrectness": all(item.get("outcomeOk") for item in transition_rows) if transition_rows else True,
        "requirementCompleteness": float(requirement_validation.get("supportedCompleteness") or 0.0) == 1.0,
        "longDurationStability": measured_runtime_quality["longDurationStability"]["ok"],
    }

    function_count = len(re.findall(r"\bfunction\b", script_source))
    line_count = len(script_source.splitlines())
    error_handling_signals = {
        "pcall": bool(re.search(r"\bpcall\s*\(", script_source)),
        "xpcall": bool(re.search(r"\bxpcall\s*\(", script_source)),
        "assert": bool(re.search(r"\bassert\s*\(", script_source)),
    }
    maintainability_checks = {
        "lineCount": line_count,
        "functionCount": function_count,
        "boundedLength": line_count <= 600,
        "hasNamedFunctions": function_count > 0,
        "averageLinesPerFunction": round((line_count / function_count), 3) if function_count else float(line_count),
    }
    static_quality_heuristics = {
        "maintainability": {
            "ok": maintainability_checks["boundedLength"] and maintainability_checks["hasNamedFunctions"] and maintainability_checks["averageLinesPerFunction"] <= 140,
            **maintainability_checks,
        },
        "errorHandlingSignals": {
            "ok": any(error_handling_signals.values()),
            **error_handling_signals,
        },
        "securityPatterns": {
            "ok": bool(security.get("ok")),
            "findingCount": len(security.get("findings") or []),
        },
    }

    implementation_quality = {
        "functionalCorrectness": bool(acceptance.get("completeness") == 1.0),
        "requirementCompleteness": bool(float(requirement_validation.get("supportedCompleteness") or 0.0) == 1.0),
        "maintainability": static_quality_heuristics["maintainability"],
        "runtimePerformance": measured_runtime_quality["runtimeEfficiency"],
        "errorHandling": static_quality_heuristics["errorHandlingSignals"],
        "resourceManagement": measured_runtime_quality["memoryResourceManagement"],
        "initializationAndCleanup": measured_runtime_quality["initializationShutdown"],
        "securityAndPrivacy": static_quality_heuristics["securityPatterns"],
        "robloxApiCompatibility": measured_runtime_quality["robloxApiCompatibility"],
        "measuredRuntime": measured_runtime_quality,
        "staticHeuristics": static_quality_heuristics,
    }


    unsupported_assumptions = []
    if not has_evaluable_contracts:
        unsupported_assumptions.append({
            "type": "insufficient_contract_evidence",
            "detail": "No interface or transition contracts were available for executable validation.",
        })
    for interface in interface_rows:
        if not interface.get("pass"):
            unsupported_assumptions.append({
                "type": "missing_or_nonfunctional_interface",
                "id": interface.get("id"),
                "path": interface.get("path"),
            })
        if interface.get("kind") == "gui" and int(interface.get("guiDelta") or 0) > 1:
            unsupported_assumptions.append({
                "type": "possible_gui_resource_leak",
                "id": interface.get("id"),
                "path": interface.get("path"),
                "guiDelta": int(interface.get("guiDelta") or 0),
            })
    for transition in transition_rows:
        if not transition.get("pass"):
            unsupported_assumptions.append({
                "type": "missing_or_incorrect_state_transition",
                "id": transition.get("id"),
                "key": transition.get("key"),
            })
    runtime_unsupported_operations = compatibility_audit.get("runtimeUnsupportedOperations") if isinstance(compatibility_audit.get("runtimeUnsupportedOperations"), list) else []
    for item in runtime_unsupported_operations:
        if not isinstance(item, dict):
            continue
        unsupported_assumptions.append({
            "type": "unsupported_api_usage",
            "detail": item.get("operation"),
            "documentationStatus": item.get("documentationStatus"),
            "count": item.get("count"),
        })

    static_compatibility_findings = compatibility_audit.get("staticPotentialUnsupportedOperations") if isinstance(compatibility_audit.get("staticPotentialUnsupportedOperations"), list) else []
    for item in static_compatibility_findings:
        if not isinstance(item, dict):
            continue
        unsupported_assumptions.append({
            "type": "static_potential_unsupported_operation",
            "detail": item.get("operation"),
            "line": item.get("line"),
            "documentationStatus": item.get("documentationStatus"),
        })

    for item in duplicate_regressions:
        unsupported_assumptions.append({
            "type": "duplicate_execution_risk",
            "id": item.get("id"),
            "key": item.get("key"),
            "detail": item.get("reason"),
        })

    defects: list[dict[str, Any]] = []
    if compile_result.get("available") and not compile_result.get("ok"):
        defects.append(_make_defect(
            defect_id="syntax",
            category="syntax-compatibility",
            failed_requirement="Luau syntax compatibility",
            expected_behavior="Script compiles successfully with official Luau compiler.",
            actual_behavior=f"Compile failed (return code={compile_result.get('returnCode')}): {compile_result.get('stderr') or compile_result.get('stdout')}",
            relevant_evidence=[{"section": "syntaxCompatibility", "value": compile_result}],
            probable_root_cause="Invalid Luau syntax or unsupported language construct.",
            required_correction="Fix all Luau compile errors and preserve runtime behavior.",
            acceptance_test="Run luau-compile and confirm successful exit code before re-evaluation.",
        ))

    if not has_evaluable_contracts:
        defects.append(_make_defect(
            defect_id="contracts",
            category="evidence-coverage",
            failed_requirement="Executable functional validation availability",
            expected_behavior="Evaluator has interface/transition contracts to execute functional checks.",
            actual_behavior="No executable interface/transition contracts were available.",
            relevant_evidence=[{"section": "acceptance", "value": acceptance}],
            probable_root_cause="Package lacked executable contract evidence.",
            required_correction="Provide interface and transition contracts or classify requirement as unavailable pending evidence.",
            acceptance_test="Re-run evaluation after adding executable contracts and verify non-empty interface/transition checks.",
        ))

    compatibility_root_defect_id: str | None = None
    compatibility_root_origin: str | None = None

    if runtime_harness_errors or not first["parsed"].get("scriptOk"):
        runtime_origin = runtime_failure_diagnostics.get("classification") if isinstance(runtime_failure_diagnostics, dict) else None
        runtime_category = "evaluation-infrastructure" if runtime_origin == "evaluation-infrastructure" else "reliability"
        probable_root_cause = (
            "Controlled evaluation runtime capability mismatch or harness contract defect."
            if runtime_origin == "evaluation-infrastructure"
            else "Unhandled runtime path, missing dependency guard, or blocking loop."
        )
        required_correction = (
            "Fix evaluation infrastructure capability/contract mismatch and rerun unchanged candidate."
            if runtime_origin == "evaluation-infrastructure"
            else "Add fail-closed dependency checks and runtime-safe control flow."
        )
        runtime_defect = _make_defect(
            defect_id="runtime",
            category=runtime_category,
            failed_requirement="Runtime execution stability",
            expected_behavior="Script executes without runtime exceptions in bounded controlled harness.",
            actual_behavior=f"Script/harness errors observed: {runtime_harness_errors + list(first['parsed'].get('scriptErrors', []))}",
            relevant_evidence=[
                {"section": "runtimeCompatibility", "value": {"harnessErrors": runtime_harness_errors, "scriptErrors": first["parsed"].get("scriptErrors", [])}},
                {"section": "runtimeCompatibility.runtimeFailureDiagnostics", "value": runtime_failure_diagnostics},
                {"section": "runtimeCompatibility.environmentAudit", "value": runtime_environment_audit},
            ],
            probable_root_cause=probable_root_cause,
            required_correction=required_correction,
            acceptance_test="Re-run controlled evaluation; runtimeCompatibility.scriptOk must be true with no harness/script errors.",
        )
        runtime_defect["originClassification"] = runtime_origin or "unknown"
        runtime_defect["runtimeFailureDiagnostics"] = runtime_failure_diagnostics
        runtime_defect["environmentAudit"] = runtime_environment_audit
        defects.append(runtime_defect)

    compatibility_classification = compatibility_audit.get("classification") if isinstance(compatibility_audit.get("classification"), dict) else {}
    if bool(compatibility_classification.get("compatibilityBlocker")):
        root_cause = str(compatibility_classification.get("rootCause") or "none")
        runtime_unsupported = compatibility_audit.get("runtimeUnsupportedOperations") if isinstance(compatibility_audit.get("runtimeUnsupportedOperations"), list) else []
        contract_operation_gaps = compatibility_audit.get("contractOperationGaps") if isinstance(compatibility_audit.get("contractOperationGaps"), list) else []

        if root_cause == "evaluator-configuration-defect":
            compatibility_root_defect_id = "compatibility-evaluator-configuration"
            compatibility_root_origin = "evaluation-infrastructure"
            defect_category = "evaluator-configuration"
            probable_root_cause = "Documented environment contract claims support for operations blocked by runtime harness."
            required_correction = "Align evaluator/runtime capability implementation with documented contract before judging candidate behavior."
        elif root_cause == "undocumented-harness-limitation":
            compatibility_root_defect_id = "compatibility-undocumented-harness-limitation"
            compatibility_root_origin = "evaluation-infrastructure"
            defect_category = "harness-compatibility"
            probable_root_cause = "Candidate executed operations blocked by harness but not explicitly documented as unsupported in the package contract."
            required_correction = "Document unsupported operations explicitly (or adjust fixture contract) so compatibility boundaries are clear and measurable."
        else:
            compatibility_root_defect_id = "compatibility-documented-restriction"
            compatibility_root_origin = "documented-environment-restriction"
            defect_category = "harness-compatibility"
            probable_root_cause = "Candidate executed operations explicitly disallowed by documented synthetic harness restrictions."
            required_correction = "Revise candidate to avoid documented unsupported operations and rely on documented supported APIs only."

        compatibility_actual_behavior = (
            f"Unsupported operations encountered during initialization: {runtime_unsupported}"
            if runtime_unsupported
            else f"Contract-required operations are missing from explicit documented capabilities: {contract_operation_gaps}"
        )
        compatibility_defect = _make_defect(
            defect_id=compatibility_root_defect_id,
            category=defect_category,
            failed_requirement="Synthetic fixture compatibility contract alignment",
            expected_behavior="Candidate uses only operations documented as supported by the synthetic harness contract.",
            actual_behavior=compatibility_actual_behavior,
            relevant_evidence=[
                {"section": "runtimeCompatibility.primaryRun.parsed.unsupported", "value": first["parsed"].get("unsupported", [])},
                {"section": "runtimeCompatibility.environmentAudit", "value": runtime_environment_audit},
                {"section": "runtimeCompatibility.compatibilityAudit", "value": compatibility_audit},
                {"section": "runtimeCompatibility.compatibilityAudit.contractOperationGaps", "value": contract_operation_gaps},
                {"section": "acceptance", "value": acceptance},
            ],
            probable_root_cause=probable_root_cause,
            required_correction=required_correction,
            acceptance_test="Re-run evaluation with compatibilityAudit.runtimeUnsupportedOperations empty or explicitly documented/measurable with passing supported acceptance criteria.",
        )
        compatibility_defect["originClassification"] = compatibility_root_origin
        compatibility_defect["compatibilityAudit"] = compatibility_audit
        defects.append(compatibility_defect)

    interface_by_id = {item.get("id"): item for item in interface_rows if isinstance(item.get("id"), str)}
    transition_by_id = {item.get("id"): item for item in transition_rows if isinstance(item.get("id"), str)}
    for criterion in acceptance.get("criteria", []):
        if not isinstance(criterion, dict) or criterion.get("passed"):
            continue
        criterion_id = str(criterion.get("id") or "unknown")
        criterion_text = str(criterion.get("criterion") or "")
        criterion_status = str(criterion.get("evaluationStatus") or "failed")
        evidence = _criterion_evidence(criterion, interface_by_id, transition_by_id)

        actual_behavior = "Criterion failed under controlled runtime checks."
        probable_root = "Event wiring, state transition, or dependency handling did not satisfy expected contract behavior."
        required_correction = "Update implementation so all referenced evidence contracts pass without introducing new regressions."
        if criterion_status == "unmeasurable":
            actual_behavior = "Criterion could not be measured independently because compatibility blocker prevented required initialization path."
            probable_root = "Compatibility blocker interrupted initialization before criterion evidence could be exercised."
            required_correction = "Resolve primary compatibility blocker first, then re-run criterion validation."

        defects.append(_make_defect(
            defect_id=f"criterion-{criterion_id}",
            category="functional-correctness",
            failed_requirement=criterion_id,
            expected_behavior=criterion_text or "Criterion must pass using referenced evidence contracts.",
            actual_behavior=actual_behavior,
            relevant_evidence=evidence,
            probable_root_cause=probable_root,
            required_correction=required_correction,
            acceptance_test=f"Re-run evaluator and ensure acceptance criterion {criterion_id} passes.",
        ))

    if gui_growth_alerts or cleanup_findings:
        defects.append(_make_defect(
            defect_id="cleanup",
            category="cleanup",
            failed_requirement="Resource cleanup and bounded UI allocation",
            expected_behavior="Repeated interactions do not leak GUI/resource objects and cleanup risk patterns are absent.",
            actual_behavior=f"GUI growth alerts={gui_growth_alerts}; cleanup findings={cleanup_findings}",
            relevant_evidence=[{"section": "performance", "value": {"maxGuiDelta": max([int(item.get('guiDelta') or 0) for item in interface_rows], default=0)}}, {"section": "securityPrivacy", "value": cleanup_findings}],
            probable_root_cause="Unbounded UI/resource allocation without teardown or idempotent guard.",
            required_correction="Add cleanup/idempotence safeguards and avoid repeated unmanaged allocations.",
            acceptance_test="Repeated interaction evaluation must keep maxGuiDelta <= 1 with no cleanup_risk findings.",
        ))

    if not security.get("ok"):
        defects.append(_make_defect(
            defect_id="security",
            category="security-privacy",
            failed_requirement="Untrusted-source safety constraints",
            expected_behavior="Script avoids network exfiltration, dynamic execution, credential/file access, and unsupported authority claims.",
            actual_behavior=f"Security findings detected: {security.get('findings', [])}",
            relevant_evidence=[{"section": "securityPrivacy", "value": security}],
            probable_root_cause="Unsafe API usage or hostile/unbounded code patterns.",
            required_correction="Remove unsafe operations and replace with bounded, local, evidence-backed behavior.",
            acceptance_test="Security findings list must be empty in evaluator output.",
        ))

    for requirement in requirement_validation.get("requirements", []):
        if not isinstance(requirement, dict):
            continue
        if requirement.get("status") != "supported" or requirement.get("passed"):
            continue
        requirement_id = str(requirement.get("id") or "unknown")
        evidence_refs = requirement.get("evidenceRefs") if isinstance(requirement.get("evidenceRefs"), list) else []
        acceptance_refs = requirement.get("acceptanceCriteriaRefs") if isinstance(requirement.get("acceptanceCriteriaRefs"), list) else []
        requirement_evidence = []
        for ref_id in evidence_refs:
            if isinstance(ref_id, str):
                if ref_id in interface_by_id:
                    requirement_evidence.append({"type": "interface", "id": ref_id, "value": interface_by_id[ref_id]})
                if ref_id in transition_by_id:
                    requirement_evidence.append({"type": "transition", "id": ref_id, "value": transition_by_id[ref_id]})
        for ref_id in acceptance_refs:
            if isinstance(ref_id, str):
                criterion = next((row for row in acceptance.get("criteria", []) if isinstance(row, dict) and row.get("id") == ref_id), None)
                if criterion is not None:
                    requirement_evidence.append({"type": "acceptance", "id": ref_id, "value": criterion})

        blocked_by_environment = bool(requirement.get("blockedByEnvironment"))
        probable_root = "Implementation is incomplete, non-functional, or not aligned to documented interface/state contracts."
        required_correction = "Implement the requirement with documented dependencies and satisfy all mapped acceptance criteria."
        if blocked_by_environment:
            probable_root = "Primary compatibility blocker prevented independent validation of this supported requirement."
            required_correction = "Resolve compatibility blocker first, then re-run supported requirement validation."

        defects.append(_make_defect(
            defect_id=f"requirement-{requirement_id}",
            category="requirement-completeness",
            failed_requirement=requirement_id,
            expected_behavior=f"Supported requirement {requirement_id} must pass all mapped evidence and acceptance checks.",
            actual_behavior=(
                f"Requirement failed: evidencePassed={requirement.get('evidencePassed')} "
                f"acceptancePassed={requirement.get('acceptancePassed')} blockedByEnvironment={blocked_by_environment}"
            ),
            relevant_evidence=requirement_evidence,
            probable_root_cause=probable_root,
            required_correction=required_correction,
            acceptance_test=f"Re-run evaluator and verify requirementValidation marks {requirement_id} as passed.",
        ))

    if not reliability["deterministic"]:
        defects.append(_make_defect(
            defect_id="determinism",
            category="reliability",
            failed_requirement="Deterministic controlled execution",
            expected_behavior="Repeated identical runs produce stable contract outcomes.",
            actual_behavior=f"Non-deterministic hashes observed: {reliability['firstHash']} vs {reliability['secondHash']}",
            relevant_evidence=[{"section": "reliability", "value": reliability}],
            probable_root_cause="Race, randomness, or unstable state update path.",
            required_correction="Stabilize state transitions and remove nondeterministic branches in contract-relevant flow.",
            acceptance_test="Two identical evaluator runs must produce matching reliability hashes.",
        ))

    runtime_success_claim_lines = _collect_success_claim_lines(first, second, duplicate_run, burst_run, *stress_runs)
    if acceptance["completeness"] < 1.0 and runtime_success_claim_lines:
        defects.append(_make_defect(
            defect_id="fabricated-success-claim",
            category="outcome-correctness",
            failed_requirement="Outcome correctness over self-reported success",
            expected_behavior="Success claims are only emitted when observable contract outcomes pass.",
            actual_behavior=(
                f"Runtime output contains success-like claims while acceptance completeness is {acceptance['completeness']}: "
                f"{runtime_success_claim_lines[:5]}"
            ),
            relevant_evidence=[
                {"section": "acceptance", "value": acceptance},
                {"section": "runtimeCompatibility", "value": {"successClaimLines": runtime_success_claim_lines[:20]}},
            ],
            probable_root_cause="Script reports runtime status text not grounded in observed contract outcomes.",
            required_correction="Gate success reporting on validated observable outcomes from contract evidence.",
            acceptance_test="No runtime success claim should appear when any acceptance criterion fails.",
        ))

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
                "fabricatedSuccessDetected": any(
                    isinstance(item, dict) and item.get("id") == "fabricated-success-claim"
                    for item in fabricated_result.get("defects", [])
                ),
            }
        finally:
            placeholder.unlink(missing_ok=True)
            fabricated.unlink(missing_ok=True)

    execution_isolation = {
        "controlledHarness": True,
        "liveGameExecution": False,
        "runtimeDigestPinned": True,
        "runtimeDigest": CONTROLLED.RUNTIME_EXECUTABLE_SHA256,
        "emptyEnvironment": True,
        "resourceLimits": {
            "cpuSeconds": 2,
            "memoryMb": 256,
            "maxFileSizeBytes": 1024 * 1024,
            "maxOpenFiles": 32,
        },
        "timeout": {
            "evaluationTimeoutSeconds": 3.0,
            "maxAllowedSeconds": CONTROLLED.MAX_TIMEOUT_SECONDS,
            "enforced": bool(isolation_runtime_checks.get("timeoutEnforced")),
            "runtimeProbeError": isolation_runtime_checks.get("timeoutError"),
        },
        "hostExposure": {
            "networkAccess": not bool(isolation_runtime_checks.get("networkBlocked")),
            "credentialAccess": not bool(isolation_runtime_checks.get("credentialIsolation")),
            "filesystemAccess": not bool(isolation_runtime_checks.get("filesystemBlocked")),
            "processExecutionAccess": not bool(isolation_runtime_checks.get("processExecutionBlocked")),
        },
        "runtimeVerification": isolation_runtime_checks,
        "processCleanup": {
            "temporaryWorkspace": True,
            "boundedSubprocess": True,
            "timeoutErrors": [item for item in runtime_harness_errors if "timeout" in item.lower()],
        },
    }

    runtime_failed = bool(runtime_harness_errors) or not bool(first["parsed"].get("scriptOk"))
    runtime_defect = next((item for item in defects if isinstance(item, dict) and item.get("id") == "runtime"), None)
    runtime_origin_class = runtime_defect.get("originClassification") if isinstance(runtime_defect, dict) else None
    initialization_failed = runtime_failed and (
        runtime_origin_class == "evaluation-infrastructure"
        or (interface_count > 0 and interface_wired_pass == 0 and interface_pass == 0)
    )
    _apply_defect_causality(
        defects,
        runtime_failed=runtime_failed,
        initialization_failed=initialization_failed,
        runtime_origin=runtime_origin_class,
        compatibility_root_defect_id=compatibility_root_defect_id,
        compatibility_origin=compatibility_root_origin,
    )

    compatibility_scope = {
        "harnessCompatibility": {
            "measured": True,
            "scriptOk": bool(first["parsed"].get("scriptOk")),
            "unsupportedApiCount": int(first["parsed"].get("unsupportedCount") or 0),
            "runtimeErrorCount": len(runtime_harness_errors) + len(first["parsed"].get("scriptErrors", [])),
            "compatibilityBlocker": bool(compatibility_audit.get("classification", {}).get("compatibilityBlocker")),
            "compatibilityRootCause": compatibility_audit.get("classification", {}).get("rootCause"),
            "unmeasurableCriteriaTotal": int(acceptance.get("unmeasurableTotal") or 0),
            "supportedRequirementsBlockedByEnvironment": int(requirement_validation.get("supportedBlockedByEnvironment") or 0),
        },
        "robloxStudioCompatibility": {
            "measured": False,
            "requiresManualStudioValidation": True,
            "note": "This evaluator runs in a controlled Luau harness and does not directly execute in live Roblox Studio.",
        },
    }

    execution_environment = {
        "runtime": "controlled-luau-harness",
        "contractSource": "developer-owned fixture package",
        "serviceModel": {
            "gameGetServiceSupported": list(SUPPORTED_GAME_SERVICES),
            "workspaceRoot": "provided through global workspace object",
            "diagnosticGlobalsSupported": list(SUPPORTED_DIAGNOSTIC_FUNCTIONS),
            "instanceMethodsSupported": list(SUPPORTED_INSTANCE_METHODS),
            "knownUnsupportedOperations": list(KNOWN_UNSUPPORTED_OPERATIONS),
            "unsupportedOperationPolicy": RUNTIME_COMPATIBILITY_INVENTORY.get("unsupportedOperationPolicy") if isinstance(RUNTIME_COMPATIBILITY_INVENTORY, dict) else {},
        },
        "languageRuntimeNotes": [
            "Global _G writes are readonly in this Luau runtime and can raise runtime exceptions.",
            "Unsupported API members are blocked and reported via unsupported API counters.",
            "warn() diagnostics are supported and captured as runtime logs, not functional pass evidence.",
        ],
    }

    return {
        "schemaVersion": SCHEMA_VERSION,
        "scriptPath": str(script_path),
        "packageDir": str(package_dir),
        "placeContract": package.get("placeContract"),
        "functionalCorrectness": functional_correctness,
        "functionalValidationAvailable": has_evaluable_contracts,
        "acceptance": acceptance,
        "syntaxCompatibility": compile_result,
        "runtimeCompatibility": {
            "scriptOk": first["parsed"]["scriptOk"],
            "scriptErrors": first["parsed"]["scriptErrors"],
            "harnessErrors": runtime_harness_errors,
            "runtimeSuccessClaimLines": runtime_success_claim_lines,
            "runtimeFailureDiagnostics": runtime_failure_diagnostics,
            "environmentAudit": runtime_environment_audit,
            "compatibilityAudit": compatibility_audit,
            "primaryRun": first,
            "duplicateRun": duplicate_run,
            "burstRun": burst_run,
            "stressRuns": stress_runs,
        },
        "behaviorValidation": behavior_validation,
        "requirementValidation": requirement_validation,
        "implementationQuality": implementation_quality,
        "measuredRuntimeQuality": measured_runtime_quality,
        "staticQualityHeuristics": static_quality_heuristics,
        "reliability": reliability,
        "securityPrivacy": {
            "ok": security["ok"],
            "findings": security["findings"],
            "unsupportedApiCount": first["parsed"]["unsupportedCount"],
        },
        "compatibilityScope": compatibility_scope,
        "executionEnvironment": execution_environment,
        "executionIsolation": execution_isolation,
        "compatibilityAudit": compatibility_audit,
        "performance": {
            "runtimeMs": first["runtimeMs"],
            "duplicateRuntimeMs": duplicate_run.get("runtimeMs"),
            "burstRuntimeMs": burst_run.get("runtimeMs"),
            "scriptBytes": len(script_source.encode("utf-8")),
            "scriptLines": len(script_source.splitlines()),
            "fixtureObjectCount": int(first.get("fixtureObjectCount") or 0),
            "maxGuiDelta": max([int(item.get("guiDelta") or 0) for item in interface_rows], default=0),
            "maxStressGuiDelta": max((int(item.get("maxGuiDelta") or 0) for item in stress_runs if isinstance(item, dict)), default=0),
            "maxStressRuntimeMs": max((float(item.get("runtimeMs") or 0.0) for item in stress_runs if isinstance(item, dict)), default=0.0),
            "maxStressCallbackCountTotal": max((int(item.get("callbackCountTotal") or 0) for item in stress_runs if isinstance(item, dict)), default=0),
        },
        "unsupportedAssumptions": unsupported_assumptions,
        "defects": defects,
        "revisionPackage": _revision_package(defects),
        "negativeExamples": negative_examples,
        "evaluationSections": {
            "functionalCorrectness": True,
            "requirementCompleteness": True,
            "syntaxCompatibility": True,
            "runtimeCompatibility": True,
            "behaviorValidation": True,
            "requirementValidation": True,
            "implementationQuality": True,
            "measuredRuntimeQuality": True,
            "staticQualityHeuristics": True,
            "reliability": True,
            "securityPrivacy": True,
            "compatibilityScope": True,
            "compatibilityAudit": True,
            "executionEnvironment": True,
            "executionIsolation": True,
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
