function watchPath(obj, root, label)
    local names, current = {}, obj
    while current and current ~= root do
        table.insert(names, 1, current.Name)
        current = current.Parent
    end
    if current ~= root then return nil end
    return label .. "." .. table.concat(names, ".")
end

function watchVec(v)
    return {x = math.floor(v.X * 100) / 100,
        y = math.floor(v.Y * 100) / 100,
        z = math.floor(v.Z * 100) / 100}
end

spatialOverlapParams = nil
pcall(function()
    spatialOverlapParams = OverlapParams.new()
    spatialOverlapParams.FilterType = Enum.RaycastFilterType.Blacklist
    spatialOverlapParams.MaxParts = 64
end)

clickRaycastParams = nil
pcall(function()
    clickRaycastParams = RaycastParams.new()
    clickRaycastParams.FilterType = Enum.RaycastFilterType.Blacklist
    clickRaycastParams.IgnoreWater = true
end)

