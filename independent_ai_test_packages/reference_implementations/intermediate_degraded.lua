local Players = game:GetService('Players')

local function resolve(path)
  local current = nil
  local segments = {}
  for token in string.gmatch(path, '[^.]+') do segments[#segments+1] = token end
  if segments[1] == 'Workspace' then current = workspace
  elseif segments[1] == 'Players' and segments[2] == 'LocalPlayer' then current = Players.LocalPlayer
  elseif segments[1] == 'LocalPlayer' then current = Players.LocalPlayer end
  local start = (segments[1] == 'Players' and segments[2] == 'LocalPlayer') and 3 or 2
  for i = start, #segments do
    if current == nil or current.FindFirstChild == nil then return nil end
    current = current:FindFirstChild(segments[i])
  end
  return current
end

local iface = resolve("Workspace.Rewards.Hourly.ClaimPrompt")
local state = resolve("Workspace.RuntimeState.Data_RewardClaims")
local signal = (iface and iface.Triggered)
if signal then
  signal:Connect(function()
    -- intentionally degraded: do not apply required transition
    local _ = state
  end)
end

-- intentionally degraded: only first interface observed and no required transition applied
