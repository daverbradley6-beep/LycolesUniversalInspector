local Players = game:GetService('Players')

local function splitPath(path)
  local segments = {}
  for token in string.gmatch(path, '[^.]+') do
    segments[#segments + 1] = token
  end
  return segments
end

local function resolvePath(path)
  local segments = splitPath(path)
  if #segments == 0 then return nil end
  local current = nil
  local start = 2
  if segments[1] == 'Workspace' then
    current = workspace
  elseif segments[1] == 'PlayerGui' then
    current = Players.LocalPlayer
    start = 1
  elseif segments[1] == 'Players' and segments[2] == 'LocalPlayer' then
    current = Players.LocalPlayer
    start = 3
  elseif segments[1] == 'LocalPlayer' then
    current = Players.LocalPlayer
  else
    local ok, service = pcall(game.GetService, game, segments[1])
    if ok then current = service end
  end
  for index = start, #segments do
    if current == nil or current.FindFirstChild == nil then return nil end
    current = current:FindFirstChild(segments[index])
  end
  return current
end

local function bindOnce(signal, callback)
  if signal == nil then return end
  local callbacks = rawget(signal, '__callbacks')
  if type(callbacks) == 'table' and #callbacks > 0 then return end
  signal:Connect(callback)
end

local state_state_000_000 = resolvePath("Workspace.RuntimeState.Data_Strength")
local state_state_001_000 = resolvePath("Workspace.RuntimeState.Data_WorldIndex")
local state_state_002_000 = resolvePath("Workspace.RuntimeState.Data_ShopStage")

local iface_iface_000 = resolvePath("LocalPlayer.Backpack.Training Sword")
local signal_iface_000 = (iface_iface_000 and iface_iface_000.Activated)
bindOnce(signal_iface_000, function()
  if state_state_000_000 then state_state_000_000.Value = (state_state_000_000.Value or 0) + (1) end
end)

local iface_iface_001 = resolvePath("Workspace.WorldPortals.City.Prompt")
local signal_iface_001 = (iface_iface_001 and iface_iface_001.Triggered)
bindOnce(signal_iface_001, function()
  if state_state_001_000 then state_state_001_000.Value = (state_state_001_000.Value or 0) + (1) end
end)

local iface_iface_002 = resolvePath("PlayerGui.HUD.Shop.Confirm")
local signal_iface_002 = (iface_iface_002 and (iface_iface_002.Activated or iface_iface_002.MouseButton1Click))
bindOnce(signal_iface_002, function()
  if state_state_002_000 then state_state_002_000.Value = (state_state_002_000.Value or 0) + (1) end
end)
