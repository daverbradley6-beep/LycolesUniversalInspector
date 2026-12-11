#!/usr/bin/env python3
"""Generate reproducible Roblox Studio fixture setup assets from AI-facing contracts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "30.6.dev-owned-studio-fixture-assets.1"

PACKAGE_ORDER = [
    "simple-resource-management",
    "intermediate-event-driven-systems",
    "complex-interconnected-systems",
]


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _lua_quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _lua_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    return _lua_quote(str(value))


def _value_class(value: Any) -> str:
    if isinstance(value, bool):
        return "BoolValue"
    if isinstance(value, int):
        return "IntValue"
    if isinstance(value, float):
        return "NumberValue"
    return "StringValue"


def _interface_leaf_class(control_type: str, kind: str) -> str:
    control = str(control_type or "")
    if control.startswith("ProximityPrompt") or kind == "prompt":
        return "ProximityPrompt"
    if control.startswith("Tool") or kind == "tool":
        return "Tool"
    if "GuiButton" in control or kind == "gui":
        return "TextButton"
    return "Folder"


def _build_server_script(package_name: str, interfaces: list[dict[str, Any]], transitions: list[dict[str, Any]]) -> str:
    workspace_interfaces = []
    for item in interfaces:
        path = str(item.get("path") or "")
        if path.startswith("Workspace."):
            workspace_interfaces.append(
                {
                    "path": path,
                    "leafClass": _interface_leaf_class(str(item.get("controlType") or ""), str(item.get("kind") or "")),
                }
            )

    states = []
    for item in transitions:
        path = str(item.get("path") or "")
        if not path.startswith("Workspace."):
            continue
        states.append(
            {
                "path": path,
                "before": item.get("before"),
                "valueClass": _value_class(item.get("before")),
            }
        )

    workspace_lines = []
    for row in workspace_interfaces:
        workspace_lines.append(
            "    {path = %s, leafClass = %s}," % (_lua_quote(row["path"]), _lua_quote(row["leafClass"]))
        )

    state_lines = []
    for row in states:
        state_lines.append(
            "    {path = %s, leafClass = %s, before = %s},"
            % (_lua_quote(row["path"]), _lua_quote(row["valueClass"]), _lua_value(row["before"]))
        )

    return f"""-- Auto-generated fixture setup for {package_name}
-- Creates developer-owned Workspace interface and state objects from package contracts.

local function ensureChild(parent, className, name)
    local existing = parent:FindFirstChild(name)
    if existing and existing.ClassName ~= className then
        existing:Destroy()
        existing = nil
    end
    if not existing then
        existing = Instance.new(className)
        existing.Name = name
        existing.Parent = parent
    end
    return existing
end

local function split(path)
    local parts = {{}}
    for part in string.gmatch(path, "[^.]+") do
        table.insert(parts, part)
    end
    return parts
end

local function ensureWorkspacePath(path, leafClass)
    local parts = split(path)
    if parts[1] ~= "Workspace" then
        return nil
    end
    local node = workspace
    for index = 2, #parts do
        local name = parts[index]
        local isLeaf = index == #parts
        local className = isLeaf and leafClass or "Folder"
        if not isLeaf and index == #parts - 1 and leafClass == "ProximityPrompt" then
            className = "Part"
        end
        node = ensureChild(node, className, name)
        if node:IsA("BasePart") then
            node.Anchored = true
            node.Size = Vector3.new(4, 1, 4)
            node.Position = Vector3.new(index * 8, 5, 0)
        end
    end
    return node
end

local workspaceInterfaces = {{
{chr(10).join(workspace_lines)}
}}

local stateContracts = {{
{chr(10).join(state_lines)}
}}

for _, contract in ipairs(workspaceInterfaces) do
    local leaf = ensureWorkspacePath(contract.path, contract.leafClass)
    if leaf and leaf:IsA("ProximityPrompt") then
        leaf.ActionText = "Trigger"
        leaf.ObjectText = contract.path
        leaf.MaxActivationDistance = 12
        leaf.RequiresLineOfSight = false
        leaf.Enabled = true
    end
end

for _, contract in ipairs(stateContracts) do
    local leaf = ensureWorkspacePath(contract.path, contract.leafClass)
    if leaf and leaf:IsA("ValueBase") then
        leaf.Value = contract.before
    end
end

print("[fixture-setup] Workspace fixture initialized: {package_name}")
"""


def _build_client_script(package_name: str, interfaces: list[dict[str, Any]]) -> str:
    client_rows = []
    for item in interfaces:
        path = str(item.get("path") or "")
        if path.startswith("PlayerGui.") or path.startswith("LocalPlayer."):
            client_rows.append(
                {
                    "path": path,
                    "leafClass": _interface_leaf_class(str(item.get("controlType") or ""), str(item.get("kind") or "")),
                }
            )

    client_lines = []
    for row in client_rows:
        client_lines.append(
            "    {path = %s, leafClass = %s}," % (_lua_quote(row["path"]), _lua_quote(row["leafClass"]))
        )

    return f"""-- Auto-generated client fixture setup for {package_name}
-- Creates PlayerGui and LocalPlayer.Backpack controls from package contracts.

local Players = game:GetService("Players")
local localPlayer = Players.LocalPlayer or Players.PlayerAdded:Wait()

local function ensureChild(parent, className, name)
    local existing = parent:FindFirstChild(name)
    if existing and existing.ClassName ~= className then
        existing:Destroy()
        existing = nil
    end
    if not existing then
        existing = Instance.new(className)
        existing.Name = name
        existing.Parent = parent
    end
    return existing
end

local function split(path)
    local parts = {{}}
    for part in string.gmatch(path, "[^.]+") do
        table.insert(parts, part)
    end
    return parts
end

local function ensureClientPath(path, leafClass)
    local parts = split(path)
    if #parts < 2 then
        return nil
    end

    local root
    local startIndex

    if parts[1] == "PlayerGui" then
        root = localPlayer:WaitForChild("PlayerGui")
        startIndex = 2
    elseif parts[1] == "LocalPlayer" and parts[2] == "Backpack" then
        root = localPlayer:WaitForChild("Backpack")
        startIndex = 3
    else
        return nil
    end

    local node = root
    for index = startIndex, #parts do
        local name = parts[index]
        local isLeaf = index == #parts
        local className = "Folder"

        if isLeaf then
            className = leafClass
        elseif parts[1] == "PlayerGui" and index == startIndex then
            className = "ScreenGui"
        elseif parts[1] == "PlayerGui" then
            className = "Frame"
        end

        node = ensureChild(node, className, name)

        if node:IsA("ScreenGui") then
            node.ResetOnSpawn = false
        elseif node:IsA("Frame") then
            node.Size = UDim2.fromOffset(200, 80)
            node.BackgroundTransparency = 0.15
            node.Position = UDim2.fromOffset(20, 20)
        elseif node:IsA("TextButton") then
            node.Size = UDim2.fromOffset(180, 40)
            node.Position = UDim2.fromOffset(10, 20)
            node.Text = name
            node.AutoButtonColor = true
            node.Active = true
        elseif node:IsA("Tool") then
            node.RequiresHandle = false
            node.ToolTip = "Developer-owned fixture tool"
        end
    end

    return node
end

local clientInterfaces = {{
{chr(10).join(client_lines)}
}}

for _, contract in ipairs(clientInterfaces) do
    ensureClientPath(contract.path, contract.leafClass)
end

print("[fixture-setup] Client fixture initialized: {package_name}")
"""


def build_assets(packages_root: Path, output_root: Path) -> dict[str, Any]:
    output_root.mkdir(parents=True, exist_ok=True)

    manifest_rows = []
    for package_name in PACKAGE_ORDER:
        package_dir = packages_root / package_name
        dependencies = _json(package_dir / "DependenciesAndPrerequisites.json")
        interfaces = [item for item in _json(package_dir / "InterfaceContracts.json") if isinstance(item, dict)]
        transitions = [item for item in _json(package_dir / "StateTransitionContracts.json") if isinstance(item, dict)]

        tier_root = output_root / package_name
        tier_root.mkdir(parents=True, exist_ok=True)

        server_script = _build_server_script(package_name, interfaces, transitions)
        client_script = _build_client_script(package_name, interfaces)

        (tier_root / "ServerFixtureSetup.server.lua").write_text(server_script, encoding="utf-8")
        (tier_root / "ClientFixtureSetup.client.lua").write_text(client_script, encoding="utf-8")

        tier_manifest = {
            "schemaVersion": SCHEMA_VERSION,
            "packageName": package_name,
            "fixtureId": dependencies.get("fixtureProvenance", {}).get("fixtureId"),
            "requiredPlaceId": dependencies.get("requiredPlaceId"),
            "requiredInterfaces": dependencies.get("requiredInterfaces", []),
            "requiredStatePaths": dependencies.get("requiredStatePaths", []),
            "sourceType": dependencies.get("fixtureProvenance", {}).get("sourceType"),
            "notes": "Generated setup scripts scaffold developer-owned Studio fixture objects but do not validate gameplay/server-authority behavior.",
        }
        (tier_root / "FixtureManifest.json").write_text(
            json.dumps(tier_manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

        manifest_rows.append(tier_manifest)

    readme = """# Developer-Owned Roblox Studio Fixture Assets

These assets are generated from AI-facing contract packages and are intended to scaffold reproducible developer-owned Studio fixtures.

## Scope

- **Do:** create contract paths and controls in Workspace, PlayerGui and Backpack.
- **Do not:** treat this scaffolding as proof of live gameplay or server-authority correctness.

## How to apply per package

For each package folder in this directory:

1. In Studio, insert `ServerFixtureSetup.server.lua` into `ServerScriptService`.
2. Insert `ClientFixtureSetup.client.lua` into `StarterPlayer > StarterPlayerScripts`.
3. Start Play mode once to materialize fixture controls/state.
4. Verify paths listed in `FixtureManifest.json` exist before manual acceptance testing.

## Regeneration

```bash
python3 tools/build_dev_owned_studio_fixture_assets.py \
  --packages-root independent_ai_test_packages/ai_facing_packages \
  --output-root independent_ai_test_packages/studio_fixture_assets
```
"""

    (output_root / "README.md").write_text(readme, encoding="utf-8")

    summary = {
        "schemaVersion": SCHEMA_VERSION,
        "packagesRoot": str(packages_root),
        "outputRoot": str(output_root),
        "fixtures": manifest_rows,
    }
    (output_root / "fixture_assets_index.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packages-root", type=Path, default=Path("independent_ai_test_packages") / "ai_facing_packages")
    parser.add_argument("--output-root", type=Path, default=Path("independent_ai_test_packages") / "studio_fixture_assets")
    parser.add_argument("--report", type=Path, default=Path("build") / "final-readiness" / "studio_fixture_assets_report.json")
    args = parser.parse_args()

    summary = build_assets(args.packages_root, args.output_root)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"schemaVersion": SCHEMA_VERSION, "fixtures": len(summary.get("fixtures", []))}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
