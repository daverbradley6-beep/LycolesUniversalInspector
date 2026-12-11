-- Auto-generated client fixture setup for complex-interconnected-systems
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
    local parts = {}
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

local clientInterfaces = {
    {path = "LocalPlayer.Backpack.DevOwnedTrainingTool", leafClass = "Tool"},
    {path = "PlayerGui.DevOwnedFixtureHUD.Shop.ConfirmButton", leafClass = "TextButton"},
}

for _, contract in ipairs(clientInterfaces) do
    ensureClientPath(contract.path, contract.leafClass)
end

print("[fixture-setup] Client fixture initialized: complex-interconnected-systems")
