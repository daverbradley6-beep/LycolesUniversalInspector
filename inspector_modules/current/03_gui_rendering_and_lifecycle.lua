local function create(className, properties, parent)
    local item = Instance.new(className)
    for key, value in pairs(properties) do
        item[key] = value
    end
    item.Parent = parent
    return item
end

THEME_SCHEMA_VERSION = 1
THEME_CONFIG_FOLDER = "LycolesInspector"
THEME_CONFIG_SUBFOLDER = "LycolesInspector/settings"
THEME_CONFIG_PATH = "LycolesInspector/settings/theme.json"
THEME_PRESETS = {
    Graphite = {
        backgroundShade = 36, surfaceShade = 48, cardShade = 58, elevatedShade = 68,
        buttonShade = 74, borderBrightness = 86, borderOpacity = 0.45,
        cornerRadius = 8, textBrightness = 242, textSecondaryBrightness = 193,
        textScale = 1.0, uiScale = 1.0, buttonHoverBrightness = 10,
    },
    Slate = {
        backgroundShade = 44, surfaceShade = 58, cardShade = 70, elevatedShade = 78,
        buttonShade = 84, borderBrightness = 102, borderOpacity = 0.38,
        cornerRadius = 8, textBrightness = 240, textSecondaryBrightness = 198,
        textScale = 1.0, uiScale = 1.0, buttonHoverBrightness = 9,
    },
    Silver = {
        backgroundShade = 66, surfaceShade = 86, cardShade = 104, elevatedShade = 120,
        buttonShade = 134, borderBrightness = 162, borderOpacity = 0.32,
        cornerRadius = 8, textBrightness = 246, textSecondaryBrightness = 214,
        textScale = 1.0, uiScale = 1.0, buttonHoverBrightness = 8,
    },
}
THEME_DEFAULT_PRESET = "Graphite"
THEME_ACTIVE = {}
THEME_REGISTRY = {}
THEME_PANE_REGISTRY = {}
THEME_BASE_TEXT_SIZE = {}
THEME_BUTTON_HOVER_BINDINGS = {}
THEME_LAST_SAVE_MESSAGE = "Theme persistence unavailable"
THEME_STATUS_LABEL = nil
THEME_PANEL_SCALE = nil
THEME_SELECTED_TAB = "inspector"

function themeClamp(value, minimum, maximum)
    local n = tonumber(value)
    if not n then return minimum end
    if n < minimum then return minimum end
    if n > maximum then return maximum end
    return n
end

function themeShade(brightness)
    local v = math.floor(themeClamp(brightness, 0, 255) + 0.5)
    return Color3.fromRGB(v, v, v)
end

function themeCopyTable(source)
    local out = {}
    for k, v in pairs(source or {}) do
        out[k] = v
    end
    return out
end

function themePresetNames()
    return {"Graphite", "Slate", "Silver", "Custom"}
end

function themeNormalize(raw)
    local base = themeCopyTable(THEME_PRESETS[THEME_DEFAULT_PRESET])
    local incoming = type(raw) == "table" and raw or {}
    base.backgroundShade = themeClamp(incoming.backgroundShade or base.backgroundShade, 0, 255)
    base.surfaceShade = themeClamp(incoming.surfaceShade or base.surfaceShade, 0, 255)
    base.cardShade = themeClamp(incoming.cardShade or base.cardShade, 0, 255)
    base.elevatedShade = themeClamp(incoming.elevatedShade or base.elevatedShade, 0, 255)
    base.buttonShade = themeClamp(incoming.buttonShade or base.buttonShade, 0, 255)
    base.borderBrightness = themeClamp(incoming.borderBrightness or base.borderBrightness, 0, 255)
    base.borderOpacity = themeClamp(incoming.borderOpacity or base.borderOpacity, 0.05, 1.0)
    base.cornerRadius = themeClamp(incoming.cornerRadius or base.cornerRadius, 0, 24)
    base.textBrightness = themeClamp(incoming.textBrightness or base.textBrightness, 110, 255)
    base.textSecondaryBrightness = themeClamp(incoming.textSecondaryBrightness or base.textSecondaryBrightness, 90, 255)
    base.textScale = themeClamp(incoming.textScale or base.textScale, 0.7, 1.35)
    base.uiScale = themeClamp(incoming.uiScale or base.uiScale, 0.85, 1.25)
    base.buttonHoverBrightness = themeClamp(incoming.buttonHoverBrightness or base.buttonHoverBrightness, 0, 40)
    base.preset = type(incoming.preset) == "string" and incoming.preset or THEME_DEFAULT_PRESET
    return base
end

function themePalette()
    local t = THEME_ACTIVE
    return {
        background = themeShade(t.backgroundShade),
        surface = themeShade(t.surfaceShade),
        card = themeShade(t.cardShade),
        elevated = themeShade(t.elevatedShade),
        button = themeShade(t.buttonShade),
        border = themeShade(t.borderBrightness),
        text = themeShade(t.textBrightness),
        textSecondary = themeShade(t.textSecondaryBrightness),
        highlight = themeShade(themeClamp(t.textBrightness + 6, 0, 255)),
    }
end

function themeBrightnessDelta(color, delta)
    local function c(v)
        return themeClamp(math.floor((v * 255) + delta + 0.5), 0, 255)
    end
    return Color3.fromRGB(c(color.R), c(color.G), c(color.B))
end

function themeEnsureCorner(instance)
    local corner = instance:FindFirstChild("ThemeCorner")
    if not corner then
        corner = Instance.new("UICorner")
        corner.Name = "ThemeCorner"
        corner.Parent = instance
    end
    corner.CornerRadius = UDim.new(0, math.floor(themeClamp(THEME_ACTIVE.cornerRadius, 0, 24) + 0.5))
end

function themeEnsureStroke(instance)
    local stroke = instance:FindFirstChild("ThemeStroke")
    if not stroke then
        stroke = Instance.new("UIStroke")
        stroke.Name = "ThemeStroke"
        stroke.ApplyStrokeMode = Enum.ApplyStrokeMode.Border
        stroke.Parent = instance
    end
    local palette = themePalette()
    stroke.Color = palette.border
    stroke.Thickness = 1
    stroke.Transparency = 1 - themeClamp(THEME_ACTIVE.borderOpacity, 0.05, 1.0)
end

function themeRegister(instance, spec)
    if not instance or type(spec) ~= "table" then return end
    THEME_REGISTRY[#THEME_REGISTRY + 1] = {instance = instance, spec = spec}
    if spec.paneKey then THEME_PANE_REGISTRY[spec.paneKey] = instance end
    if (instance:IsA("TextLabel") or instance:IsA("TextButton") or instance:IsA("TextBox"))
        and THEME_BASE_TEXT_SIZE[instance] == nil then
        THEME_BASE_TEXT_SIZE[instance] = instance.TextSize
    end
    if spec.corner then themeEnsureCorner(instance) end
    if spec.stroke then themeEnsureStroke(instance) end
    if spec.hover and instance:IsA("TextButton") and not THEME_BUTTON_HOVER_BINDINGS[instance] then
        local hoverSpec = spec
        local enterConn = instance.MouseEnter:Connect(function()
            local palette = themePalette()
            local token = hoverSpec.hoverToken or hoverSpec.bgToken or "button"
            local base = palette[token] or palette.button
            instance.BackgroundColor3 = themeBrightnessDelta(base, THEME_ACTIVE.buttonHoverBrightness)
        end)
        local leaveConn = instance.MouseLeave:Connect(function()
            themeApply()
        end)
        THEME_BUTTON_HOVER_BINDINGS[instance] = {enter = enterConn, leave = leaveConn}
    end
end

function themeApplyToInstance(instance, spec, palette)
    if not instance or not instance.Parent then return end
    if spec.corner then themeEnsureCorner(instance) end
    if spec.stroke then themeEnsureStroke(instance) end
    if spec.bgToken and instance:IsA("GuiObject") then
        instance.BackgroundColor3 = palette[spec.bgToken] or instance.BackgroundColor3
    end
    if spec.textToken and (instance:IsA("TextLabel") or instance:IsA("TextButton") or instance:IsA("TextBox")) then
        instance.TextColor3 = palette[spec.textToken] or instance.TextColor3
    end
    if instance:IsA("TextBox") then
        instance.PlaceholderColor3 = palette.textSecondary
    end
    if instance:IsA("GuiObject") and spec.noBorder then
        instance.BorderSizePixel = 0
    end
    if (instance:IsA("TextLabel") or instance:IsA("TextButton") or instance:IsA("TextBox"))
        and THEME_BASE_TEXT_SIZE[instance] ~= nil then
        instance.TextSize = math.floor(THEME_BASE_TEXT_SIZE[instance] * themeClamp(THEME_ACTIVE.textScale, 0.7, 1.35) + 0.5)
    end
end

function themeRefreshTabVisuals()
    local palette = themePalette()
    local selected = THEME_SELECTED_TAB or "inspector"
    if inspectorTab then inspectorTab.BackgroundColor3 = (selected == "inspector") and palette.elevated or palette.button end
    if settingsTab then settingsTab.BackgroundColor3 = (selected == "settings") and palette.elevated or palette.button end
    if generatedScriptTab then generatedScriptTab.BackgroundColor3 = (selected == "generated") and palette.elevated or palette.button end
end

function themeApply()
    local palette = themePalette()
    for _, entry in ipairs(THEME_REGISTRY) do
        themeApplyToInstance(entry.instance, entry.spec, palette)
    end
    themeRefreshTabVisuals()
    if THEME_PANEL_SCALE then
        THEME_PANEL_SCALE.Scale = themeClamp(THEME_ACTIVE.uiScale, 0.85, 1.25)
    end
    if THEME_STATUS_LABEL and THEME_STATUS_LABEL.Parent then
        THEME_STATUS_LABEL.TextColor3 = palette.textSecondary
    end
    if type(refreshInspectionLifecycleUi)=="function" then
        refreshInspectionLifecycleUi()
    end
end

function themeApplyPreset(presetName)
    local selected = tostring(presetName or THEME_DEFAULT_PRESET)
    if selected ~= "Custom" and THEME_PRESETS[selected] then
        THEME_ACTIVE = themeNormalize(themeCopyTable(THEME_PRESETS[selected]))
        THEME_ACTIVE.preset = selected
    elseif selected == "Custom" then
        THEME_ACTIVE.preset = "Custom"
    end
    themeApply()
end

function themePersistenceSupported()
    return type(readfile) == "function" and type(writefile) == "function" and type(makefolder) == "function"
end

function themeLoadFromDisk()
    if not themePersistenceSupported() then
        THEME_LAST_SAVE_MESSAGE = "Theme persistence unavailable in this executor"
        return false, "unsupported"
    end
    if type(isfile) == "function" and not isfile(THEME_CONFIG_PATH) then
        return false, "missing"
    end
    local okRead, body = pcall(readfile, THEME_CONFIG_PATH)
    if not okRead then
        local message = tostring(body)
        local lower = message:lower()
        if lower:find("not found", 1, true)
            or lower:find("no such", 1, true)
            or lower:find("exist", 1, true) then
            return false, "missing"
        end
        return false, message
    end
    local okDecode, payload = pcall(function() return HttpService:JSONDecode(body) end)
    if not okDecode or type(payload) ~= "table" then
        THEME_LAST_SAVE_MESSAGE = "Theme file is malformed; defaults restored"
        return false, "malformed"
    end
    local loaded = payload.theme or payload
    THEME_ACTIVE = themeNormalize(loaded)
    if not THEME_PRESETS[THEME_ACTIVE.preset or ""] then THEME_ACTIVE.preset = "Custom" end
    return true, "loaded"
end

function themeSaveToDisk()
    if not themePersistenceSupported() then
        THEME_LAST_SAVE_MESSAGE = "Theme persistence unavailable in this executor"
        return false, "unsupported"
    end
    pcall(makefolder, THEME_CONFIG_FOLDER)
    pcall(makefolder, THEME_CONFIG_SUBFOLDER)
    local payload = {
        schemaVersion = THEME_SCHEMA_VERSION,
        savedAt = os.date("!%Y-%m-%dT%H:%M:%SZ"),
        theme = themeNormalize(THEME_ACTIVE),
    }
    local okEncode, body = pcall(function() return HttpService:JSONEncode(payload) end)
    if not okEncode then
        THEME_LAST_SAVE_MESSAGE = "Theme encode failed"
        return false, tostring(body)
    end
    local okWrite, err = pcall(writefile, THEME_CONFIG_PATH, body)
    if not okWrite then
        THEME_LAST_SAVE_MESSAGE = "Theme save failed"
        return false, tostring(err)
    end
    THEME_LAST_SAVE_MESSAGE = "Theme saved to " .. THEME_CONFIG_PATH
    return true, "saved"
end

THEME_ACTIVE = themeNormalize(themeCopyTable(THEME_PRESETS[THEME_DEFAULT_PRESET]))


local panel = create("Frame", {
    Size = UDim2.fromOffset(510, 460),
    Position = UDim2.new(0.5, -255, 0.5, -220),
    BackgroundColor3 = Color3.fromRGB(55, 55, 55),
    BorderColor3 = Color3.new(0, 0, 0),
    BorderSizePixel = 0,
    Active = true,
    ClipsDescendants = true
}, gui)

headerBackground = create("Frame", {
    Name = "HeaderBackground", Size = UDim2.new(1, 0, 0, 48),
    BackgroundColor3 = Color3.fromRGB(80, 80, 80), BorderSizePixel = 0,
    ZIndex = 4
}, panel)
titleLabel = create("TextLabel", {
    Text = "Lycoles Universal Inspector v" .. VERSION,
    Size = UDim2.fromOffset(320, 48), Position = UDim2.fromOffset(10, 0), BackgroundTransparency = 1,
    TextXAlignment = Enum.TextXAlignment.Left,
    TextTruncate = Enum.TextTruncate.AtEnd,
    TextColor3 = Color3.new(1, 1, 1),
    TextSize = 18,
    Font = Enum.Font.GothamBold,
    ZIndex = 5
}, panel)

runtimeDiagnostics.label = create("TextLabel", {
    Name = "RuntimeDiagnosticLabel",
    Text = "Runtime: boot",
    Size = UDim2.fromOffset(170, 20),
    Position = UDim2.fromOffset(332, 4),
    BackgroundTransparency = 1,
    TextXAlignment = Enum.TextXAlignment.Right,
    TextTruncate = Enum.TextTruncate.AtEnd,
    TextColor3 = Color3.fromRGB(210, 210, 210),
    TextSize = 11,
    Font = Enum.Font.Gotham,
    ZIndex = 6
}, panel)
pushRuntimeStage("gui-created", "panel-header")


local function button(label, x)
    return create("TextButton", {
        Text = label,
        Size = UDim2.fromOffset(110, 38),
        Position = UDim2.fromOffset(x, 56),
        BackgroundColor3 = Color3.fromRGB(105, 105, 105),
        BorderColor3 = Color3.new(0, 0, 0),
        BorderSizePixel = 0,
        TextColor3 = Color3.new(1, 1, 1),
        TextSize = 13,
        TextTruncate = Enum.TextTruncate.AtEnd,
        TextWrapped = false,
        Active = true,
        ZIndex = 4
    }, panel)
end

inspectorTab = create("TextButton", {
    Name = "InspectorTab", Text = "Inspector",
    Size = UDim2.fromOffset(158, 28), Position = UDim2.fromOffset(8, 52),
    BackgroundColor3 = Color3.fromRGB(48, 116, 150),
    TextColor3 = Color3.new(1, 1, 1), TextSize = 11, ZIndex = 6,
    TextTruncate = Enum.TextTruncate.AtEnd
}, panel)
settingsTab = create("TextButton", {
    Name = "SettingsTab", Text = "Settings",
    Size = UDim2.fromOffset(158, 28), Position = UDim2.fromOffset(170, 52),
    BackgroundColor3 = Color3.fromRGB(95, 95, 95),
    TextColor3 = Color3.new(1, 1, 1), TextSize = 11, ZIndex = 6,
    TextTruncate = Enum.TextTruncate.AtEnd
}, panel)
generatedScriptTab = create("TextButton", {
    Name = "GeneratorTab", Text = "Generator",
    Size = UDim2.fromOffset(158, 28), Position = UDim2.fromOffset(332, 52),
    BackgroundColor3 = Color3.fromRGB(95, 95, 95),
    TextColor3 = Color3.new(1, 1, 1), TextSize = 11, ZIndex = 6,
    TextTruncate = Enum.TextTruncate.AtEnd
}, panel)

local tabContentArea = create("Frame", {
    Name = "TabContentArea", Size = UDim2.fromOffset(498, 356),
    Position = UDim2.fromOffset(6, 84), BackgroundColor3 = Color3.fromRGB(45, 48, 54),
    BorderColor3 = Color3.new(0, 0, 0), BorderSizePixel = 2, ZIndex = 2
}, panel)
inspectorPane = create("ScrollingFrame", {
    Name = "InspectorPane", Size = UDim2.new(1, 0, 1, 0), Position = UDim2.fromOffset(0, 0),
    BackgroundTransparency = 1, BorderSizePixel = 0, Visible = true,
    CanvasSize = UDim2.fromOffset(0, 420), ScrollBarThickness = 6, ScrollingDirection = Enum.ScrollingDirection.Y,
    AutomaticCanvasSize = Enum.AutomaticSize.None, ZIndex = 3
}, tabContentArea)
capturePane = create("ScrollingFrame", {
    Name = "CapturePane", Size = UDim2.new(1, 0, 1, 0), Position = UDim2.fromOffset(0, 0),
    BackgroundTransparency = 1, BorderSizePixel = 0, Visible = false,
    CanvasSize = UDim2.fromOffset(0, 520), ScrollBarThickness = 6, ScrollingDirection = Enum.ScrollingDirection.Y,
    AutomaticCanvasSize = Enum.AutomaticSize.None, ZIndex = 3
}, tabContentArea)
automationPane = create("ScrollingFrame", {
    Name = "AutomationPane", Size = UDim2.new(1, 0, 1, 0), Position = UDim2.fromOffset(0, 0),
    BackgroundTransparency = 1, BorderSizePixel = 0, Visible = false,
    CanvasSize = UDim2.fromOffset(0, 420), ScrollBarThickness = 6, ScrollingDirection = Enum.ScrollingDirection.Y,
    AutomaticCanvasSize = Enum.AutomaticSize.None, ZIndex = 3
}, tabContentArea)
settingsPane = create("ScrollingFrame", {
    Name = "SettingsPane", Size = UDim2.new(1, 0, 1, 0), Position = UDim2.fromOffset(0, 0),
    BackgroundTransparency = 1, BorderSizePixel = 0, Visible = false,
    CanvasSize = UDim2.fromOffset(0, 980), ScrollBarThickness = 6, ScrollingDirection = Enum.ScrollingDirection.Y,
    AutomaticCanvasSize = Enum.AutomaticSize.None, ZIndex = 3
}, tabContentArea)

-- Draggable panel and compact minimised launcher.
local UserInputService = game:GetService("UserInputService")
local GuiService = game:GetService("GuiService")
local dragging = false
local dragStart, panelStart
local header = panel:FindFirstChildOfClass("TextLabel")
local dragInput = nil
if header then
    header.Active = true
    header.InputChanged:Connect(function(input)
        if input.UserInputType == Enum.UserInputType.MouseMovement or input.UserInputType == Enum.UserInputType.Touch then
            dragInput = input
        end
    end)
    header.InputBegan:Connect(function(input)
        if input.UserInputType == Enum.UserInputType.MouseButton1
            or input.UserInputType == Enum.UserInputType.Touch then
            dragging = true
            dragStart = input.Position
            panelStart = panel.Position
        end
    end)
end
local dragEndConnection = UserInputService.InputEnded:Connect(function(input)
    if input.UserInputType == Enum.UserInputType.MouseButton1
        or input.UserInputType == Enum.UserInputType.Touch then
        dragging = false
    end
end)
local dragMoveConnection = UserInputService.InputChanged:Connect(function(input)
    if not dragging or not dragStart then return end
    if input ~= dragInput and input.UserInputType ~= Enum.UserInputType.Touch then return end
    if input.UserInputType ~= Enum.UserInputType.MouseMovement
        and input.UserInputType ~= Enum.UserInputType.Touch then return end
    local delta = input.Position - dragStart
    panel.Position = UDim2.new(
        panelStart.X.Scale, panelStart.X.Offset + delta.X,
        panelStart.Y.Scale, panelStart.Y.Offset + delta.Y
    )
end)
local minimise = create("TextButton", {
    Name = "Minimise", Text = "_",
    Size = UDim2.fromOffset(36, 30),
    Position = UDim2.new(1, -42, 0, 9),
    BackgroundColor3 = Color3.fromRGB(100, 100, 100),
    TextColor3 = Color3.new(1, 1, 1),
    TextSize = 20, ZIndex = 3
}, panel)
local mini = create("TextButton", {
    Name = "RestoreInspector",
    Text = "Lycoles +",
    Size = UDim2.fromOffset(115, 36),
    Position = UDim2.new(0, 15, 0, 100),
    BackgroundColor3 = Color3.fromRGB(55, 55, 55),
    TextColor3 = Color3.new(1, 1, 1),
    TextSize = 14,
    Visible = false,
    Active = true
}, gui)
minimise.MouseButton1Click:Connect(function()
    if generationUi.ready and generationUi.hideAllWindows then
        generationUi.hideAllWindows()
    else
        panel.Visible = false
        mini.Visible = true
    end
end)
mini.MouseButton1Click:Connect(function()
    if generationUi.ready and generationUi.restoreWindows then
        generationUi.restoreWindows()
    else
        mini.Visible = false
        panel.Visible = true
    end
end)

local scan = button("SCAN", 12)
local copy = button("COPY JSON", 136)
local save = button("SAVE REPORT", 260)
downloadAiReport = button("DOWNLOAD AI REPORT", 384)
local close = button("CLOSE", 508)
local watchToggle = create("TextButton", {
    Text = "WATCH: ON", Size = UDim2.fromOffset(116, 28),
    Position = UDim2.fromOffset(384, 104),
    BackgroundColor3 = Color3.fromRGB(85, 105, 85),
    TextColor3 = Color3.new(1, 1, 1), TextSize = 12
}, panel)

local interactionToggle = create("TextButton", {
    Text = "INTERACT: OFF", Size = UDim2.fromOffset(116, 26),
    Position = UDim2.fromOffset(384, 136),
    BackgroundColor3 = Color3.fromRGB(85, 85, 105),
    TextColor3 = Color3.new(1, 1, 1), TextSize = 11
}, panel)

local status = create("TextLabel", {
    Text = "Ready",
    Size = UDim2.fromOffset(365, 54),
    Position = UDim2.fromOffset(12, 101),
    BackgroundTransparency = 1,
    TextColor3 = Color3.new(1, 1, 1),
    TextSize = 14,
    TextWrapped = true,
    TextXAlignment = Enum.TextXAlignment.Left
}, panel)

local queueLabel = create("TextLabel", {
    Text = "New: 0 | Changed: 0 | Sent: 0 | Skipped: 0",
    Size = UDim2.fromOffset(484, 18),
    Position = UDim2.fromOffset(12, 328),
    BackgroundTransparency = 1,
    TextColor3 = Color3.fromRGB(190, 230, 190),
    TextSize = 12,
    TextXAlignment = Enum.TextXAlignment.Left
}, panel)

enforceEvidenceQueueBounds = function(reason)
    local diagnostics=uploadState.queueDiagnostics
    while changeCount>LIMITS.maxPendingChangeQueue do
        table.remove(changeQueue,1)
        changeCount=changeCount-1
        diagnostics.changeQueueDropped=diagnostics.changeQueueDropped+1
        diagnostics.evidenceLossPossible=true
        diagnostics.lastOverflowReason=tostring(reason or "change-queue-capacity")
        diagnostics.lastOverflowAt=os.date("!%Y-%m-%dT%H:%M:%SZ")
    end
    while watchCount>LIMITS.maxPendingWatchQueue do
        local removedPath=nil
        for path,_ in pairs(watchQueue) do removedPath=path break end
        if not removedPath then watchCount=0 break end
        watchQueue[removedPath]=nil
        watchSeen[removedPath]=nil
        watchCount=watchCount-1
        diagnostics.watchQueueDropped=diagnostics.watchQueueDropped+1
        diagnostics.evidenceLossPossible=true
        diagnostics.lastOverflowReason=tostring(reason or "watch-queue-capacity")
        diagnostics.lastOverflowAt=os.date("!%Y-%m-%dT%H:%M:%SZ")
    end
end

local function refreshQueue()
    enforceEvidenceQueueBounds("queue-refresh")
    local diagnostics=uploadState.queueDiagnostics
    queueLabel.Text = "New: " .. watchCount .. " | Changed: " .. changeCount
        .. " | Sent: " .. (watchUploaded + changeUploaded)
        .. " | Skipped: " .. watchSkippedCharacters
        .. " | Dropped: " .. tostring(diagnostics.changeQueueDropped+diagnostics.watchQueueDropped)
end

local output = create("ScrollingFrame", {
    Name = "InspectionOutputViewport",
    Size = UDim2.fromOffset(360, 164),
    Position = UDim2.fromOffset(12, 164),
    BackgroundColor3 = Color3.fromRGB(35, 35, 35),
    BorderSizePixel = 0,
    CanvasSize = UDim2.fromOffset(0, 0),
    AutomaticCanvasSize = Enum.AutomaticSize.Y,
    ScrollingDirection = Enum.ScrollingDirection.Y,
    ScrollBarThickness = 6,
    Active = true,
    ClipsDescendants = true,
}, panel)
outputText = create("TextLabel", {
    Name = "InspectionOutputText",
    Text = "",
    Size = UDim2.new(1, -12, 0, 0),
    AutomaticSize = Enum.AutomaticSize.Y,
    BackgroundTransparency = 1,
    TextColor3 = Color3.new(1, 1, 1),
    TextSize = 12,
    Font = Enum.Font.Code,
    TextWrapped = true,
    TextXAlignment = Enum.TextXAlignment.Left,
    TextYAlignment = Enum.TextYAlignment.Top,
    ClipsDescendants = true,
    ZIndex = 5,
}, output)
local function estimateOutputLineCount(text, availableWidth)
    local maxCharsPerLine = math.max(24, math.floor((availableWidth or 320) / 6))
    local count = 0
    for rawLine in tostring(text or ""):gmatch("([^\n]*)\n?") do
        local segmentLength = #tostring(rawLine)
        count = count + math.max(1, math.ceil(segmentLength / maxCharsPerLine))
    end
    if count <= 0 then count = 1 end
    return count
end
local function refreshOutputViewportLayout()
    local width = math.max(140, ((output.AbsoluteSize and output.AbsoluteSize.X) or 360) - 12)
    local measuredHeight = 0
    if outputText.TextBounds and type(outputText.TextBounds.Y) == "number" then
        measuredHeight = outputText.TextBounds.Y
    end
    if measuredHeight <= 0 then
        measuredHeight = estimateOutputLineCount(outputText.Text, width) * (outputText.TextSize + 2)
    end
    local targetHeight = math.max(18, math.floor(measuredHeight + 8))
    outputText.Size = UDim2.new(1, -12, 0, targetHeight)
    output.CanvasSize = UDim2.fromOffset(0, targetHeight + 6)
end
WORKFLOW_HELPERS.applyOutputText = function(text)
    local atBottom = output.CanvasPosition.Y + output.AbsoluteSize.Y
        >= output.CanvasSize.Y.Offset - 12
    outputText.Text = tostring(text or "")
    refreshOutputViewportLayout()
    task.defer(function()
        if output.Parent then
            refreshOutputViewportLayout()
            if atBottom then
                output.CanvasPosition = Vector2.new(0, math.max(0, output.CanvasSize.Y.Offset - output.AbsoluteSize.Y))
            end
        end
    end)
end
setOutputText = function(text)
    runtimeDiagnostics.outputPinnedText = tostring(text or "")
    if runtimeDiagnostics.outputRender then
        runtimeDiagnostics.outputRender()
    else
        WORKFLOW_HELPERS.applyOutputText(runtimeDiagnostics.outputPinnedText)
    end
end

local config = create("Frame", {
    Name = "Delivery",
    Size = UDim2.fromOffset(510, 92),
    Position = UDim2.fromOffset(0, 352),
    BackgroundColor3 = Color3.fromRGB(55, 55, 55),
    BorderColor3 = Color3.new(0, 0, 0),
    BorderSizePixel = 2
}, panel)

local url = create("TextBox", {
    Size = UDim2.fromOffset(484, 30),
    Position = UDim2.fromOffset(12, 7),
    PlaceholderText = "HTTPS receiver URL ending /ingest/KEY",
    Text = endpoint,
    ClearTextOnFocus = false,
    TextSize = 12,
    TextTruncate = Enum.TextTruncate.AtEnd,
    TextXAlignment = Enum.TextXAlignment.Left,
    TextColor3 = Color3.new(1, 1, 1),
    BackgroundColor3 = Color3.fromRGB(35, 35, 35)
}, config)

local send = create("TextButton", {
    Name = "FinishGenerateButton",
    Size = UDim2.fromOffset(278, 40),
    Position = UDim2.fromOffset(14, 52),
    Text = "FINISH INSPECTION & GENERATE SCRIPT",
    TextColor3 = Color3.new(1, 1, 1),
    TextTruncate = Enum.TextTruncate.AtEnd,
    TextWrapped = false,
    BackgroundColor3 = Color3.fromRGB(48, 116, 150),
    BorderSizePixel = 2
}, config)

local automatic = create("TextButton", {
    Name = "OpenGeneratorButton",
    Size = UDim2.fromOffset(226, 40),
    Position = UDim2.fromOffset(234, 52),
    Text = "OPEN GENERATOR",
    TextColor3 = Color3.new(1, 1, 1),
    TextTruncate = Enum.TextTruncate.AtEnd,
    TextWrapped = false,
    BackgroundColor3 = Color3.fromRGB(72, 92, 116),
    BorderSizePixel = 2
}, config)

copyAiReportLink = create("TextButton", {
    Name = "CopyAiReportLinkButton",
    Size = UDim2.fromOffset(146, 40),
    Position = UDim2.fromOffset(314, 98),
    Text = "COPY REPORT LINK",
    TextColor3 = Color3.fromRGB(190, 190, 190),
    TextTruncate = Enum.TextTruncate.AtEnd,
    TextWrapped = false,
    BackgroundColor3 = Color3.fromRGB(68, 68, 68),
    BorderSizePixel = 2,
    Active = false,
    AutoButtonColor = false
}, config)

local generatedScriptPane = create("ScrollingFrame", {
    Name = "GeneratedScriptPane", Size = UDim2.new(1, 0, 1, 0),
    Position = UDim2.fromOffset(0, 0), BackgroundColor3 = Color3.fromRGB(45, 48, 54),
    BorderSizePixel = 0, Visible = false, ZIndex = 3,
    CanvasSize = UDim2.fromOffset(0, 440), ScrollBarThickness = 6,
    ScrollingDirection = Enum.ScrollingDirection.Y, AutomaticCanvasSize = Enum.AutomaticSize.None
}, tabContentArea)
create("TextLabel", {
    Text = "Request an evidence-grounded client utility",
    Size = UDim2.fromOffset(486, 30), Position = UDim2.fromOffset(12, 10),
    BackgroundTransparency = 1, TextColor3 = Color3.new(1, 1, 1),
    TextXAlignment = Enum.TextXAlignment.Left, TextSize = 15, ZIndex = 8
}, generatedScriptPane)
local featureRequestInput = create("TextBox", {
    Name = "FeatureRequest", Text = "",
    PlaceholderText = "Describe the client-visible capability to generate",
    Size = UDim2.fromOffset(486, 72), Position = UDim2.fromOffset(12, 46),
    BackgroundColor3 = Color3.fromRGB(30, 33, 39), TextColor3 = Color3.new(1, 1, 1),
    PlaceholderColor3 = Color3.fromRGB(165, 172, 180), TextSize = 13,
    TextWrapped = true, MultiLine = true, ClearTextOnFocus = false,
    TextXAlignment = Enum.TextXAlignment.Left, TextYAlignment = Enum.TextYAlignment.Top,
    ZIndex = 8
}, generatedScriptPane)
local produceScript = create("TextButton", {
    Name = "ProduceScript", Text = "PRODUCE SCRIPT",
    Size = UDim2.fromOffset(180, 38), Position = UDim2.fromOffset(12, 128),
    BackgroundColor3 = Color3.fromRGB(48, 116, 150), TextColor3 = Color3.new(1, 1, 1),
    TextSize = 13, ZIndex = 8
}, generatedScriptPane)
local loadGeneratedResult = create("TextButton", {
    Name = "LoadGeneratedResult", Text = "LOAD RESULT",
    Size = UDim2.fromOffset(180, 38), Position = UDim2.fromOffset(204, 128),
    BackgroundColor3 = Color3.fromRGB(72, 92, 116), TextColor3 = Color3.new(1, 1, 1),
    TextSize = 13, ZIndex = 8
}, generatedScriptPane)

local generatedStatus = create("TextLabel", {
    Name = "GenerationStatus",
    Text = "No generated script is loaded. Enter a request to capture it with the next full scan.\n\nGeneration and static validation run offline from complete numbered parts. Gameplay remains unverified.",
    Size = UDim2.fromOffset(486, 112), Position = UDim2.fromOffset(12, 176),
    BackgroundTransparency = 1, TextColor3 = Color3.fromRGB(215, 224, 232),
    TextWrapped = true, TextXAlignment = Enum.TextXAlignment.Left,
    TextYAlignment = Enum.TextYAlignment.Top, TextSize = 13, ZIndex = 8
}, generatedScriptPane)
local generatedCodeOutput = create("TextBox", {
    Name = "GeneratedCodeOutput", Text = "-- Generated Luau becomes available only after offline compilation and validation.",
    Size = UDim2.fromOffset(486, 78), Position = UDim2.fromOffset(12, 302),
    BackgroundColor3 = Color3.fromRGB(30, 33, 39), TextColor3 = Color3.fromRGB(180, 190, 198),
    TextSize = 11, Font = Enum.Font.Code, TextWrapped = true, MultiLine = true,
    TextEditable = false, TextXAlignment = Enum.TextXAlignment.Left,
    TextYAlignment = Enum.TextYAlignment.Top, ZIndex = 8
}, generatedScriptPane)
scan.Parent = inspectorPane
downloadAiReport.Parent = inspectorPane
status.Parent = inspectorPane
queueLabel.Parent = inspectorPane
output.Parent = inspectorPane
-- Delivery and generation controls remain wired internally for fallback compatibility,
-- but are intentionally not parented into the simplified Inspector tab.
copy.Parent = nil
save.Parent = nil
close.Parent = nil
config.Parent = nil
send.Parent = nil
automatic.Parent = nil
copyAiReportLink.Parent = nil
watchToggle.Parent = nil
interactionToggle.Parent = nil

scan.Text = "START SCAN"
scan.BackgroundColor3 = Color3.fromRGB(55, 125, 75)
scan.Size = UDim2.fromOffset(236, 38)

refreshInspectionLifecycleUi = function(message)
    local active = uploadState.inspectionActive == true
    scan.Text = active and "STOP SCAN" or "START SCAN"
    scan.BackgroundColor3 = active
        and Color3.fromRGB(150, 58, 58)
        or Color3.fromRGB(55, 125, 75)
    if message then
        status.Text = tostring(message)
        local eventLine = os.date("!%H:%M:%S") .. " [status] " .. tostring(message)
        runtimeDiagnostics.outputEvents[#runtimeDiagnostics.outputEvents + 1] = eventLine
        while #runtimeDiagnostics.outputEvents > (runtimeDiagnostics.outputMaxLines or 220) do
            table.remove(runtimeDiagnostics.outputEvents, 1)
        end
        if runtimeDiagnostics.outputRender then runtimeDiagnostics.outputRender() end
    end
end

WORKFLOW_HELPERS.renderInspectorOutput = function()
    if type(WORKFLOW_HELPERS.applyOutputText) ~= "function" then return end
    local diagnostics = uploadState.queueDiagnostics or {}
    local dropped = (diagnostics.changeQueueDropped or 0) + (diagnostics.watchQueueDropped or 0)
    local observerState = "OFF"
    if interactionObserveEnabled then
        if observerStats.inputBindingReady and observerStats.sweepCompleted then
            observerState = "ON-ACTIVE"
        elseif observerStats.lastSweepError then
            observerState = "ON-UNSUPPORTED"
        elseif observerStats.inputBindingReady then
            observerState = "ON-BINDING"
        else
            observerState = "ON-INIT"
        end
    end
    local reportPrep = "awaiting scan"
    if running then
        reportPrep = "collecting and packaging"
    elseif pendingParts and #pendingParts > 0 then
        reportPrep = "prepared " .. tostring(#pendingParts) .. " part(s)"
    end
    local exportStage = "idle"
    if type(aiReportExportState) == "table" then
        if aiReportExportState.inProgress then
            exportStage = tostring(aiReportExportState.lastStage or "in-progress")
        elseif aiReportExportState.lastStage then
            exportStage = tostring(aiReportExportState.lastStage)
        end
    end
    local statusLine = tostring(status.Text or ""):gsub("[\r\n]+", " | ")
    local lines = {
        "Inspector Output",
        "- Lifecycle: " .. (uploadState.inspectionActive and "ACTIVE" or "IDLE")
            .. " | running " .. tostring(running)
            .. " | uploading " .. tostring(uploading),
        "- Status: " .. statusLine,
        "- Scan progress: objects " .. tostring(uploadState.dynamicInstanceOrdinal or 0)
            .. " | interaction records " .. tostring(#interactionHistory)
            .. " | attributed " .. tostring(attributedInteractionCount)
            .. " | unattributed " .. tostring(unattributedInteractionCount),
        "- Runtime observation: " .. observerState
            .. " | callbacks " .. tostring(observerStats.callbacksFired)
            .. " | activations " .. tostring(observerStats.activationCount)
            .. " | sweep " .. (observerStats.sweepCompleted and "complete" or "pending"),
        "- Queue: new " .. tostring(watchCount)
            .. " | changed " .. tostring(changeCount)
            .. " | sent " .. tostring(watchUploaded + changeUploaded)
            .. " | skipped " .. tostring(watchSkippedCharacters)
            .. " | dropped " .. tostring(dropped),
        "- Processing: pending observations " .. tostring(pendingObservationEvents)
            .. " | input queue " .. tostring(WORKFLOW_HELPERS.inputQueueLength and WORKFLOW_HELPERS.inputQueueLength() or 0)
            .. " | upload stage " .. uploadAttemptStage(),
        "- Report preparation: " .. reportPrep,
        "- Report export: " .. exportStage,
    }
    if type(aiReportExportState) == "table" and aiReportExportState.lastDeliveryMode then
        lines[#lines + 1] = "- Report delivery: " .. tostring(aiReportExportState.lastDeliveryMode)
            .. " | location " .. tostring(aiReportExportState.lastArtifactPath or "n/a")
    end
    if diagnostics.evidenceLossPossible then
        lines[#lines + 1] = "- Warning: evidence queue overflow detected"
            .. " (reason " .. tostring(diagnostics.lastOverflowReason or "unknown") .. ")"
    end
    if runtimeDiagnostics.lastFailure then
        lines[#lines + 1] = "- Last error: " .. tostring(runtimeDiagnostics.lastFailure.stage)
            .. " :: " .. tostring(runtimeDiagnostics.lastFailure.error)
    end
    if type(runtimeDiagnostics.outputPinnedText) == "string" and runtimeDiagnostics.outputPinnedText ~= "" then
        lines[#lines + 1] = ""
        lines[#lines + 1] = "Latest report details:"
        for detailLine in tostring(runtimeDiagnostics.outputPinnedText):gmatch("[^\n]+") do
            lines[#lines + 1] = "  " .. tostring(detailLine)
        end
    end
    if type(runtimeDiagnostics.outputEvents) == "table" and #runtimeDiagnostics.outputEvents > 0 then
        lines[#lines + 1] = ""
        lines[#lines + 1] = "Recent events:"
        local startIndex = math.max(1, #runtimeDiagnostics.outputEvents - 15)
        for i = startIndex, #runtimeDiagnostics.outputEvents do
            lines[#lines + 1] = "- " .. tostring(runtimeDiagnostics.outputEvents[i])
        end
    end
    WORKFLOW_HELPERS.applyOutputText(table.concat(lines, "\n"))
end
runtimeDiagnostics.outputRender = WORKFLOW_HELPERS.renderInspectorOutput
if output.GetPropertyChangedSignal then
    local okSignal, signal = pcall(function()
        return output:GetPropertyChangedSignal("AbsoluteSize")
    end)
    if okSignal and signal and signal.Connect then
        signal:Connect(function()
            if runtimeDiagnostics.outputRender then runtimeDiagnostics.outputRender() end
        end)
    end
end
if type(runtimeDiagnostics.outputPending) == "table" and #runtimeDiagnostics.outputPending > 0 then
    for _, pendingLine in ipairs(runtimeDiagnostics.outputPending) do
        runtimeDiagnostics.outputEvents[#runtimeDiagnostics.outputEvents + 1] = pendingLine
    end
    runtimeDiagnostics.outputPending = {}
    while #runtimeDiagnostics.outputEvents > (runtimeDiagnostics.outputMaxLines or 220) do
        table.remove(runtimeDiagnostics.outputEvents, 1)
    end
end
WORKFLOW_HELPERS.renderInspectorOutput()
task.spawn(function()
    while alive do
        task.wait(0.6)
        if runtimeDiagnostics.outputRender then runtimeDiagnostics.outputRender() end
    end
end)

downloadAiReport.Size = UDim2.fromOffset(236, 38)
scan.Position = UDim2.fromOffset(8, 8)
downloadAiReport.Position = UDim2.fromOffset(254, 8)
status.Size = UDim2.fromOffset(474, 50)
status.Position = UDim2.fromOffset(8, 52)
queueLabel.Size = UDim2.fromOffset(474, 18)
queueLabel.Position = UDim2.fromOffset(8, 104)
output.Size = UDim2.fromOffset(474, 180)
output.Position = UDim2.fromOffset(8, 126)
inspectorPane.CanvasSize = UDim2.fromOffset(0, 320)

scan.ZIndex = 4
downloadAiReport.ZIndex = 4
status.ZIndex = 4
queueLabel.ZIndex = 4
output.ZIndex = 4

watchToggle.Position = UDim2.fromOffset(8, 8)
interactionToggle.Size = UDim2.fromOffset(220, 30)
interactionToggle.Position = UDim2.fromOffset(236, 8)
pushRuntimeStage("tabs-created", "inspector-capture-automation-settings-generated")


local function showGeneratedScriptPane(selectedTab)
    local tab = selectedTab or "inspector"
    inspectorPane.Visible = tab == "inspector"
    settingsPane.Visible = tab == "settings"
    generatedScriptPane.Visible = tab == "generated"
    THEME_SELECTED_TAB = tab
    themeRefreshTabVisuals()
end
inspectorTab.MouseButton1Click:Connect(function() showGeneratedScriptPane("inspector") end)
settingsTab.MouseButton1Click:Connect(function() showGeneratedScriptPane("settings") end)

generatedScriptTab.MouseButton1Click:Connect(function()
    if generationUi.ready and generationUi.session and generationUi.session.sessionId
        and generationUi.openGeneratorIfReady then
        generationUi.openGeneratorIfReady()
    else
        showGeneratedScriptPane("generated")
    end
end)
showGeneratedScriptPane("inspector")

aiReportExportState = {
    inProgress = false,
    lastDeliveryMode = nil,
    lastArtifactPath = nil,
    lastArtifactBytes = 0,
    lastDownloadUrl = nil,
    lastError = nil,
    lastStage = nil,
    lastDiagnostic = nil,
    cachedPackage = nil,
    cachedPackageSignature = nil,
}
exportAiReportPackage = nil

function validateInspectionForAiReportExport()
    if type(pendingManifest) ~= "table" then
        return false, "No inspection snapshot is available yet. Run SCAN first."
    end
    if type(pendingManifest.scanStats) == "table" and pendingManifest.scanStats.complete ~= true then
        return false, "Snapshot is partial. Run a complete scan before AI report export."
    end
    if type(pendingManifest.scanId) ~= "string" or pendingManifest.scanId == "" then
        return false, "Inspection snapshot is missing scan identity."
    end
    if type(pendingParts) ~= "table" or #pendingParts == 0 then
        return false, "Inspection parts are missing. Complete a scan before export."
    end
    for index, part in ipairs(pendingParts) do
        if type(part) ~= "string" or #part == 0 or #part > MAX_PART_BYTES then
            return false, "Inspection part " .. tostring(index) .. " is invalid for export."
        end
    end
    return true, nil
end

function setButtonEnabled(button, enabled, activeColor)
    if not button then return end
    button.Active = enabled == true
    button.AutoButtonColor = enabled == true
    if enabled == true then
        button.BackgroundColor3 = activeColor
        button.TextColor3 = Color3.fromRGB(255, 255, 255)
    else
        button.BackgroundColor3 = Color3.fromRGB(68, 68, 68)
        button.TextColor3 = Color3.fromRGB(190, 190, 190)
    end
end

function refreshAiReportControls(reason)
    local ready = select(1, validateInspectionForAiReportExport())
    setButtonEnabled(downloadAiReport, ready and not aiReportExportState.inProgress, Color3.fromRGB(54, 124, 86))
    setButtonEnabled(copyAiReportLink,
        type(aiReportExportState.lastDownloadUrl) == "string" and aiReportExportState.lastDownloadUrl ~= "",
        Color3.fromRGB(74, 98, 126)
    )
    if aiReportExportState.inProgress then
        downloadAiReport.Text = "DOWNLOAD AI REPORT (WORKING...)"
    else
        downloadAiReport.Text = "DOWNLOAD AI REPORT"
    end
    if reason == "scan-reset" then
        aiReportExportState.lastDeliveryMode = nil
        aiReportExportState.lastArtifactPath = nil
        aiReportExportState.lastArtifactBytes = 0
        aiReportExportState.lastDownloadUrl = nil
        aiReportExportState.lastError = nil
        aiReportExportState.lastStage = nil
        aiReportExportState.lastDiagnostic = nil
        aiReportExportState.cachedPackage = nil
        aiReportExportState.cachedPackageSignature = nil
        copyAiReportLink.Text = "COPY REPORT LINK"
    elseif type(aiReportExportState.lastDownloadUrl) == "string" and aiReportExportState.lastDownloadUrl ~= "" then
        copyAiReportLink.Text = "COPY REPORT LINK"
    else
        copyAiReportLink.Text = "COPY REPORT LINK"
    end
end

local function refreshGeneratedHandoff(phase)
    if not pendingManifest then return end
    local requestText=pendingManifest.featureRequest
    local requestLine="Request (not evidence): none"
    if type(requestText)=="string" and requestText~="" then
        requestLine="Request (not evidence): "..requestText:sub(1,96)
    end
    local exported=pendingManifest.localExport
    local exportLine="Local export: not attempted"
    if type(exported)=="table" then
        local manifestState=exported.manifestSaved==true and "saved"
            or (exported.manifestSaved==false and "not saved" or "unknown")
        exportLine="Local export: "..tostring(exported.status).." "
            ..tostring(exported.exportedParts or 0).."/"..tostring(exported.expectedParts or 0)
            .." parts; manifest "..manifestState
    end
    local attemptLine="Upload: "..uploadAttemptStage()
    if uploadState.attempted then
        attemptLine=attemptLine.."; status "..tostring(uploadState.status)
    elseif uploadState.status=="configuration-error" then
        attemptLine=attemptLine.."; "..tostring(uploadState.lastError or "configuration unavailable")
    end
    local downstreamLine="Downstream: not validated; save complete local parts or upload"
    if type(exported)=="table" and exported.status=="complete"
        and exported.manifestSaved==true then
        downstreamLine="Downstream: local files claimed complete; import and validate offline"
    elseif receiverReportStatus()=="acknowledged-awaiting-integrity" then
        downstreamLine="Downstream: receiver integrity verification required"
    end
    local snapshotLine = "Snapshot: pending"
    local profileLine = "Scan profile: unknown"
    if type(pendingManifest.scanStats)=="table" then
        snapshotLine = "Snapshot: "..(pendingManifest.scanStats.complete==true and "complete" or "partial")
        profileLine = "Scan profile: "..tostring(pendingManifest.scanStats.profile or "unknown")
    end
    generatedStatus.Text=tostring(phase or "Evidence handoff").."\n"..requestLine
        .."\n"..profileLine
        .."\n"..snapshotLine
        .."\nEvidence: scan "..tostring(pendingManifest.scanId).."; "
        ..tostring(uploadState.expectedParts).." numbered parts"
        .."\n"..exportLine
        .."\n"..attemptLine
        .."\nReceiver: "..receiverReportStatus().."; ACK "
        ..tostring(uploadState.acknowledgedParts).."/"..tostring(uploadState.expectedParts)
        .."; integrity unverified"
        .."\n"..downstreamLine
        .."\nGeneration: offline compilation/validation pending; gameplay unverified"
    refreshAiReportControls()
end

do
    local function initializeGenerationUi()
    local generatorSession = {
        sessionId = nil,
        inspection = nil,
        recommendations = {},
        selected = {},
        scripts = {},
        scriptIndex = 0,
        pendingJobId = nil,
        activeView = "inspector",
        hidden = false,
        analysisStatus = "idle",
        lastError = nil,
    }

    local backend = {
        sessions = {},
        jobs = {},
        sessionCounter = 0,
        jobCounter = 0,
        provider = "mock-provider-v1",
        anthropicAdapter = {
            provider = "anthropic-claude-adapter",
            configured = false,
            reason = "Requires secure server-side credentialed backend",
        },
    }

    local function safeLower(value)
        return type(value) == "string" and value:lower() or ""
    end

    local function titleCase(value)
        if type(value) ~= "string" or value == "" then return "Unknown" end
        local transformed = value:gsub("[_%-]", " ")
        local words = {}
        for token in transformed:gmatch("%S+") do
            words[#words + 1] = token:sub(1, 1):upper() .. token:sub(2):lower()
        end
        return #words > 0 and table.concat(words, " ") or "Unknown"
    end

    local function sanitizeId(value)
        local text = tostring(value or "feature")
        text = text:gsub("[^%w]+", "_")
        text = text:gsub("_+", "_")
        text = text:gsub("^_", ""):gsub("_$", "")
        return text ~= "" and text:sub(1, 80) or "feature"
    end

    function backend:deriveRecommendations(snapshot)
        local list = {}
        local seen = {}
        local evidence = snapshot and snapshot.featureEvidence
        if type(evidence) == "table" then
            for featureName, featureData in pairs(evidence) do
                if type(featureName) == "string" and featureName ~= "" then
                    local id = "recommendation_" .. sanitizeId(featureName)
                    if not seen[id] then
                        seen[id] = true
                        local count = 0
                        if type(featureData) == "table" then
                            count = tonumber(featureData.interactionEvents)
                                or tonumber(featureData.observedEvents)
                                or tonumber(featureData.count)
                                or 0
                        end
                        list[#list + 1] = {
                            id = id,
                            label = titleCase(featureName) .. " utility controls",
                            supported = true,
                            confidence = "evidence-backed-candidate",
                            reason = "Observed feature evidence entries: " .. tostring(math.max(0, math.floor(count + 0.5))),
                        }
                    end
                end
            end
        end

        local diagnostics = snapshot and snapshot.interactionDiagnostics
        local readiness = diagnostics and diagnostics.requestedCapabilityAssessment
        if type(readiness) == "table" and type(readiness.blockers) == "table" and #readiness.blockers > 0 then
            list[#list + 1] = {
                id = "recommendation_blockers",
                label = "Resolve observed workflow blockers",
                supported = false,
                confidence = "uncertain",
                reason = "Evidence indicates unresolved blockers for full request fulfillment",
            }
        end

        if #list == 0 then
            list[1] = {
                id = "recommendation_custom_request",
                label = "Custom request from available evidence",
                supported = false,
                confidence = "uncertain",
                reason = "No high-confidence feature families were discovered in this snapshot",
            }
        end

        table.sort(list, function(a, b)
            local left = safeLower(a.label)
            local right = safeLower(b.label)
            if left == right then return safeLower(a.id) < safeLower(b.id) end
            return left < right
        end)
        return list
    end

    function backend:submitInspection(snapshot, callback)
        self.sessionCounter = self.sessionCounter + 1
        local sessionId = "inspection-session-" .. tostring(self.sessionCounter)
        local recommendations = self:deriveRecommendations(snapshot)
        local payload = {
            sessionId = sessionId,
            gameName = snapshot and snapshot.gameName or "Unknown",
            placeId = snapshot and snapshot.placeId or game.PlaceId,
            scanId = snapshot and snapshot.scanId or "unknown",
            analysisStatus = "analysis-complete-mock",
            analysisSummary = "Mock evidence analysis complete. Recommendations are evidence-scoped candidates only.",
            recommendations = recommendations,
            provider = self.provider,
            runtimeVerified = false,
            gameplayVerified = false,
        }
        self.sessions[sessionId] = payload
        task.spawn(function()
            task.wait(0.08)
            callback(true, payload)
        end)
    end

    function backend:getGameplayAnalysis(sessionId, callback)
        local session = self.sessions[sessionId]
        task.spawn(function()
            task.wait(0.04)
            if not session then
                callback(false, {error = "unknown-inspection-session"})
                return
            end
            callback(true, {
                sessionId = sessionId,
                gameName = session.gameName,
                placeId = session.placeId,
                scanId = session.scanId,
                analysisStatus = session.analysisStatus,
                analysisSummary = session.analysisSummary,
                runtimeVerified = false,
                gameplayVerified = false,
            })
        end)
    end

    function backend:getRecommendations(sessionId, callback)
        local session = self.sessions[sessionId]
        task.spawn(function()
            task.wait(0.05)
            if not session then
                callback(false, {error = "unknown-inspection-session"})
                return
            end
            callback(true, {
                sessionId = sessionId,
                recommendations = session.recommendations,
                analysisStatus = session.analysisStatus,
                analysisSummary = session.analysisSummary,
                runtimeVerified = false,
                gameplayVerified = false,
            })
        end)
    end

    function backend:requestGeneration(sessionId, selectedFeatures, customRequest, callback)
        local session = self.sessions[sessionId]
        if not session then
            callback(false, {error = "unknown-inspection-session"})
            return
        end
        self.jobCounter = self.jobCounter + 1
        local jobId = "generation-job-" .. tostring(self.jobCounter)
        self.jobs[jobId] = {
            jobId = jobId,
            sessionId = sessionId,
            status = "queued",
            selectedFeatures = selectedFeatures,
            customRequest = customRequest,
            createdAt = os.date("!%Y-%m-%dT%H:%M:%SZ"),
            result = nil,
        }
        task.spawn(function()
            task.wait(0.1)
            local job = self.jobs[jobId]
            if not job then return end
            job.status = "running"
            task.wait(0.15)
            local featureLines = {}
            for _, item in ipairs(selectedFeatures) do
                if type(item) == "string" then featureLines[#featureLines + 1] = "-- selected: " .. item end
            end
            if #featureLines == 0 then
                featureLines[1] = "-- selected: custom-request-only"
            end
            local scriptLines = {
                "-- Lycoles generated script (mock provider output)",
                "-- Evidence-scoped candidate utility. Runtime/gameplay outcomes are unverified.",
                "local Players = game:GetService(\"Players\")",
                "local player = Players.LocalPlayer",
                "if not player then return end",
                "",
            }
            for _, line in ipairs(featureLines) do scriptLines[#scriptLines + 1] = line end
            scriptLines[#scriptLines + 1] = "-- custom-request: " .. (customRequest ~= "" and customRequest or "none")
            scriptLines[#scriptLines + 1] = "local function describe()"
            scriptLines[#scriptLines + 1] = "    return \"Generated candidate utility from inspection evidence\""
            scriptLines[#scriptLines + 1] = "end"
            scriptLines[#scriptLines + 1] = "print(describe())"
            job.result = {
                script = table.concat(scriptLines, "\n"),
                validation = {
                    syntaxValid = true,
                    runtimeVerified = false,
                    gameplayVerified = false,
                    note = "Mock provider output for UI workflow testing only",
                },
                provider = self.provider,
                generatedAt = os.date("!%Y-%m-%dT%H:%M:%SZ"),
            }
            job.status = "completed"
        end)
        callback(true, {jobId = jobId, status = "queued", provider = self.provider})
    end

    function backend:pollGeneration(jobId, callback)
        task.spawn(function()
            task.wait(0.04)
            local job = self.jobs[jobId]
            if not job then
                callback(false, {error = "unknown-generation-job"})
                return
            end
            callback(true, {
                jobId = jobId,
                status = job.status,
                sessionId = job.sessionId,
            })
        end)
    end

    function backend:getGenerationResult(jobId, callback)
        task.spawn(function()
            task.wait(0.03)
            local job = self.jobs[jobId]
            if not job then
                callback(false, {error = "unknown-generation-job"})
                return
            end
            if job.status ~= "completed" or type(job.result) ~= "table" then
                callback(false, {error = "generation-not-complete"})
                return
            end
            callback(true, job.result)
        end)
    end

    function backend:requestRevision(sessionId, selectedFeatures, customRequest, callback, revisionOfVersionId)
        self:requestGeneration(sessionId, selectedFeatures, customRequest, callback, revisionOfVersionId)
    end

    local function parseJsonResponseBody(rawBody)
        if type(rawBody) ~= "string" or rawBody == "" then
            return nil
        end
        local ok, decoded = pcall(function()
            return HttpService:JSONDecode(rawBody)
        end)
        if ok and type(decoded) == "table" then
            return decoded
        end
        return nil
    end

    local function hasExternalBackendContract(candidate)
        return type(candidate) == "table"
            and type(candidate.submitInspection) == "function"
            and type(candidate.getGameplayAnalysis) == "function"
            and type(candidate.getRecommendations) == "function"
            and type(candidate.requestGeneration) == "function"
            and type(candidate.pollGeneration) == "function"
            and type(candidate.getGenerationResult) == "function"
            and type(candidate.requestRevision) == "function"
    end

    local function buildHttpGenerationBackend(config)
        if type(config) ~= "table" then
            return nil, "backend config missing"
        end
        local primaryBaseUrl = trim(config.baseUrl or config.endpoint or config.url or "")
        local baseUrls = {}
        local baseUrlSeen = {}
        local function appendBaseUrl(candidate)
            if type(candidate) ~= "string" then return end
            local value = trim(candidate)
            if value == "" then return end
            if not value:match("^https?://") then return end
            value = value:gsub("/+$", "")
            local key = string.lower(value)
            if baseUrlSeen[key] then return end
            baseUrlSeen[key] = true
            baseUrls[#baseUrls + 1] = value
        end
        appendBaseUrl(primaryBaseUrl)
        if type(config.baseUrls) == "table" then
            for _, candidate in ipairs(config.baseUrls) do
                appendBaseUrl(candidate)
            end
        end
        if #baseUrls == 0 then
            return nil, "backend baseUrl missing or invalid"
        end
        local activeBaseUrlIndex = 1

        local requestFn = config.requestFunction
        if type(requestFn) ~= "function" then
            requestFn = (syn and syn.request) or http_request or request
        end
        if type(requestFn) ~= "function" then
            return nil, "HTTP request function unavailable in this executor"
        end

        local maxAttempts = math.clamp(tonumber(config.maxAttempts) or 2, 1, 5)
        local timeoutSeconds = math.clamp(tonumber(config.timeoutSeconds) or 15, 2, 60)
        local pollIntervalSeconds = math.clamp(tonumber(config.pollIntervalSeconds) or 0.2, 0.05, 3)
        local pollTimeoutSeconds = math.clamp(tonumber(config.pollTimeoutSeconds) or 60, 5, 300)
        local diagnostics = {
            provider = "session-backend-http-v1",
            baseUrl = baseUrls[1],
            baseUrls = baseUrls,
            activeBaseUrl = baseUrls[activeBaseUrlIndex],
            baseUrlSwitches = 0,
            maxAttempts = maxAttempts,
            timeoutSeconds = timeoutSeconds,
            requests = 0,
            failures = 0,
            attemptsByBaseUrl = {},
            lastRequest = nil,
            lastError = nil,
            lastStatusCode = nil,
            lastBaseUrl = nil,
        }

        local function isTransientStatus(code)
            return code == 408 or code == 425 or code == 429
                or code == 500 or code == 502 or code == 503 or code == 504
        end

        local function buildHeaders()
            local headers = {
                ["Content-Type"] = "application/json",
                ["Accept"] = "application/json",
            }
            if type(config.headers) == "table" then
                for key, value in pairs(config.headers) do
                    if type(key) == "string" and type(value) == "string" and key ~= "" then
                        headers[key] = value
                    end
                end
            end
            local sessionApiKey = trim(config.sessionApiKey or "")
            if sessionApiKey ~= "" then
                headers["X-Session-API-Key"] = sessionApiKey
            end
            local sharedToken = trim(config.sharedToken or config.backendSharedToken or "")
            if sharedToken ~= "" then
                headers["X-Lycoles-Backend-Token"] = sharedToken
            end
            local authToken = trim(config.authToken or "")
            local authHeader = trim(config.authHeader or "Authorization")
            if authToken ~= "" and authHeader ~= "" then
                if authHeader:lower() == "authorization" and not authToken:match("^Bearer%s+") then
                    headers[authHeader] = "Bearer " .. authToken
                else
                    headers[authHeader] = authToken
                end
            end
            return headers
        end

        local function requestJson(method, path, payload, callback, options)
            task.spawn(function()
                local body = payload ~= nil and HttpService:JSONEncode(payload) or nil
                local opts = type(options) == "table" and options or {}
                local retryStatusCodes = type(opts.retryStatusCodes) == "table" and opts.retryStatusCodes or nil
                local lastError = nil

                local function shouldRetryStatus(statusCode)
                    if isTransientStatus(statusCode) then return true end
                    return retryStatusCodes and retryStatusCodes[statusCode] == true or false
                end

                for attempt = 1, maxAttempts do
                    local shouldBackoff = false
                    local stopRetrying = false

                    for offset = 0, #baseUrls - 1 do
                        local baseIndex = ((activeBaseUrlIndex - 1 + offset) % #baseUrls) + 1
                        local currentBaseUrl = baseUrls[baseIndex]
                        local url = currentBaseUrl .. path

                        diagnostics.requests = diagnostics.requests + 1
                        diagnostics.attemptsByBaseUrl[currentBaseUrl] = (diagnostics.attemptsByBaseUrl[currentBaseUrl] or 0) + 1
                        diagnostics.lastBaseUrl = currentBaseUrl
                        diagnostics.lastRequest = {
                            method = method,
                            path = path,
                            attempt = attempt,
                            baseUrl = currentBaseUrl,
                            baseIndex = baseIndex,
                            at = os.date("!%Y-%m-%dT%H:%M:%SZ"),
                        }

                        local ok, response = pcall(requestFn, {
                            Url = url,
                            Method = method,
                            Headers = buildHeaders(),
                            Body = body,
                            Timeout = timeoutSeconds,
                        })

                        if ok and type(response) == "table" then
                            local statusCode = tonumber(response.StatusCode or response.Status or response.status_code)
                            diagnostics.lastStatusCode = statusCode
                            local rawBody = type(response.Body) == "string" and response.Body
                                or (type(response.body) == "string" and response.body or "")
                            local decoded = parseJsonResponseBody(rawBody)

                            if statusCode and statusCode >= 200 and statusCode < 300 then
                                if baseIndex ~= activeBaseUrlIndex then
                                    diagnostics.baseUrlSwitches = diagnostics.baseUrlSwitches + 1
                                    activeBaseUrlIndex = baseIndex
                                    diagnostics.activeBaseUrl = currentBaseUrl
                                end
                                callback(true, decoded or {})
                                return
                            end

                            local transient = shouldRetryStatus(statusCode)
                            local responseError = decoded and (decoded.error or decoded.message)
                            lastError = {
                                error = tostring(responseError or ("HTTP " .. tostring(statusCode or "request-error"))),
                                statusCode = statusCode,
                                transient = transient,
                                attempt = attempt,
                                path = path,
                                baseUrl = currentBaseUrl,
                                provider = diagnostics.provider,
                            }
                            diagnostics.failures = diagnostics.failures + 1
                            diagnostics.lastError = lastError
                            if not transient then
                                stopRetrying = true
                                break
                            end
                            shouldBackoff = true
                        else
                            local errorMessage = ok and "invalid-http-response" or tostring(response)
                            lastError = {
                                error = errorMessage,
                                transient = true,
                                attempt = attempt,
                                path = path,
                                baseUrl = currentBaseUrl,
                                provider = diagnostics.provider,
                            }
                            diagnostics.failures = diagnostics.failures + 1
                            diagnostics.lastError = lastError
                            shouldBackoff = true
                        end
                    end

                    if stopRetrying then break end
                    if shouldBackoff and attempt < maxAttempts then
                        task.wait(math.min(2, 0.2 * (2 ^ (attempt - 1))))
                    end
                end

                callback(false, lastError or {
                    error = "request-failed",
                    path = path,
                    provider = diagnostics.provider,
                    baseUrl = diagnostics.lastBaseUrl,
                })
            end)
        end

        local adapter = {
            provider = diagnostics.provider,
            pollIntervalSeconds = pollIntervalSeconds,
            pollTimeoutSeconds = pollTimeoutSeconds,
            anthropicAdapter = {
                provider = "anthropic-claude-adapter",
                configured = false,
                reason = "Claude credentials stay server-side; paid API calls remain disabled client-side",
            },
        }

        function adapter:getDiagnostics()
            return diagnostics
        end

        function adapter:submitInspection(snapshot, callback)
            requestJson("POST", "/v1/generation/sessions", {
                inspectionSnapshot = snapshot,
            }, function(success, payload)
                if not success or type(payload) ~= "table" then
                    callback(false, payload)
                    return
                end
                local session = type(payload.session) == "table" and payload.session or {}
                local analysis = type(payload.analysis) == "table" and payload.analysis or {}
                local recommendationBlock = type(payload.recommendations) == "table" and payload.recommendations or {}
                local recommendations = recommendationBlock.recommendations
                    or recommendationBlock.items
                    or {}
                callback(true, {
                    sessionId = session.sessionId,
                    gameName = session.gameName or (snapshot and snapshot.gameName) or "Unknown",
                    placeId = session.placeId or (snapshot and snapshot.placeId),
                    scanId = session.scanId or (snapshot and snapshot.scanId),
                    analysisStatus = analysis.status or session.analysisStatus or "analysis-complete",
                    analysisSummary = analysis.summary
                        or recommendationBlock.analysisSummary
                        or "Backend analysis complete.",
                    recommendations = recommendations,
                    provider = self.provider,
                    runtimeVerified = false,
                    gameplayVerified = false,
                })
            end)
        end

        function adapter:getGameplayAnalysis(sessionId, callback)
            requestJson("GET", "/v1/generation/sessions/" .. HttpService:UrlEncode(tostring(sessionId)) .. "/analysis", nil,
                function(success, payload)
                    if not success or type(payload) ~= "table" then
                        callback(false, payload)
                        return
                    end
                    callback(true, {
                        sessionId = payload.sessionId or sessionId,
                        analysisStatus = payload.status or payload.analysisStatus or "analysis-complete",
                        analysisSummary = payload.summary or payload.analysisSummary or "Backend analysis complete.",
                        runtimeVerified = payload.runtimeVerified == true,
                        gameplayVerified = payload.gameplayVerified == true,
                    })
                end)
        end

        function adapter:getRecommendations(sessionId, callback)
            requestJson("GET", "/v1/generation/sessions/" .. HttpService:UrlEncode(tostring(sessionId)) .. "/recommendations", nil,
                function(success, payload)
                    if not success or type(payload) ~= "table" then
                        callback(false, payload)
                        return
                    end
                    callback(true, {
                        sessionId = payload.sessionId or sessionId,
                        recommendations = payload.recommendations or payload.items or {},
                        analysisStatus = payload.analysisStatus or "analysis-complete",
                        analysisSummary = payload.analysisSummary or "Backend recommendations ready.",
                        runtimeVerified = false,
                        gameplayVerified = false,
                    })
                end)
        end

        function adapter:requestGeneration(sessionId, selectedFeatures, customRequest, callback, revisionOfVersionId)
            local selected = {}
            if type(selectedFeatures) == "table" then
                for _, item in ipairs(selectedFeatures) do
                    if type(item) == "string" and item ~= "" then
                        selected[#selected + 1] = item
                    end
                end
            end
            local body = {
                selectedFeatureIds = selected,
                customRequest = type(customRequest) == "string" and customRequest or "",
            }
            if type(revisionOfVersionId) == "string" and revisionOfVersionId ~= "" then
                body.revisionOfVersionId = revisionOfVersionId
            end
            requestJson("POST", "/v1/generation/sessions/" .. HttpService:UrlEncode(tostring(sessionId)) .. "/jobs", body,
                function(success, payload)
                    if not success or type(payload) ~= "table" then
                        callback(false, payload)
                        return
                    end
                    callback(true, {
                        jobId = payload.jobId,
                        status = payload.status or "queued",
                        provider = self.provider,
                    })
                end)
        end

        function adapter:pollGeneration(jobId, callback)
            requestJson("GET", "/v1/generation/session-jobs/" .. HttpService:UrlEncode(tostring(jobId)), nil,
                function(success, payload)
                    if not success or type(payload) ~= "table" then
                        callback(false, payload)
                        return
                    end
                    callback(true, {
                        jobId = payload.jobId or jobId,
                        status = payload.status or "unknown",
                        sessionId = payload.sessionId,
                        retriesUsed = payload.retriesUsed,
                        maxRetries = payload.maxRetries,
                    })
                end)
        end

        function adapter:getGenerationResult(jobId, callback)
            requestJson("GET", "/v1/generation/session-jobs/" .. HttpService:UrlEncode(tostring(jobId)) .. "/result", nil,
                function(success, payload)
                    if not success or type(payload) ~= "table" then
                        callback(false, payload)
                        return
                    end
                    callback(true, {
                        script = payload.script,
                        validation = payload.validation,
                        provider = payload.provider or self.provider,
                        generatedAt = payload.generatedAt or os.date("!%Y-%m-%dT%H:%M:%SZ"),
                        versionId = payload.versionId,
                        versionNumber = payload.versionNumber,
                        generationMetadata = payload.generationMetadata,
                    })
                end,
                { retryStatusCodes = { [404] = true } })
        end

        function adapter:requestRevision(sessionId, selectedFeatures, customRequest, callback, revisionOfVersionId)
            self:requestGeneration(sessionId, selectedFeatures, customRequest, callback, revisionOfVersionId)
        end

        return adapter, nil
    end

    local externalBackend = _G.LycolesGenerationBackendProvider
    if not hasExternalBackendContract(externalBackend) then
        local backendConfig = _G.LycolesGenerationBackendConfig
        if type(backendConfig) == "table" and backendConfig.enabled ~= false then
            local httpBackend, setupError = buildHttpGenerationBackend(backendConfig)
            if httpBackend and hasExternalBackendContract(httpBackend) then
                externalBackend = httpBackend
            else
                backend.anthropicAdapter.reason = "External session backend disabled: "
                    .. tostring(setupError or "invalid backend contract")
            end
        end
    end

    if hasExternalBackendContract(externalBackend) then
        backend = externalBackend
        if type(backend.provider) ~= "string" then
            backend.provider = "external-generation-provider"
        end
        if type(backend.anthropicAdapter) ~= "table" then
            backend.anthropicAdapter = {
                provider = "anthropic-claude-adapter",
                configured = false,
                reason = "External backend did not expose anthropic adapter metadata",
            }
        end
    end

    local generatorWindow = create("Frame", {
        Name = "FeatureGeneratorWindow", Size = UDim2.fromOffset(520, 420),
        Position = UDim2.new(0.5, -260, 0.5, -210), BackgroundColor3 = Color3.fromRGB(55, 55, 55),
        BorderColor3 = Color3.new(0, 0, 0), BorderSizePixel = 2, Visible = false, ZIndex = 20,
    }, gui)
    local generatorHeader = create("TextLabel", {
        Name = "GeneratorHeader", Text = "Lycoles | Feature Selection", Size = UDim2.fromOffset(470, 34),
        Position = UDim2.fromOffset(10, 8), BackgroundTransparency = 1,
        TextColor3 = Color3.new(1, 1, 1), TextXAlignment = Enum.TextXAlignment.Left, TextSize = 16, ZIndex = 21,
    }, generatorWindow)
    local generatorMinimize = create("TextButton", {
        Name = "GeneratorMinimize", Text = "_", Size = UDim2.fromOffset(32, 28),
        Position = UDim2.new(1, -40, 0, 8), BackgroundColor3 = Color3.fromRGB(95, 95, 95),
        TextColor3 = Color3.new(1, 1, 1), TextSize = 18, ZIndex = 21,
    }, generatorWindow)
    local generatorGameLabel = create("TextLabel", {
        Name = "GeneratorGameLabel", Text = "Game: unknown", Size = UDim2.fromOffset(494, 20),
        Position = UDim2.fromOffset(12, 46), BackgroundTransparency = 1,
        TextColor3 = Color3.fromRGB(226, 234, 240), TextXAlignment = Enum.TextXAlignment.Left, TextSize = 12, ZIndex = 21,
    }, generatorWindow)
    local generatorStatusLabel = create("TextLabel", {
        Name = "GeneratorStatusLabel", Text = "Analysis status: waiting for inspection handoff", Size = UDim2.fromOffset(494, 28),
        Position = UDim2.fromOffset(12, 66), BackgroundTransparency = 1,
        TextColor3 = Color3.fromRGB(210, 220, 230), TextWrapped = true,
        TextXAlignment = Enum.TextXAlignment.Left, TextYAlignment = Enum.TextYAlignment.Top, TextSize = 12, ZIndex = 21,
    }, generatorWindow)
    local recommendationContainer = create("ScrollingFrame", {
        Name = "RecommendationContainer", Size = UDim2.fromOffset(494, 168), Position = UDim2.fromOffset(12, 98),
        BackgroundColor3 = Color3.fromRGB(35, 35, 35), BorderColor3 = Color3.new(0, 0, 0), BorderSizePixel = 1,
        ScrollBarThickness = 6, CanvasSize = UDim2.fromOffset(0, 168), AutomaticCanvasSize = Enum.AutomaticSize.None,
        ZIndex = 21,
    }, generatorWindow)
    local customRequestInput = create("TextBox", {
        Name = "GeneratorCustomRequest", Text = "", PlaceholderText = "Optional custom instructions for script generation",
        Size = UDim2.fromOffset(494, 72), Position = UDim2.fromOffset(12, 274),
        BackgroundColor3 = Color3.fromRGB(30, 33, 39), TextColor3 = Color3.new(1, 1, 1),
        PlaceholderColor3 = Color3.fromRGB(165, 172, 180), TextSize = 12,
        TextWrapped = true, MultiLine = true, ClearTextOnFocus = false,
        TextXAlignment = Enum.TextXAlignment.Left, TextYAlignment = Enum.TextYAlignment.Top, ZIndex = 21,
    }, generatorWindow)
    local generatorButton = create("TextButton", {
        Name = "GeneratorGenerateButton", Text = "GENERATE SCRIPT", Size = UDim2.fromOffset(176, 34), Position = UDim2.fromOffset(12, 356),
        BackgroundColor3 = Color3.fromRGB(48, 116, 150), TextColor3 = Color3.new(1, 1, 1), TextSize = 12, ZIndex = 21,
    }, generatorWindow)
    local generatorOpenResults = create("TextButton", {
        Name = "GeneratorOpenResults", Text = "OPEN RESULTS", Size = UDim2.fromOffset(150, 34), Position = UDim2.fromOffset(198, 356),
        BackgroundColor3 = Color3.fromRGB(72, 92, 116), TextColor3 = Color3.new(1, 1, 1), TextSize = 12, ZIndex = 21,
    }, generatorWindow)
    local generatorBackInspector = create("TextButton", {
        Name = "GeneratorBackInspector", Text = "BACK TO INSPECTOR", Size = UDim2.fromOffset(158, 34), Position = UDim2.fromOffset(348, 356),
        BackgroundColor3 = Color3.fromRGB(80, 80, 80), TextColor3 = Color3.new(1, 1, 1), TextSize = 12, ZIndex = 21,
    }, generatorWindow)

    local resultWindow = create("Frame", {
        Name = "GeneratedScriptWindow", Size = UDim2.fromOffset(560, 450),
        Position = UDim2.new(0.5, -280, 0.5, -225), BackgroundColor3 = Color3.fromRGB(55, 55, 55),
        BorderColor3 = Color3.new(0, 0, 0), BorderSizePixel = 2, Visible = false, ZIndex = 22,
    }, gui)
    local resultHeader = create("TextLabel", {
        Name = "ResultHeader", Text = "Lycoles | Generated Script", Size = UDim2.fromOffset(510, 34),
        Position = UDim2.fromOffset(10, 8), BackgroundTransparency = 1,
        TextColor3 = Color3.new(1, 1, 1), TextXAlignment = Enum.TextXAlignment.Left, TextSize = 16, ZIndex = 23,
    }, resultWindow)
    local resultMinimize = create("TextButton", {
        Name = "ResultMinimize", Text = "_", Size = UDim2.fromOffset(32, 28),
        Position = UDim2.new(1, -40, 0, 8), BackgroundColor3 = Color3.fromRGB(95, 95, 95),
        TextColor3 = Color3.new(1, 1, 1), TextSize = 18, ZIndex = 23,
    }, resultWindow)
    local resultStatus = create("TextLabel", {
        Name = "ResultStatus", Text = "No generation job has completed yet.", Size = UDim2.fromOffset(534, 36), Position = UDim2.fromOffset(12, 46),
        BackgroundTransparency = 1, TextColor3 = Color3.fromRGB(226, 234, 240), TextWrapped = true,
        TextXAlignment = Enum.TextXAlignment.Left, TextYAlignment = Enum.TextYAlignment.Top, TextSize = 12, ZIndex = 23,
    }, resultWindow)
    local resultVersion = create("TextLabel", {
        Name = "ResultVersion", Text = "Version: none", Size = UDim2.fromOffset(260, 20), Position = UDim2.fromOffset(12, 84),
        BackgroundTransparency = 1, TextColor3 = Color3.fromRGB(205, 216, 228), TextXAlignment = Enum.TextXAlignment.Left, TextSize = 12, ZIndex = 23,
    }, resultWindow)
    local resultCode = create("TextBox", {
        Name = "ResultCode", Text = "-- Generated script will appear here after completion.",
        Size = UDim2.fromOffset(534, 260), Position = UDim2.fromOffset(12, 108),
        BackgroundColor3 = Color3.fromRGB(30, 33, 39), TextColor3 = Color3.fromRGB(180, 190, 198),
        TextSize = 11, Font = Enum.Font.Code, TextWrapped = false, MultiLine = true,
        TextEditable = false, TextXAlignment = Enum.TextXAlignment.Left,
        TextYAlignment = Enum.TextYAlignment.Top, ClearTextOnFocus = false, ZIndex = 23,
    }, resultWindow)
    local resultPrev = create("TextButton", {
        Name = "ResultPreviousVersion", Text = "PREV VERSION", Size = UDim2.fromOffset(120, 34), Position = UDim2.fromOffset(12, 378),
        BackgroundColor3 = Color3.fromRGB(72, 92, 116), TextColor3 = Color3.new(1, 1, 1), TextSize = 12, ZIndex = 23,
    }, resultWindow)
    local resultNext = create("TextButton", {
        Name = "ResultNextVersion", Text = "NEXT VERSION", Size = UDim2.fromOffset(120, 34), Position = UDim2.fromOffset(136, 378),
        BackgroundColor3 = Color3.fromRGB(72, 92, 116), TextColor3 = Color3.new(1, 1, 1), TextSize = 12, ZIndex = 23,
    }, resultWindow)
    local resultCopy = create("TextButton", {
        Name = "ResultCopy", Text = "COPY SCRIPT", Size = UDim2.fromOffset(120, 34), Position = UDim2.fromOffset(260, 378),
        BackgroundColor3 = Color3.fromRGB(48, 116, 150), TextColor3 = Color3.new(1, 1, 1), TextSize = 12, ZIndex = 23,
    }, resultWindow)
    local resultSave = create("TextButton", {
        Name = "ResultSave", Text = "SAVE SCRIPT", Size = UDim2.fromOffset(120, 34), Position = UDim2.fromOffset(384, 378),
        BackgroundColor3 = Color3.fromRGB(48, 116, 150), TextColor3 = Color3.new(1, 1, 1), TextSize = 12, ZIndex = 23,
    }, resultWindow)
    local resultBack = create("TextButton", {
        Name = "ResultBackToGenerator", Text = "BACK TO GENERATOR", Size = UDim2.fromOffset(162, 34), Position = UDim2.fromOffset(384, 414),
        BackgroundColor3 = Color3.fromRGB(80, 80, 80), TextColor3 = Color3.new(1, 1, 1), TextSize = 12, ZIndex = 23,
    }, resultWindow)

    local recommendationRows = {}

    local function setWindowVisibility(view)
        local active = view or generatorSession.activeView
        generatorSession.activeView = active
        if generatorSession.hidden then
            panel.Visible = false
            generatorWindow.Visible = false
            resultWindow.Visible = false
            mini.Visible = true
            return
        end
        panel.Visible = active == "inspector"
        generatorWindow.Visible = active == "generator"
        resultWindow.Visible = active == "results"
        mini.Visible = false
    end

    local function hideAllWindows()
        generatorSession.hidden = true
        setWindowVisibility(generatorSession.activeView)
    end

    local function restoreWindows()
        generatorSession.hidden = false
        setWindowVisibility(generatorSession.activeView)
    end

    local function attachDrag(frameRef, headerRef)
        local dragState = {active = false, start = nil, origin = nil, input = nil}
        headerRef.Active = true
        table.insert(watchConnections, headerRef.InputChanged:Connect(function(input)
            if input.UserInputType == Enum.UserInputType.MouseMovement or input.UserInputType == Enum.UserInputType.Touch then
                dragState.input = input
            end
        end))
        table.insert(watchConnections, headerRef.InputBegan:Connect(function(input)
            if input.UserInputType == Enum.UserInputType.MouseButton1 or input.UserInputType == Enum.UserInputType.Touch then
                dragState.active = true
                dragState.start = input.Position
                dragState.origin = frameRef.Position
            end
        end))
        table.insert(watchConnections, UserInputService.InputEnded:Connect(function(input)
            if input.UserInputType == Enum.UserInputType.MouseButton1 or input.UserInputType == Enum.UserInputType.Touch then
                dragState.active = false
            end
        end))
        table.insert(watchConnections, UserInputService.InputChanged:Connect(function(input)
            if not dragState.active or not dragState.start then return end
            if input ~= dragState.input and input.UserInputType ~= Enum.UserInputType.Touch then return end
            if input.UserInputType ~= Enum.UserInputType.MouseMovement and input.UserInputType ~= Enum.UserInputType.Touch then return end
            local delta = input.Position - dragState.start
            frameRef.Position = UDim2.new(
                dragState.origin.X.Scale, dragState.origin.X.Offset + delta.X,
                dragState.origin.Y.Scale, dragState.origin.Y.Offset + delta.Y
            )
        end))
    end

    attachDrag(generatorWindow, generatorHeader)
    attachDrag(resultWindow, resultHeader)

    local function renderRecommendations()
        for _, row in ipairs(recommendationRows) do
            if row and row.Destroy then pcall(function() row:Destroy() end) end
        end
        recommendationRows = {}
        local y = 4
        local recommendations = generatorSession.recommendations
        if type(recommendations) ~= "table" then recommendations = {} end
        if #recommendations == 0 then
            local empty = create("TextLabel", {
                Name = "RecommendationEmpty", Text = "No recommendations available yet.",
                Size = UDim2.fromOffset(472, 22), Position = UDim2.fromOffset(8, y),
                BackgroundTransparency = 1, TextColor3 = Color3.fromRGB(205, 214, 224),
                TextXAlignment = Enum.TextXAlignment.Left, TextSize = 12, ZIndex = 22,
            }, recommendationContainer)
            recommendationRows[1] = empty
            recommendationContainer.CanvasSize = UDim2.fromOffset(0, 34)
            return
        end
        for _, item in ipairs(recommendations) do
            if type(item) == "table" then
                local id = tostring(item.id or "unknown")
                local selected = generatorSession.selected[id] == true
                local toggle = create("TextButton", {
                    Name = "Recommendation_" .. sanitizeId(id),
                    Text = (selected and "[x] " or "[ ] ") .. tostring(item.label or id),
                    Size = UDim2.fromOffset(472, 22), Position = UDim2.fromOffset(8, y),
                    BackgroundColor3 = item.supported and Color3.fromRGB(60, 84, 106) or Color3.fromRGB(74, 74, 74),
                    TextColor3 = Color3.new(1, 1, 1), TextXAlignment = Enum.TextXAlignment.Left,
                    TextSize = 12, ZIndex = 22,
                }, recommendationContainer)
                table.insert(watchConnections, toggle.MouseButton1Click:Connect(function()
                    if not item.supported then return end
                    local current = generatorSession.selected[id] == true
                    generatorSession.selected[id] = not current
                    renderRecommendations()
                end))
                recommendationRows[#recommendationRows + 1] = toggle
                y = y + 24
                local reason = create("TextLabel", {
                    Name = "Reason_" .. sanitizeId(id), Text = "- " .. tostring(item.reason or "evidence uncertain"),
                    Size = UDim2.fromOffset(466, 18), Position = UDim2.fromOffset(14, y),
                    BackgroundTransparency = 1, TextColor3 = Color3.fromRGB(188, 198, 209),
                    TextXAlignment = Enum.TextXAlignment.Left, TextSize = 11, ZIndex = 22,
                }, recommendationContainer)
                recommendationRows[#recommendationRows + 1] = reason
                y = y + 20
            end
        end
        recommendationContainer.CanvasSize = UDim2.fromOffset(0, math.max(168, y + 4))
    end

    local function updateGeneratorSummary(summaryLine)
        local inspection = generatorSession.inspection
        local gameName = inspection and tostring(inspection.gameName or "Unknown") or "Unknown"
        local scanId = inspection and tostring(inspection.scanId or "unknown") or "unknown"
        generatorGameLabel.Text = "Game: " .. gameName .. " | Scan: " .. scanId
        generatorStatusLabel.Text = "Analysis status: " .. tostring(generatorSession.analysisStatus)
            .. "\n" .. tostring(summaryLine or "Recommendations are evidence-backed candidates; gameplay is unverified.")
    end

    local function updateResultView()
        local scripts = generatorSession.scripts
        if #scripts == 0 then
            resultVersion.Text = "Version: none"
            resultStatus.Text = "No generated script versions available yet."
            resultCode.Text = "-- Generated script will appear here after completion."
            return
        end
        generatorSession.scriptIndex = math.clamp(generatorSession.scriptIndex, 1, #scripts)
        local entry = scripts[generatorSession.scriptIndex]
        local versionSuffix = type(entry.versionId) == "string" and entry.versionId ~= ""
            and (" | Backend version: " .. entry.versionId)
            or ""
        resultVersion.Text = "Version " .. tostring(generatorSession.scriptIndex) .. "/" .. tostring(#scripts)
            .. " | Provider: " .. tostring(entry.provider or "mock") .. versionSuffix
        resultStatus.Text = tostring(entry.statusLine or "Generation completed")
        resultCode.Text = tostring(entry.script or "-- unavailable")
    end

    local function collectSelectedFeatureIds()
        local ids = {}
        for _, item in ipairs(generatorSession.recommendations) do
            if type(item) == "table" then
                local id = tostring(item.id or "")
                if id ~= "" and generatorSession.selected[id] == true then
                    ids[#ids + 1] = id
                end
            end
        end
        table.sort(ids)
        return ids
    end

    local function collectSelectedFeatureLabels(selectedIds)
        local labels = {}
        local selectedById = {}
        if type(selectedIds) == "table" then
            for _, id in ipairs(selectedIds) do
                if type(id) == "string" and id ~= "" then
                    selectedById[id] = true
                end
            end
        end
        for _, item in ipairs(generatorSession.recommendations) do
            if type(item) == "table" then
                local id = tostring(item.id or "")
                if id ~= "" and (selectedById[id] == true or (selectedIds == nil and generatorSession.selected[id] == true)) then
                    labels[#labels + 1] = tostring(item.label or item.id)
                end
            end
        end
        table.sort(labels)
        return labels
    end

    local function validateFinishedInspection()
        if not pendingManifest or type(pendingManifest) ~= "table" then
            return false, "No inspection snapshot is available yet. Run SCAN first."
        end
        if type(pendingManifest.scanStats) == "table" and pendingManifest.scanStats.complete ~= true then
            return false, "Snapshot is partial. Run a complete scan before generation handoff."
        end
        if type(pendingManifest.scanId) ~= "string" or pendingManifest.scanId == "" then
            return false, "Inspection snapshot is missing scan identity."
        end
        if type(pendingParts) ~= "table" or #pendingParts == 0 then
            return false, "Inspection parts are missing. Complete a scan before handoff."
        end
        for index, part in ipairs(pendingParts) do
            if type(part) ~= "string" or #part == 0 or #part > MAX_PART_BYTES then
                return false, "Inspection part " .. tostring(index) .. " is invalid for generation handoff."
            end
        end
        return true, nil
    end

    local function backendDiagnosticSuffix()
        if type(backend) == "table" and type(backend.getDiagnostics) == "function" then
            local ok, diagnostics = pcall(function()
                return backend:getDiagnostics()
            end)
            if ok and type(diagnostics) == "table" then
                local provider = tostring(diagnostics.provider or "backend")
                local statusCode = diagnostics.lastStatusCode and tostring(diagnostics.lastStatusCode) or nil
                local requestPath = type(diagnostics.lastRequest) == "table"
                    and type(diagnostics.lastRequest.path) == "string"
                    and diagnostics.lastRequest.path
                    or nil
                local failures = tonumber(diagnostics.failures or 0) or 0
                local details = provider
                if requestPath then details = details .. " " .. requestPath end
                if statusCode then details = details .. " HTTP " .. statusCode end
                details = details .. " failures=" .. tostring(math.max(0, math.floor(failures + 0.5)))
                return " [" .. details .. "]"
            end
        end
        return ""
    end

    local function describeBackendError(payload)
        if type(payload) == "table" then
            local message = tostring(payload.error or payload.message or "unknown")
            local statusCode = payload.statusCode and tostring(payload.statusCode) or nil
            local attempt = payload.attempt and tostring(payload.attempt) or nil
            if statusCode then message = message .. " (HTTP " .. statusCode .. ")" end
            if attempt then message = message .. " [attempt " .. attempt .. "]" end
            return message
        end
        return tostring(payload or "unknown")
    end

    local function backendPollIntervalSeconds()
        local value = type(backend.pollIntervalSeconds) == "number" and backend.pollIntervalSeconds or 0.15
        return math.clamp(value, 0.05, 3)
    end

    local function backendPollTimeoutSeconds()
        local value = type(backend.pollTimeoutSeconds) == "number" and backend.pollTimeoutSeconds or 60
        return math.clamp(value, 5, 300)
    end

    local function activeRevisionVersionId()
        if #generatorSession.scripts == 0 then return nil end
        local index = math.clamp(generatorSession.scriptIndex, 1, #generatorSession.scripts)
        local entry = generatorSession.scripts[index] or generatorSession.scripts[#generatorSession.scripts]
        return type(entry) == "table" and type(entry.versionId) == "string" and entry.versionId ~= ""
            and entry.versionId or nil
    end

    local function startGenerationHandoff()
        local ok, err = validateFinishedInspection()
        if not ok then
            status.Text = err
            return
        end
        local snapshot = {
            gameName = pendingManifest.gameName,
            placeId = pendingManifest.placeId,
            scanId = pendingManifest.scanId,
            partCount = #pendingParts,
            featureEvidence = pendingManifest.featureEvidence,
            featureReadiness = pendingManifest.featureReadiness,
            interactionDiagnostics = pendingManifest.interactionDiagnostics,
            scanStats = pendingManifest.scanStats,
            inspectedAt = pendingManifest.inspectedAt,
            reportTransport = pendingManifest.reportTransport,
            localExport = pendingManifest.localExport,
        }
        status.Text = "Finalizing inspection snapshot and transferring to generator..."
        backend:submitInspection(snapshot, function(success, payload)
            if not success or type(payload) ~= "table" then
                status.Text = "Generation handoff failed: " .. describeBackendError(payload)
                    .. backendDiagnosticSuffix()
                return
            end
            if type(payload.sessionId) ~= "string" or payload.sessionId == "" then
                status.Text = "Generation handoff failed: backend did not return a session ID."
                return
            end
            generatorSession.sessionId = payload.sessionId
            generatorSession.inspection = snapshot
            generatorSession.recommendations = payload.recommendations or {}
            generatorSession.analysisStatus = payload.analysisStatus or "analysis-complete"
            generatorSession.selected = generatorSession.selected or {}
            updateGeneratorSummary(payload.analysisSummary)
            renderRecommendations()
            refreshGeneratedHandoff("Inspection handoff complete")
            generatorSession.hidden = false
            setWindowVisibility("generator")
            status.Text = "Inspection handoff complete. Generator window opened."
        end)
    end

    local function openGeneratorIfReady()
        if not generatorSession.sessionId then
            status.Text = "Generator session unavailable. Finish inspection handoff first."
            return
        end
        backend:getGameplayAnalysis(generatorSession.sessionId, function(analysisOk, analysisPayload)
            if analysisOk and type(analysisPayload) == "table" then
                generatorSession.analysisStatus = analysisPayload.analysisStatus or generatorSession.analysisStatus
                updateGeneratorSummary(analysisPayload.analysisSummary)
            elseif not analysisOk then
                updateGeneratorSummary("Analysis refresh failed: " .. describeBackendError(analysisPayload)
                    .. backendDiagnosticSuffix())
            end
            backend:getRecommendations(generatorSession.sessionId, function(success, payload)
                if success and type(payload) == "table" then
                    generatorSession.recommendations = payload.recommendations or {}
                    generatorSession.analysisStatus = payload.analysisStatus or generatorSession.analysisStatus
                    updateGeneratorSummary(payload.analysisSummary)
                    renderRecommendations()
                else
                    updateGeneratorSummary("Recommendation refresh failed: " .. describeBackendError(payload)
                        .. backendDiagnosticSuffix())
                end
                generatorSession.hidden = false
                setWindowVisibility("generator")
            end)
        end)
    end

    local function pollGeneration(jobId, startedAt, pollCount)
        local beganAt = startedAt or tick()
        local count = (pollCount or 0) + 1
        if tick() - beganAt > backendPollTimeoutSeconds() then
            resultStatus.Text = "Generation status timed out after "
                .. tostring(math.floor(backendPollTimeoutSeconds()))
                .. "s; retry OPEN RESULTS or regenerate." .. backendDiagnosticSuffix()
            generatorSession.pendingJobId = nil
            return
        end
        backend:pollGeneration(jobId, function(success, state)
            if not success or type(state) ~= "table" then
                resultStatus.Text = "Generation status failed: " .. describeBackendError(state)
                    .. backendDiagnosticSuffix()
                generatorSession.pendingJobId = nil
                return
            end
            local jobStatus = tostring(state.status or "unknown")
            if jobStatus == "completed" then
                backend:getGenerationResult(jobId, function(resultOk, resultPayload)
                    if not resultOk or type(resultPayload) ~= "table" then
                        resultStatus.Text = "Generation result retrieval failed: " .. describeBackendError(resultPayload)
                            .. backendDiagnosticSuffix()
                        generatorSession.pendingJobId = nil
                        return
                    end
                    generatorSession.pendingJobId = nil
                    local metadata = type(resultPayload.generationMetadata) == "table" and resultPayload.generationMetadata or {}
                    local selectedIds = metadata.selectedFeatureIds
                    local selectedLabels = type(metadata.selectedFeatureLabels) == "table"
                        and metadata.selectedFeatureLabels
                        or collectSelectedFeatureLabels(selectedIds)
                    local requestText = type(metadata.customRequest) == "string"
                        and metadata.customRequest
                        or trim(customRequestInput.Text:gsub("[%c]+", " "))
                    local statusLine = "Validation: syntax=" .. tostring(resultPayload.validation and resultPayload.validation.syntaxValid == true)
                        .. " | runtime=false | gameplay=false"
                    if type(resultPayload.versionId) == "string" and resultPayload.versionId ~= "" then
                        statusLine = statusLine .. " | version=" .. resultPayload.versionId
                    end
                    generatorSession.scripts[#generatorSession.scripts + 1] = {
                        script = resultPayload.script,
                        provider = resultPayload.provider,
                        generatedAt = resultPayload.generatedAt,
                        selectedFeatures = selectedLabels,
                        selectedFeatureIds = selectedIds,
                        customRequest = requestText,
                        statusLine = statusLine,
                        versionId = resultPayload.versionId,
                        versionNumber = resultPayload.versionNumber,
                        generationMetadata = metadata,
                    }
                    generatorSession.scriptIndex = #generatorSession.scripts
                    updateResultView()
                end)
                return
            end
            if jobStatus == "failed" or jobStatus == "error" then
                resultStatus.Text = "Generation job failed: " .. describeBackendError(state)
                    .. backendDiagnosticSuffix()
                generatorSession.pendingJobId = nil
                return
            end
            resultStatus.Text = "Generation status: " .. jobStatus .. " (poll " .. tostring(count) .. ")"
            task.delay(backendPollIntervalSeconds(), function()
                if alive and generatorSession.pendingJobId == jobId then
                    pollGeneration(jobId, beganAt, count)
                end
            end)
        end)
    end

    local function startGenerationRequest(isRevision)
        if not generatorSession.sessionId then
            updateGeneratorSummary("Generator session unavailable. Finish inspection handoff first.")
            return
        end
        local requestText = trim(customRequestInput.Text:gsub("[%c]+", " "))
        customRequestInput.Text = requestText
        local selectedIds = collectSelectedFeatureIds()
        if #selectedIds == 0 and requestText == "" then
            updateGeneratorSummary("Select evidence-supported features or enter a custom request first.")
            return
        end
        resultStatus.Text = "Generation status: queued"
        resultCode.Text = "-- Waiting for generation job completion..."
        resultVersion.Text = "Version: pending"
        generatorSession.hidden = false
        setWindowVisibility("results")
        local callback = function(success, payload)
            if not success or type(payload) ~= "table" then
                resultStatus.Text = "Generation request failed: " .. describeBackendError(payload)
                    .. backendDiagnosticSuffix()
                return
            end
            if type(payload.jobId) ~= "string" or payload.jobId == "" then
                resultStatus.Text = "Generation request failed: backend did not return a job ID."
                return
            end
            generatorSession.pendingJobId = payload.jobId
            resultStatus.Text = "Generation status: queued (" .. tostring(payload.jobId) .. ")"
            pollGeneration(payload.jobId, tick(), 0)
        end
        if isRevision then
            backend:requestRevision(
                generatorSession.sessionId,
                selectedIds,
                requestText,
                callback,
                activeRevisionVersionId()
            )
        else
            backend:requestGeneration(generatorSession.sessionId, selectedIds, requestText, callback, nil)
        end
    end

    table.insert(watchConnections, generatorButton.MouseButton1Click:Connect(function()
        startGenerationRequest(#generatorSession.scripts > 0)
    end))
    table.insert(watchConnections, generatorOpenResults.MouseButton1Click:Connect(function()
        generatorSession.hidden = false
        setWindowVisibility("results")
        updateResultView()
    end))
    table.insert(watchConnections, generatorBackInspector.MouseButton1Click:Connect(function()
        generatorSession.hidden = false
        setWindowVisibility("inspector")
    end))
    table.insert(watchConnections, resultBack.MouseButton1Click:Connect(function()
        generatorSession.hidden = false
        setWindowVisibility("generator")
    end))
    table.insert(watchConnections, resultPrev.MouseButton1Click:Connect(function()
        if #generatorSession.scripts == 0 then return end
        generatorSession.scriptIndex = math.max(1, generatorSession.scriptIndex - 1)
        updateResultView()
    end))
    table.insert(watchConnections, resultNext.MouseButton1Click:Connect(function()
        if #generatorSession.scripts == 0 then return end
        generatorSession.scriptIndex = math.min(#generatorSession.scripts, generatorSession.scriptIndex + 1)
        updateResultView()
    end))
    table.insert(watchConnections, resultCopy.MouseButton1Click:Connect(function()
        if type(setclipboard) ~= "function" then
            resultStatus.Text = "Copy unavailable in this executor"
            return
        end
        local ok = pcall(setclipboard, resultCode.Text)
        resultStatus.Text = ok and "Script copied to clipboard" or "Copy failed"
    end))
    table.insert(watchConnections, resultSave.MouseButton1Click:Connect(function()
        if type(writefile) ~= "function" then
            resultStatus.Text = "Save unavailable in this executor"
            return
        end
        local index = math.max(1, generatorSession.scriptIndex)
        local filename = "LycolesGeneratedScript_" .. tostring(game.PlaceId) .. "_v" .. tostring(index) .. ".lua"
        local ok, err = pcall(writefile, filename, resultCode.Text)
        resultStatus.Text = ok and ("Saved script to " .. filename) or ("Save failed: " .. tostring(err))
    end))
    table.insert(watchConnections, generatorMinimize.MouseButton1Click:Connect(hideAllWindows))
    table.insert(watchConnections, resultMinimize.MouseButton1Click:Connect(hideAllWindows))
    table.insert(watchConnections, UserInputService.InputBegan:Connect(function(input, gameProcessed)
        if gameProcessed then return end
        if input.KeyCode ~= Enum.KeyCode.RightShift then return end
        if generatorSession.hidden then
            restoreWindows()
        else
            hideAllWindows()
        end
    end))

    generationUi.ready = true
    generationUi.startGenerationHandoff = startGenerationHandoff
    generationUi.openGeneratorIfReady = openGeneratorIfReady
    generationUi.hideAllWindows = hideAllWindows
    generationUi.restoreWindows = restoreWindows
    generationUi.setWindowVisibility = setWindowVisibility
    generationUi.session = generatorSession
    generationUi.backendContract = {
        submitInspection = true,
        retrieveGameplayAnalysis = true,
        retrieveRecommendations = true,
        submitGenerationRequest = true,
        pollGenerationStatus = true,
        retrieveGeneratedScript = true,
        requestRevision = true,
        provider = backend.provider,
        anthropicAdapter = backend.anthropicAdapter,
        supportsBackendDiagnostics = type(backend.getDiagnostics) == "function",
        pollIntervalSeconds = backendPollIntervalSeconds(),
        pollTimeoutSeconds = backendPollTimeoutSeconds(),
    }

    _G.LycolesGenerationSession = function()
        local diagnostics = nil
        if type(backend.getDiagnostics) == "function" then
            local ok, payload = pcall(function() return backend:getDiagnostics() end)
            diagnostics = ok and payload or nil
        end
        return {
            sessionId = generatorSession.sessionId,
            activeView = generatorSession.activeView,
            hidden = generatorSession.hidden,
            recommendationCount = #generatorSession.recommendations,
            generatedVersionCount = #generatorSession.scripts,
            pendingJobId = generatorSession.pendingJobId,
            provider = backend.provider,
            anthropicConfigured = backend.anthropicAdapter.configured,
            diagnostics = diagnostics,
        }
    end

    updateGeneratorSummary("Finish inspection handoff to unlock generation recommendations.")
    renderRecommendations()
    updateResultView()
    end

    initializeGenerationUi()
end

do
local function boundedResultText(value,limit)
    return type(value)=="string" and #value>=1 and #value<=limit
        and value:find("[%c]")==nil
end
local function boundedResultInteger(value,maximum)
    return type(value)=="number" and value>=0 and value<=maximum and value%1==0
end
local function falseResultClaims(claims)
    return type(claims)=="table" and claims.sourceAuthenticityVerified==false
        and claims.causalityProven==false and claims.serverAuthorityVerified==false
        and claims.runtimeVerified==false and claims.gameplayVerified==false
        and claims.actionOutcomesVerified==false
end
local function validateWorkflowSelection(selection)
    if type(selection)~="table" or type(selection.available)~="boolean"
        or type(selection.candidates)~="table" or #selection.candidates>20
        or not boundedResultInteger(selection.totalCandidates,1000000)
        or not boundedResultInteger(selection.shownCandidates,20)
        or not boundedResultInteger(selection.omittedCandidates,1000000)
        or selection.shownCandidates~=#selection.candidates
        or selection.totalCandidates~=#selection.candidates+selection.omittedCandidates then
        return false
    end
    local diagnostics=selection.planningDiagnostics
    if diagnostics~=nil then
        local fields={"transactionGroups","linkedTransactions","singletonTransactions",
            "multiEventTransactions","transactionsWithInsufficientGenerationReadySteps",
            "partiallyMappedTransactions","transactionsOverStepBound","workflowCandidates",
            "unlinkedEvents","executionReadyWorkflows"}
        local statuses={
            ["execution-ready-candidates"]=true,["review-only-candidates"]=true,
            ["no-multi-step-generation-ready-contract"]=true,
            ["singleton-transactions-only"]=true,["no-explicit-linkage"]=true,
            ["no-interaction-events"]=true}
        if type(diagnostics)~="table" or statuses[diagnostics.status]~=true
            or diagnostics.readinessImpact~="limitations-only"
            or diagnostics.causalityProven~=false or diagnostics.runtimeVerified~=false
            or diagnostics.gameplayVerified~=false then return false end
        for _,field in ipairs(fields) do
            if not boundedResultInteger(diagnostics[field],10000000) then return false end
        end
        if diagnostics.transactionGroups~=diagnostics.singletonTransactions
                +diagnostics.multiEventTransactions
            or diagnostics.linkedTransactions~=diagnostics.multiEventTransactions
            or diagnostics.workflowCandidates~=selection.totalCandidates
            or diagnostics.transactionsWithInsufficientGenerationReadySteps
                >diagnostics.multiEventTransactions
            or diagnostics.partiallyMappedTransactions>diagnostics.workflowCandidates
            or diagnostics.transactionsOverStepBound>diagnostics.workflowCandidates
            or diagnostics.executionReadyWorkflows>diagnostics.workflowCandidates then return false end
        local expected
        if diagnostics.executionReadyWorkflows>0 then expected="execution-ready-candidates"
        elseif diagnostics.workflowCandidates>0 then expected="review-only-candidates"
        elseif diagnostics.multiEventTransactions>0 then
            expected="no-multi-step-generation-ready-contract"
        elseif diagnostics.singletonTransactions>0 then expected="singleton-transactions-only"
        elseif diagnostics.unlinkedEvents>0 then expected="no-explicit-linkage"
        else expected="no-interaction-events" end
        if diagnostics.status~=expected then return false end
    end

    local selectedId=selection.selectedCandidateId
    if selectedId~=nil and not boundedResultText(selectedId,120) then return false end
    local validReason={
        ["selected-highest-ranked-execution-ready-candidate"]=true,
        ["not-execution-ready"]=true,["lower-request-evidence-score"]=true,
        ["more-user-involvement-tiebreak"]=true,["stable-identity-tiebreak"]=true
    }
    local validMode={["review-only"]=true,["mixed-guided"]=true,["bounded-automatic"]=true}
    local selectedCount=0
    for _,item in ipairs(selection.candidates) do
        if type(item)~="table" or not boundedResultText(item.candidateId,120)
            or not boundedResultInteger(item.requestScore,10000)
            or type(item.matchedTerms)~="table" or #item.matchedTerms>128
            or validMode[item.executionMode]~=true or type(item.executionReady)~="boolean"
            or type(item.selected)~="boolean" or validReason[item.selectionReason]~=true then
            return false
        end
        local previous=nil
        for _,term in ipairs(item.matchedTerms) do
            if not boundedResultText(term,80) or term:match("^[a-z0-9]+$")==nil
                or previous~=nil and term<=previous then return false end
            previous=term
        end
        if (item.requestScore>0)~=(#item.matchedTerms>0) then return false end
        if item.selected then
            selectedCount=selectedCount+1
            if item.candidateId~=selectedId
                or item.selectionReason~="selected-highest-ranked-execution-ready-candidate" then
                return false
            end
        end
    end
    if selectedCount~=(selectedId~=nil and 1 or 0) then return false end
    if selection.available==false and (selection.totalCandidates~=0 or selectedId~=nil) then
        return false
    end
    return true
end
local function validateGuidedFeedbackCorrelation(correlation,selectedWorkflowId)
    if correlation==nil then return true end
    if type(correlation)~="table" or type(correlation.available)~="boolean"
        or not falseResultClaims(correlation.claims) then return false end
    if correlation.available==false then
        return correlation.readinessImpact=="none" and boundedResultText(correlation.reason,160)
    end
    if correlation.schemaVersion~="116.guided-workflow-feedback-aggregate.1"
        or correlation.readinessImpact~="informational-only"
        or correlation.candidateId~=selectedWorkflowId
        or not boundedResultText(correlation.candidateId,160)
        or type(correlation.workflowPlanSHA256)~="string"
        or #correlation.workflowPlanSHA256~=64
        or correlation.workflowPlanSHA256:match("^[a-f0-9]+$")==nil
        or type(correlation.completeSequenceRecurrenceObserved)~="boolean"
        or type(correlation.summary)~="table" or type(correlation.steps)~="table"
        or #correlation.steps<1 or #correlation.steps>64 then return false end
    local summary=correlation.summary
    local summaryFields={"sessions","runs","submittedEntries","activationEventsObserved",
        "expectedChangesObserved","completeClientObservationSequences",
        "sessionsWithCompleteClientObservationSequence","stepsWithStatusConflict"}
    for _,field in ipairs(summaryFields) do
        if not boundedResultInteger(summary[field],1000000) then return false end
    end
    if correlation.completeSequenceRecurrenceObserved
            ~=(summary.sessionsWithCompleteClientObservationSequence>=2)
        or summary.sessions<1
        or summary.sessionsWithCompleteClientObservationSequence>summary.sessions
        or summary.completeClientObservationSequences>summary.runs
        or summary.expectedChangesObserved>summary.activationEventsObserved
        or summary.activationEventsObserved>summary.submittedEntries then return false end
    local validStatus={["expected-change-observed"]=true,["outcome-not-observed"]=true,
        ["activation-timeout"]=true,["control-or-state-unavailable"]=true,
        ["metadata-drift"]=true,["state-unreadable"]=true}
    local validExpected={increased=true,decreased=true,changed=true}
    local validScalar={boolean=true,number=true,string=true}
    local totalAttempts,totalActivations,totalChanges,totalConflicts=0,0,0,0
    for index,step in ipairs(correlation.steps) do
        if type(step)~="table" or step.stepSequence~=index
            or not boundedResultText(step.targetPath,512)
            or not boundedResultText(step.outcomeKey,256)
            or validExpected[step.expected]~=true or type(step.statuses)~="table"
            or type(step.observedScalarTypes)~="table"
            or type(step.statusConflictObserved)~="boolean"
            or type(step.statusConflictAcrossSessions)~="boolean"
            or type(step.scalarTypeConflictObserved)~="boolean"
            or type(step.expectedDirectionAcrossMultipleSessions)~="boolean" then return false end
        local countFields={"attempts","sessionsObserved","activationEventsObserved",
            "expectedChangesObserved","sessionsWithExpectedChange"}
        for _,field in ipairs(countFields) do
            if not boundedResultInteger(step[field],1000000) then return false end
        end
        local statusKinds,statusCount=0,0
        for statusValue,count in pairs(step.statuses) do
            if validStatus[statusValue]~=true or not boundedResultInteger(count,1000000)
                or count<1 then return false end
            statusKinds=statusKinds+1;statusCount=statusCount+count
        end
        local previous=nil
        for _,scalarType in ipairs(step.observedScalarTypes) do
            if validScalar[scalarType]~=true or previous~=nil and scalarType<=previous then return false end
            previous=scalarType
        end
        if statusCount~=step.attempts
            or step.expectedChangesObserved>step.activationEventsObserved
            or step.activationEventsObserved>step.attempts
            or step.sessionsWithExpectedChange>step.sessionsObserved
            or step.statusConflictObserved~=(statusKinds>1)
            or step.scalarTypeConflictObserved~=(#step.observedScalarTypes>1)
            or step.expectedDirectionAcrossMultipleSessions~=(step.sessionsWithExpectedChange>=2) then
            return false
        end
        totalAttempts=totalAttempts+step.attempts
        totalActivations=totalActivations+step.activationEventsObserved
        totalChanges=totalChanges+step.expectedChangesObserved
        if step.statusConflictObserved then totalConflicts=totalConflicts+1 end
    end
    return totalAttempts==summary.submittedEntries
        and totalActivations==summary.activationEventsObserved
        and totalChanges==summary.expectedChangesObserved
        and totalConflicts==summary.stepsWithStatusConflict
end

local function validateGeneratedObservationBaseline(value,workflow)
    if value==nil then return true end
    if type(value)~="table" or value.readinessImpact~="limitations-only"
        or value.causalityProven~=false or value.runtimeVerified~=false
        or value.gameplayVerified~=false or type(value.possibleSynchronousLoss)~="boolean" then
        return false
    end
    local total=workflow and value.steps or value.events
    local pre=workflow and value.preActivationSteps or value.preActivationEvents
    local callback=workflow and value.activationCallbackSteps or value.activationCallbackEvents
    local unknown=workflow and value.unknownTimingSteps or value.unknownTimingEvents
    if not boundedResultInteger(total,2000) or total<1
        or not boundedResultInteger(pre,2000) or not boundedResultInteger(callback,2000)
        or not boundedResultInteger(unknown,2000) or total~=pre+callback+unknown
        or value.possibleSynchronousLoss~=(callback>0 or unknown>0) then return false end
    local expected=unknown>0 and "timing-unknown" or callback>0 and "callback-fallback-present"
        or workflow and "pre-activation-baseline-available-for-all-steps"
        or "pre-activation-baseline-available-for-all-observations"
    return value.classification==expected
end

local function validateInteractionObservationCoverage(value)
    if value==nil then return true end
    if type(value)~="table" or type(value.available)~="boolean"
        or value.readinessImpact~="limitations-only" or value.causalityProven~=false
        or value.runtimeVerified~=false or value.gameplayVerified~=false
        or type(value.limitations)~="table" or #value.limitations>8 then return false end
    for _,item in ipairs(value.limitations) do if not boundedResultText(item,160) then return false end end
    if value.available==false then
        return value.classification=="unavailable-legacy" and value.evidenceLossPossible==nil
    end
    local counts={value.callbacksFired,value.preActivationBaselinesUsed,value.callbackBaselinesUsed,
        value.pendingObservationEvents,value.observationWindowsExpected,
        value.observationWindowsCompleted,value.observationWindowsFailed}
    for _,count in ipairs(counts) do if not boundedResultInteger(count,10000000) then return false end end
    if value.preActivationCaptureFailures~=nil
        and not boundedResultInteger(value.preActivationCaptureFailures,10000000) then return false end
    if value.observationWindowAccountingValid~=true
        or type(value.evidenceLossPossible)~="boolean"
        or value.preActivationBaselinesUsed+value.callbackBaselinesUsed~=value.callbacksFired
        or value.observationWindowsCompleted+value.observationWindowsFailed
            +value.pendingObservationEvents~=value.observationWindowsExpected then return false end
    local knownPossible=value.callbackBaselinesUsed>0 or value.pendingObservationEvents>0
        or value.observationWindowsFailed>0
    local possible=value.evidenceLossPossible
    if value.preActivationCaptureFailures~=nil then
        possible=knownPossible or value.preActivationCaptureFailures>0
    end
    if knownPossible and value.evidenceLossPossible~=true then return false end
    local expected=possible and "possible-evidence-loss"
        or value.callbacksFired==0 and "accounted-no-interactions"
        or "accounted-pre-activation-observation"
    return value.evidenceLossPossible==possible and value.classification==expected
end


local function validateGeneratedReadiness(result)
    if result.schemaVersion=="110.generated-result.1" then return true,nil end
    if result.schemaVersion~="113.generated-result.1" then return false,nil end
    local readiness=result.generationReadiness
    if type(readiness)~="table" or readiness.schemaVersion~="113.generation-readiness.1"
        or readiness.placeId~=result.placeId or readiness.scanId~=result.scanId then
        return false,nil
    end
    local claims=readiness.claims
    if type(claims)~="table" or claims.sourceAuthenticityVerified~=false
        or claims.causalityProven~=false or claims.serverAuthorityVerified~=false
        or claims.runtimeVerified~=false or claims.gameplayVerified~=false
        or claims.actionOutcomesVerified~=false then
        return false,nil
    end
    local workflowSelection=readiness.workflowSelection
    if not validateWorkflowSelection(workflowSelection)
        or not validateGuidedFeedbackCorrelation(readiness.guidedWorkflowFeedbackCorrelation,
            workflowSelection.selectedCandidateId)
        or not validateInteractionObservationCoverage(readiness.interactionObservationCoverage) then
        return false,nil
    end
    local request=readiness.request
    local validStatus={
        ["no-capability-requested"]=true,["generated-bounded-subset"]=true,
        ["evidence-only-no-replay-contract"]=true,["unsupported-by-current-evidence"]=true
    }
    if type(request)~="table" or request.request~=result.requestedCapability
        or validStatus[request.status]~=true
        or request.fullRequestImplemented~=false or request.implementationReady~=false
        or request.runtimeVerified~=false or request.gameplayVerified~=false
        or request.causalityProven~=false or request.actionOutcomesVerified~=false
        or type(request.generatedSubsetAvailable)~="boolean"
        or type(request.supportedSubset)~="table" or #request.supportedSubset>16
        or type(request.matchedGeneratedCapabilityIds)~="table"
        or #request.matchedGeneratedCapabilityIds>64 then
        return false,nil
    end
    for _,item in ipairs(request.supportedSubset) do
        if not boundedResultText(item,160) then return false,nil end
    end
    local matchedSeen={}
    for _,item in ipairs(request.matchedGeneratedCapabilityIds) do
        if not boundedResultText(item,80) or matchedSeen[item] then return false,nil end
        matchedSeen[item]=true
    end
    local generated=readiness.generatedCapabilities
    local unavailable=readiness.unavailableRequestedBehavior
    local discovery=readiness.discoveryOnlyCapabilities
    if type(generated)~="table" or #generated>64 or type(unavailable)~="table"
        or #unavailable>16 or type(discovery)~="table" or #discovery>16 then
        return false,nil
    end
    local generatedSeen={}
    local workflowCapabilityId=nil
    local validStepKind={["guided-gui-activation-trial"]=true,
        ["official-tool-activation-trial"]=true,["proximity-prompt-trial"]=true}
    for _,item in ipairs(generated) do
        if type(item)~="table" or not boundedResultText(item.id,80) or generatedSeen[item.id]
            or item.runtimeVerified~=false or item.gameplayVerified~=false
            or item.causalityProven~=false or item.actionOutcomeVerified~=false then
            return false,nil
        end
        local workflowKind=item.kind=="mixed-action-workflow-trial"
        if not validateGeneratedObservationBaseline(item.observationBaseline,workflowKind) then
            return false,nil
        end
        if workflowKind then
            local expectedMode=item.manualGuiActivationRequired and "mixed-guided" or "bounded-automatic"
            if workflowCapabilityId~=nil or not boundedResultText(item.candidateId,120)
                or not boundedResultText(item.transactionId,200)
                or item.executionMode~=expectedMode
                or not boundedResultInteger(item.stepCount,64) or item.stepCount<2
                or item.observationBaseline~=nil and item.observationBaseline.steps~=item.stepCount
                or type(item.stepKinds)~="table" or #item.stepKinds~=item.stepCount
                or type(item.targetPaths)~="table" or #item.targetPaths~=item.stepCount
                or type(item.requestMatchedTerms)~="table" or #item.requestMatchedTerms>128
                or not boundedResultInteger(item.requestMatchScore,10000)
                or type(item.manualGuiActivationRequired)~="boolean"
                or item.automaticallyExecutable~=(not item.manualGuiActivationRequired)
                or item.operatorStartRequired~=true or item.stopOnFirstUnobservedOutcome~=true then
                return false,nil
            end
            for index,stepKind in ipairs(item.stepKinds) do
                if validStepKind[stepKind]~=true
                    or not boundedResultText(item.targetPaths[index],500) then return false,nil end
            end
            local previous=nil
            for _,term in ipairs(item.requestMatchedTerms) do
                if not boundedResultText(term,80) or term:match("^[a-z0-9]+$")==nil
                    or previous~=nil and term<=previous then return false,nil end
                previous=term
            end
            if (item.requestMatchScore>0)~=(#item.requestMatchedTerms>0) then return false,nil end
            workflowCapabilityId=item.candidateId
        else
            if validStepKind[item.kind]~=true
                or item.kind=="guided-gui-activation-trial" and
                    (item.automaticActivation~=false or item.manualActivationRequired~=true
                        or item.exactControlHighlighting~=true)
                or not boundedResultText(item.targetLabel,120)
                or not boundedResultText(item.selectedOutcomeKey,200)
                or (item.expectedChange~="increased" and item.expectedChange~="decreased"
                    and item.expectedChange~="changed") then return false,nil end
        end
        generatedSeen[item.id]=true
    end
    if workflowCapabilityId~=workflowSelection.selectedCandidateId then return false,nil end
    local generatedStatus=request.status=="generated-bounded-subset"
    if ((result.requestedCapability==nil)~=(request.status=="no-capability-requested"))
        or generatedStatus~=request.generatedSubsetAvailable
        or generatedStatus~=(#request.matchedGeneratedCapabilityIds>0)
        or generatedStatus~=(#request.supportedSubset>0) then return false,nil end
    for identifier in pairs(matchedSeen) do
        if not generatedSeen[identifier] then return false,nil end
    end

    for _,item in ipairs(unavailable) do
        if type(item)~="table" or not boundedResultText(item.id,80)
            or item.status~="unavailable" then return false,nil end
    end
    for _,item in ipairs(discovery) do
        if type(item)~="table" or not boundedResultText(item.family,80)
            or type(item.candidateCount)~="number" or item.candidateCount<0
            or item.candidateCount>1000000 or item.candidateCount%1~=0
            or type(item.observedCount)~="number" or item.observedCount<0
            or item.observedCount>item.candidateCount or item.observedCount%1~=0
            or item.replayContractAvailable~=false then return false,nil end
    end
    return true,readiness
end

loadGeneratedResult.MouseButton1Click:Connect(function()
    if type(readfile)~="function" then
        generatedStatus.Text="Result loading unavailable: readfile is not supported."
        return
    end
    local filename="Lycoles-"..tostring(game.PlaceId).."-generated-result.json"
    local readOk,raw=pcall(readfile,filename)
    if not readOk or type(raw)~="string" or #raw>1200000 then
        generatedStatus.Text="Result load failed: expected bounded file "..filename
        return
    end
    local decodeOk,result=pcall(function() return HttpService:JSONDecode(raw) end)
    local code=decodeOk and type(result)=="table" and result.generatedCode or nil
    local schemaValid=decodeOk and type(result)=="table" and
        (result.schemaVersion=="110.generated-result.1"
            or result.schemaVersion=="113.generated-result.1")
    local readinessValid,readiness=false,nil
    if schemaValid then readinessValid,readiness=validateGeneratedReadiness(result) end
    local valid=schemaValid and readinessValid
        and result.placeId==game.PlaceId and type(result.scanId)=="string"
        and result.staticValidationPassed==true and result.packageAuthenticityVerified==false
        and result.runtimeVerified==false and result.gameplayVerified==false
        and result.executionAuthorized==false and type(code)=="string" and #code<=1000000
        and code:find("assert(game.PlaceId == "..tostring(game.PlaceId),1,true)~=nil
    if not valid then
        generatedStatus.Text="Result rejected: schema, place guard, readiness, or verification claims are invalid."
        return
    end
    generatedCodeOutput.Text=code
    if readiness then
        local generated=readiness.generatedCapabilities
        local unavailable={}
        for index,item in ipairs(readiness.unavailableRequestedBehavior) do
            if index>4 then break end unavailable[#unavailable+1]=item.id
        end
        local details={"Loaded display-only result for scan "..result.scanId,
            "Readiness: "..readiness.request.status,
            "Generated bounded capabilities: "..tostring(#generated),
            "Full request implemented: false | Runtime/gameplay verified: false"}
        local coverage=readiness.interactionObservationCoverage
        if type(coverage)=="table" then
            if coverage.available then
                details[#details+1]="Observation coverage: "..coverage.classification.." | pre="
                    ..tostring(coverage.preActivationBaselinesUsed).." callback="
                    ..tostring(coverage.callbackBaselinesUsed).." | causality unproven"
            else
                details[#details+1]="Observation coverage: unavailable for legacy evidence"
            end
        end
        local planning=readiness.workflowSelection.planningDiagnostics
        if type(planning)=="table" then
            details[#details+1]="Workflow planning: "..planning.status.." | shared="
                ..tostring(planning.multiEventTransactions).." singleton="
                ..tostring(planning.singletonTransactions).." unlinked="
                ..tostring(planning.unlinkedEvents).." | limitations only"
        end

        local workflowCapability=nil
        local singleCapability=nil
        for _,item in ipairs(generated) do
            if item.kind=="mixed-action-workflow-trial" then workflowCapability=item
            elseif singleCapability==nil then singleCapability=item end
        end
        if workflowCapability then
            details[#details+1]="Workflow: "..workflowCapability.candidateId.." | "
                ..workflowCapability.executionMode.." | "..tostring(workflowCapability.stepCount).." steps"
        elseif singleCapability then
            details[#details+1]="Evidence: "..singleCapability.targetLabel.." -> "
                ..singleCapability.selectedOutcomeKey.." "..singleCapability.expectedChange
        else
            details[#details+1]="Evidence: no generated replay capability"
        end
        local selectedCapability=workflowCapability or singleCapability
        local selectedBaseline=selectedCapability and selectedCapability.observationBaseline or nil
        if type(selectedBaseline)=="table" then
            details[#details+1]="Selected evidence baseline: "..selectedBaseline.classification
                .." | limitations only; not causal proof"
        end

        local correlation=readiness.guidedWorkflowFeedbackCorrelation
        if type(correlation)=="table" and correlation.available then
            local summary=correlation.summary
            details[#details+1]="Workflow feedback: "..tostring(summary.sessions).." sessions | "
                ..tostring(summary.completeClientObservationSequences)
                .." complete client-observation sequences | informational only"
            local statusOrder={"expected-change-observed","outcome-not-observed",
                "activation-timeout","control-or-state-unavailable","metadata-drift","state-unreadable"}
            for index,step in ipairs(correlation.steps) do
                if index>4 then break end
                local statuses={}
                for _,statusValue in ipairs(statusOrder) do
                    local count=step.statuses[statusValue]
                    if type(count)=="number" and count>0 then
                        statuses[#statuses+1]=statusValue.."="..tostring(count)
                    end
                end
                local path=step.targetPath
                if #path>72 then path=path:sub(1,69).."..." end
                details[#details+1]="Step "..tostring(index).." "..path..": "
                    ..(#statuses>0 and table.concat(statuses,", ") or "not observed")
                    .." | expected changes "..tostring(step.expectedChangesObserved)
                    .."/"..tostring(step.attempts)
            end
            if #correlation.steps>4 then
                details[#details+1]="Workflow feedback: "..tostring(#correlation.steps-4)
                    .." additional steps omitted from this display"
            end
        elseif type(correlation)=="table" then
            details[#details+1]="Workflow feedback: unavailable ("..correlation.reason..")"
        end
        details[#details+1]="Unsupported: "
            ..(#unavailable>0 and table.concat(unavailable,", ") or "see packaged limitations")
        details[#details+1]="Static validation is package-reported; package authenticity, runtime, execution, and gameplay remain unverified."
        generatedStatus.TextSize=11
        generatedStatus.Text=table.concat(details,"\n")
    else
        generatedStatus.Text="Loaded legacy display-only offline result for scan "..result.scanId
            ..". Static validation is package-reported; package authenticity, runtime, execution, and gameplay remain unverified."
    end
    showGeneratedScriptPane("generated")
end)
end

_G.LycolesInspectorClose = function()
    stopWorkflowRecording("inspector-closed")
    uploadState.inspectionActive=false
    uploadState.observationGeneration=uploadState.observationGeneration+1
    WORKFLOW_HELPERS.disconnectObservationConnections()
    if type(_G.LycolesStopTargetedCapture)=="function" then
        pcall(_G.LycolesStopTargetedCapture,"inspector-closed")
    end
    alive = false
    uploadGeneration = uploadGeneration + 1
    for _, connection in ipairs(watchConnections) do connection:Disconnect() end
    dragEndConnection:Disconnect()
    dragMoveConnection:Disconnect()
    generationUi.ready = false
    generationUi.session = nil
    generationUi.backendContract = nil
    _G.LycolesGenerationUi = nil
    _G.LycolesGenerationSession = nil
    _G.LycolesAiReportDebug = nil
    gui:Destroy()
end

-- Return a verified acknowledgement; never log the secret-bearing endpoint.
