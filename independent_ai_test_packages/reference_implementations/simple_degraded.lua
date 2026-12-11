local Players = game:GetService('Players')
local function resolvePath(path)
  local segments = {}
  for token in string.gmatch(path, '[^.]+') do segments[#segments+1]=token end
  local current = nil
  local start = 2
  if segments[1] == 'Workspace' then current = workspace
  elseif segments[1] == 'PlayerGui' then current = Players.LocalPlayer; start = 1
  elseif segments[1] == 'Players' and segments[2] == 'LocalPlayer' then current = Players.LocalPlayer; start = 3
  elseif segments[1] == 'LocalPlayer' then current = Players.LocalPlayer end
  for i=start,#segments do
    if current == nil or current.FindFirstChild == nil then return nil end
    current = current:FindFirstChild(segments[i])
  end
  return current
end
local iface = resolvePath("Workspace.DevOwnedFixture.ResourceSystem.Daily.ClaimPrompt")
local signal = (iface and iface.Triggered)
if signal then
  signal:Connect(function()
    -- intentionally degraded: no required state mutation
  end)
end
