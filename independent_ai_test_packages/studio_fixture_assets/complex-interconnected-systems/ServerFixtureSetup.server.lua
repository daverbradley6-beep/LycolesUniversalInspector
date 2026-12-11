-- Auto-generated fixture setup for complex-interconnected-systems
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
    local parts = {}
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

local workspaceInterfaces = {
    {path = "Workspace.DevOwnedFixture.Portals.City.TravelPrompt", leafClass = "ProximityPrompt"},
}

local stateContracts = {
    {path = "Workspace.DevOwnedFixture.Training.State.SessionsCompleted", leafClass = "IntValue", before = 40},
    {path = "Workspace.DevOwnedFixture.Portals.State.CityTravels", leafClass = "IntValue", before = 1},
    {path = "Workspace.DevOwnedFixture.Shop.State.PurchasesConfirmed", leafClass = "IntValue", before = 2},
}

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

print("[fixture-setup] Workspace fixture initialized: complex-interconnected-systems")
