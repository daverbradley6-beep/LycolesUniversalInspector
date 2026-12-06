local EVIDENCE_HELPERS = {}
do
local FEATURE_TERMS = {
 training={"training","gym","strength","agility","treadmill"},
 progression={"progression","bubble","capacity","blow","farm"},
 rebirth={"rebirth"}, pets={"pet","hatch","egg"},
 shops={"shop","purchase","store","sell","upgrade"}, travel={"teleport","portal"},
 bosses={"boss","arena"}, quests={"quest","mission"},
 combat={"combat","attack","damage","weapon","gun","ammo","reload","shoot"}, inventory={"inventory","equip"},
 rewards={"reward","claim"}
}
-- Readiness is evidence-based: discovery never implies a working feature.
-- Compare successive client-visible snapshots without treating changes as proof of cause.
local previousFeatureSnapshot = nil
local featureInteractions = {}
local function featureForName(name)
    local separated = tostring(name):gsub("(%l)(%u)", "%1 %2"):gsub("(%u)(%u%l)", "%1 %2")
    local tokens = {}
    for token in separated:lower():gmatch("[%a%d]+") do tokens[token] = true end
    local matches = {}
    for feature, terms in pairs(FEATURE_TERMS) do
        for _, term in ipairs(terms) do
            if tokens[term] or tokens[term.."s"] or (term=="rebirth" and tokens.rebirthing) then
                matches[#matches+1] = feature
                break
            end
        end
    end
    return #matches == 1 and matches[1] or nil, #matches
end
-- Local-only bounded snapshots. No player IDs, chat, text fields or server claims.
local function interactionGuiContext(obj)
    local context = {ancestors={}, visibleMenus={}}
    local node = obj.Parent
    for i=1,8 do
        if not node then break end
        context.ancestors[#context.ancestors+1] = node.Name:sub(1,80)
        if node:IsA("ScreenGui") then
            context.screenGui = node.Name
            context.screenEnabled = node.Enabled
        elseif node:IsA("GuiObject") and node.Visible and #context.visibleMenus < 4 then
            context.visibleMenus[#context.visibleMenus+1] = node.Name:sub(1,80)
        end
        node = node.Parent
    end
    return context
end

local function guiControlSnapshot(obj)
    local text,interactable="",nil
    pcall(function() text=obj.Text end)
    pcall(function() interactable=obj.Interactable end)
    local ancestorVisible,screenEnabled,withinScrollingBounds=true,true,true
    local current=obj.Parent
    while current do
        if current:IsA("GuiObject") then
            if not current.Visible then ancestorVisible=false end
            if current:IsA("ScrollingFrame") then
                local targetPosition,targetSize=obj.AbsolutePosition,obj.AbsoluteSize
                local framePosition,frameSize=current.AbsolutePosition,current.AbsoluteSize
                local intersects=targetPosition.X+targetSize.X>framePosition.X
                    and targetPosition.Y+targetSize.Y>framePosition.Y
                    and targetPosition.X<framePosition.X+frameSize.X
                    and targetPosition.Y<framePosition.Y+frameSize.Y
                if not intersects then withinScrollingBounds=false end
            end
        elseif current:IsA("ScreenGui") and not current.Enabled then
            screenEnabled=false
        end
        if current:IsA("PlayerGui") then break end
        current=current.Parent
    end
    local visible=obj.Visible and ancestorVisible and screenEnabled
    return {controlClass=obj.ClassName,text=tostring(text or ""):sub(1,100):gsub("[%c]"," "),
        visible=obj.Visible,active=obj.Active,selectable=obj.Selectable,
        autoButtonColor=obj.AutoButtonColor,interactable=interactable,
        ancestorVisible=ancestorVisible,screenEnabled=screenEnabled,
        withinScrollingBounds=withinScrollingBounds,effectiveVisible=visible}
end

local function interactionPathIdentity(obj,root,label)
    local identity,current={},obj
    while current and current~=root and #identity<20 do
        local ordinal=1
        local parent=current.Parent
        if parent then
            for _,sibling in ipairs(parent:GetChildren()) do
                if sibling==current then break end
                if sibling.Name==current.Name and sibling.ClassName==current.ClassName then ordinal=ordinal+1 end
            end
        end
        local currentName=tostring(current.Name) local currentClass=tostring(current.ClassName)
        if #currentName>100 or #currentClass>100 then return nil end
        table.insert(identity,1,{name=currentName,className=currentClass,ordinal=ordinal})
        current=parent
    end
    local rootName=tostring(label) local rootClass=tostring(root.ClassName)
    if current~=root or #rootName>100 or #rootClass>100 then return nil end
    table.insert(identity,1,{name=rootName,className=rootClass,ordinal=1})
    local names={} for _,segment in ipairs(identity) do names[#names+1]=segment.name end
    if #table.concat(names,".")>400 then return nil end
    return identity
end


-- Capture nearby GUI state without collecting text, input contents or private data.
local function safeNearbyGuiState(obj)
    local result, count = {}, 0
    if not obj:IsA("GuiObject") then return result end
    local menu = obj.Parent
    while menu and not menu:IsA("ScreenGui") do
        if menu:IsA("GuiObject") and (menu.Name:lower():find("menu",1,true)
            or menu.Name:lower():find("base",1,true)) then break end
        menu = menu.Parent
    end
    if not menu or menu:IsA("ScreenGui") then menu = obj.Parent end
    if not menu then return result end
    local ok, descendants = pcall(function() return menu:GetDescendants() end)
    if not ok then return result end
    for _, node in ipairs(descendants) do
        if count >= 160 then break end
        if node:IsA("GuiObject") then
            local segments, parent = {}, node
            while parent and parent ~= menu and #segments < 7 do
                table.insert(segments,1,parent.Name)
                parent=parent.Parent
            end
            local key=table.concat(segments,"/"):sub(1,180)
            if key ~= "" and not key:lower():find("password",1,true) then
                result[key] = {visible=node.Visible,node=node}
                if node:IsA("GuiButton") then
                    result[key].active=node.Active
                end
                count=count+1
            end
        end
    end
    return result
end
local function guiTransitionIdentity(sample,fallbackPath)
    local node=sample and sample.node
    local guiRoot=player:FindFirstChildOfClass("PlayerGui")
    if not node or not guiRoot then return fallbackPath,nil end
    local pathIdentity=interactionPathIdentity(node,guiRoot,"PlayerGui")
    if not pathIdentity then return fallbackPath,nil end
    local names={}
    for _,segment in ipairs(pathIdentity) do names[#names+1]=segment.name end
    local path=table.concat(names,".")
    if path:lower():find("password",1,true) then return fallbackPath,nil end
    return path,pathIdentity
end

local function guiChangeLess(a,b)
    if a.path~=b.path then return a.path<b.path end
    local left,right=a.pathIdentity or {},b.pathIdentity or {}
    for index=1,math.min(#left,#right) do
        if left[index].className~=right[index].className then
            return left[index].className<right[index].className
        end
        if left[index].ordinal~=right[index].ordinal then
            return left[index].ordinal<right[index].ordinal
        end
    end
    return #left<#right
end

local function compareNearbyGuiState(before, after)
    local changes={}
    for key, value in pairs(before) do
        local nextValue=after[key]
        if nextValue and (value.visible ~= nextValue.visible or value.active ~= nextValue.active) then
            local path,pathIdentity=guiTransitionIdentity(nextValue,key)
            changes[#changes+1]={path=path,pathIdentity=pathIdentity,
                beforeVisible=value.visible,afterVisible=nextValue.visible,
                beforeActive=value.active,afterActive=nextValue.active}
        end
    end
    for key, value in pairs(after) do
        if not before[key] then
            local path,pathIdentity=guiTransitionIdentity(value,key)
            changes[#changes+1]={path=path,pathIdentity=pathIdentity,
                transition="appeared",afterVisible=value.visible,afterActive=value.active}
        end
    end
    for key, value in pairs(before) do
        if not after[key] then
            local path,pathIdentity=guiTransitionIdentity(value,key)
            changes[#changes+1]={path=path,pathIdentity=pathIdentity,
                transition="disappeared",beforeVisible=value.visible,beforeActive=value.active}
        end
    end
    table.sort(changes,guiChangeLess)
    while #changes>LIMITS.maxGuiChanges do table.remove(changes) end
    return changes
end
local function stateValueIdentity(obj,root)
    local identity,current={},obj
    while current and current~=root and #identity<6 do
        local ordinal=1 local parent=current.Parent
        if parent then
            for _,sibling in ipairs(parent:GetChildren()) do
                if sibling==current then break end
                if sibling.Name==current.Name and sibling.ClassName==current.ClassName then ordinal=ordinal+1 end
            end
        end
        local currentName=tostring(current.Name) local currentClass=tostring(current.ClassName)
        if #currentName>100 or #currentClass>100 then return nil end
        table.insert(identity,1,{name=currentName,className=currentClass,ordinal=ordinal})
        current=parent
    end
    local rootName=tostring(root.Name) local rootClass=tostring(root.ClassName)
    if current~=root or #rootName>100 or #rootClass>100 then return nil end
    table.insert(identity,1,{name=rootName,className=rootClass,ordinal=1})
    local names={} for _,segment in ipairs(identity) do names[#names+1]=segment.name end
    if #table.concat(names,".")>180 then return nil end
    return identity
end

local function safeInteractionState(options)
    local started=os.clock()
    options=type(options)=="table" and options or {}
    local candidateBudget=options.candidateBudget or LIMITS.maxStateSnapshotCandidates
    if type(candidateBudget)~="number" or candidateBudget<24 then candidateBudget=24 end
    candidateBudget=math.floor(candidateBudget)
    if candidateBudget>LIMITS.maxStateSnapshotCandidates then
        candidateBudget=LIMITS.maxStateSnapshotCandidates
    end
    local includeHudSignals=options.includeHudSignals~=false
    local includeInventory=options.includeInventory~=false
    local hudSignalLimit=type(options.hudSignalLimit)=="number"
        and math.max(0,math.floor(options.hudSignalLimit)) or 28
    local state,identities,count = {},{},0
    local function addState(key,value,identity)
        if count>=candidateBudget then return end
        if type(key)~="string" or #key==0 or #key>220 then return end
        local valueType=type(value)
        if valueType=="number" then
            if value~=value or math.abs(value)>1e12 then return end
        elseif valueType~="boolean" and valueType~="string" then
            return
        end
        if valueType=="string" and #value>120 then
            value=value:sub(1,120)
        end
        if state[key]==nil then
            state[key]=value
            identities[key]=identity
            count=count+1
        else
            identities[key]=nil
        end
    end

    local roots = {}
    for _, name in ipairs({"leaderstats", "Data"}) do
        local root = player:FindFirstChild(name)
        if root then roots[#roots+1] = root end
    end
    for _, root in ipairs(roots) do
        if root then
            local items = root:GetDescendants()
            for _, obj in ipairs(items) do
                if count >= candidateBudget then break end
                if obj:IsA("IntValue") or obj:IsA("NumberValue") or obj:IsA("BoolValue") or obj:IsA("StringValue") then
                    local segments = {}
                    local parent = obj
                    while parent and parent ~= root and #segments < 6 do
                        table.insert(segments, 1, parent.Name)
                        parent = parent.Parent
                    end
                    local key = (root.Name.."."..table.concat(segments,".")):sub(1,180)
                    local low = key:lower()
                    if not (low:find("token",1,true) or low:find("secret",1,true)
                        or low:find("auth",1,true) or low:find("password",1,true)
                        or low:find("userid",1,true)) then
                        local v = obj.Value
                        if type(v) == "boolean" or type(v)=="string"
                            or (type(v) == "number" and v == v and math.abs(v) <= 1e12) then
                            addState(key,v,stateValueIdentity(obj,root))
                        end
                    end
                end
            end
        end
    end
    for _,candidate in ipairs(stateSnapshotCandidates) do
        if count>=candidateBudget then break end
        local obj=candidate.object
        local ok,value=pcall(function() return obj.Value end)
        if ok and (type(value)=="boolean" or type(value)=="string" or (type(value)=="number"
            and value==value and math.abs(value)<=1e12)) then
            addState(candidate.path,value,nil)
        end
    end

    local character=player.Character
    if character then
        local humanoid=character:FindFirstChildOfClass("Humanoid")
        local rootPart=character:FindFirstChild("HumanoidRootPart")
        if humanoid then
            addState("Character.Humanoid.Health",math.floor(humanoid.Health*100+0.5)/100,nil)
            addState("Character.Humanoid.MaxHealth",math.floor(humanoid.MaxHealth*100+0.5)/100,nil)
            addState("Character.Humanoid.WalkSpeed",math.floor(humanoid.WalkSpeed*100+0.5)/100,nil)
            addState("Character.Humanoid.JumpPower",math.floor(humanoid.JumpPower*100+0.5)/100,nil)
            addState("Character.Humanoid.Sit",humanoid.Sit,nil)
            addState("Character.Humanoid.MoveDirectionMagnitude",
                math.floor(humanoid.MoveDirection.Magnitude*100+0.5)/100,nil)
            local stateType=humanoid:GetState()
            addState("Character.Humanoid.State",stateType and stateType.Name or "Unknown",nil)
            addState("Character.Humanoid.FloorMaterial",tostring(humanoid.FloorMaterial),nil)
            local animator=humanoid:FindFirstChildOfClass("Animator")
            if animator then
                local tracks={}
                local okTracks,playing=pcall(function() return animator:GetPlayingAnimationTracks() end)
                if okTracks and type(playing)=="table" then
                    for _,track in ipairs(playing) do
                        if #tracks>=6 then break end
                        if track and track.Animation then
                            local animationId=tostring(track.Animation.AnimationId or "")
                            if #animationId>0 then tracks[#tracks+1]=animationId:sub(1,80) end
                        end
                    end
                end
                table.sort(tracks)
                if #tracks>0 then
                    addState("Character.Humanoid.ActiveAnimationCount",#tracks,nil)
                    addState("Character.Humanoid.ActiveAnimations",table.concat(tracks,","),nil)
                end
            end
        end
        if rootPart then
            addState("Character.RootPart.VelocityMagnitude",
                math.floor(rootPart.AssemblyLinearVelocity.Magnitude*100+0.5)/100,nil)
        end
        local equippedTools={}
        for _,child in ipairs(character:GetChildren()) do
            if child:IsA("Tool") then
                equippedTools[#equippedTools+1]=child.Name:sub(1,60)
            end
        end
        table.sort(equippedTools)
        addState("Character.Tools.EquippedCount",#equippedTools,nil)
        if #equippedTools>0 then
            addState("Character.Tools.EquippedNames",table.concat(equippedTools,","),nil)
        end
    end

    local backpack=player:FindFirstChildOfClass("Backpack")
    if includeInventory and backpack then
        local names={}
        for _,child in ipairs(backpack:GetChildren()) do
            if child:IsA("Tool") then names[#names+1]=child.Name:sub(1,60) end
            if #names>=24 then break end
        end
        table.sort(names)
        addState("Backpack.Tools.Count",#names,nil)
        if #names>0 then addState("Backpack.Tools.Sample",table.concat(names,","),nil) end
    end

    local gui=player:FindFirstChildOfClass("PlayerGui")
    if gui and includeHudSignals and hudSignalLimit>0 and count<candidateBudget then
        local scanned,signals=0,0
        for _,node in ipairs(gui:GetDescendants()) do
            scanned=scanned+1
            if scanned>3600 or signals>=hudSignalLimit or count>=candidateBudget then break end
            if node:IsA("GuiObject") and (node:IsA("TextLabel") or node:IsA("TextButton")) then
                local text=tostring(node.Text or ""):gsub("[%c]"," ")
                if #text>0 and #text<=48 and text:find("%d") then
                    local parts={}
                    local parent=node
                    local steps=0
                    while parent and parent~=gui and steps<6 do
                        parts[#parts+1]=parent.Name
                        parent=parent.Parent
                        steps=steps+1
                    end
                    local path=table.concat(parts,"."):lower()
                    if not (path:find("chat",1,true) or path:find("whisper",1,true)
                        or path:find("message",1,true) or path:find("name",1,true)) then
                        local matches=path:find("ammo",1,true) or path:find("health",1,true)
                            or path:find("hp",1,true) or path:find("score",1,true)
                            or path:find("kill",1,true) or path:find("coin",1,true)
                            or path:find("gem",1,true) or path:find("cash",1,true)
                            or path:find("currency",1,true) or path:find("round",1,true)
                            or path:find("weapon",1,true) or path:find("clip",1,true)
                            or path:find("mag",1,true) or path:find("reload",1,true)
                        if matches then
                            local key=("HUD.Signal."..path):sub(1,200)
                            addState(key,text:sub(1,48),nil)
                            signals=signals+1
                        end
                    end
                end
            end
        end
    end

    local elapsed=os.clock()-started
    observerStats.stateSnapshotCalls=observerStats.stateSnapshotCalls+1
    observerStats.stateSnapshotSeconds=observerStats.stateSnapshotSeconds+elapsed
    if elapsed>observerStats.stateSnapshotPeakSeconds then
        observerStats.stateSnapshotPeakSeconds=elapsed
    end
    return state,identities
end
-- v5.5: stable, unique relative paths and change-only inventory evidence.
local function inventoryGuiPath(obj,gui)
    local parts={}
    local current=obj
    while current and current~=gui and #parts<18 do
        local parent=current.Parent
        local occurrence=1
        if parent then
            for _,sibling in ipairs(parent:GetChildren()) do
                if sibling==current then break end
                if sibling.Name==current.Name then occurrence=occurrence+1 end
            end
        end
        table.insert(parts,1,current.Name.."#"..occurrence)
        current=parent
    end
    return table.concat(parts,"/"):sub(1,260)
end
local function safeInventorySummary()
    local result={guiSlots=0,guiEquippedIndicators=0,guiIndicatorSamples={},
        guiSlotSamples={},sourceCoverage="client-visible-inventory-gui",
        authoritative=false,truncated=false}
    local gui=player:FindFirstChildOfClass("PlayerGui")
    if not gui then return result end
    local count=0
    -- Only derive expensive ancestry keys for actual slot/indicator candidates.
    for _,obj in ipairs(gui:GetDescendants()) do
        count=count+1
        if count>25000 then result.truncated=true break end
        if obj:IsA("GuiObject") then
            local name=obj.Name:lower()
            local isSlot=name:match("^slot%d+") or name:find("petslot",1,true)
            local isIndicator=name:find("equipped",1,true) or name:find("tickimage",1,true)
            if isSlot or isIndicator then
                local ancestor=obj.Parent
                local inInventory=false
                while ancestor and ancestor~=gui do
                    local ancestorName=ancestor.Name:lower()
                    if ancestorName=="itemsbg" or ancestorName=="itemsnewmenu" or
                        ancestorName:find("inventory",1,true) or
                        ancestorName=="petsrightbase" then
                        inInventory=true
                        break
                    end
                    ancestor=ancestor.Parent
                end
                if inInventory then
                local path=inventoryGuiPath(obj,gui)
                if isSlot then
                    result.guiSlots=result.guiSlots+1
                    if #result.guiSlotSamples<100 then
                        result.guiSlotSamples[#result.guiSlotSamples+1]={
                            key=path,visible=obj.Visible,class=obj.ClassName}
                    end
                elseif isIndicator then
                    result.guiEquippedIndicators=result.guiEquippedIndicators+1
                    if #result.guiIndicatorSamples<100 then
                        result.guiIndicatorSamples[#result.guiIndicatorSamples+1]={
                            key=path,visible=obj.Visible,class=obj.ClassName}
                    end
                end
                end
            end
        end
    end
    return result
end
local function compareInventoryGuiSamples(before,after)
    local result={indicatorChanges={},slotChanges={},
        sampledIndicators=#(after.guiIndicatorSamples or {}),
        sampledSlots=#(after.guiSlotSamples or {}),authoritative=false}
    local function compare(field,target)
        local old={}
        for _,entry in ipairs(before[field] or {}) do old[entry.key]=entry end
        for _,entry in ipairs(after[field] or {}) do
            local prior=old[entry.key]
            if prior and prior.visible~=entry.visible and #target<24 then
                target[#target+1]={key=entry.key,beforeVisible=prior.visible,
                    afterVisible=entry.visible}
            elseif not prior and #target<24 then
                target[#target+1]={key=entry.key,transition="appeared",
                    afterVisible=entry.visible}
            end
            old[entry.key]=nil
        end
        for _,entry in pairs(old) do
            if #target<24 then target[#target+1]={
                key=entry.key,transition="disappeared",beforeVisible=entry.visible} end
        end
        table.sort(target,function(x,y) return x.key<y.key end)
    end
    compare("guiIndicatorSamples",result.indicatorChanges)
    compare("guiSlotSamples",result.slotChanges)
    return result
end
local function compareFeatureSnapshots(current)
    local delta = {basis="successive-scan-feature-candidate-counts", causalVerification=false, features={}}
    if not previousFeatureSnapshot then
        delta.status="baseline-created"
    else
        delta.status="compared"
        for name, item in pairs(current) do
            local before=previousFeatureSnapshot[name]
            local counts={}
            for kind, count in pairs(item.counts) do
                counts[kind]=count-((before and before[kind]) or 0)
            end
            delta.features[name]=counts
        end
    end
    local nextSnapshot={}
    for name,item in pairs(current) do
        nextSnapshot[name]={}
        for kind,count in pairs(item.counts) do nextSnapshot[name][kind]=count end
    end
    previousFeatureSnapshot=nextSnapshot
    return delta
end

local function buildReadiness(evidence, observedCount)
    local result = {}
    for feature, item in pairs(evidence) do
        local discovered = tostring(item.status or "not-discovered") ~= "not-discovered"
        local observed = featureInteractions[feature] ~= nil and featureInteractions[feature].count > 0
        local observedStateChange = featureInteractions[feature] ~= nil and featureInteractions[feature].stateChanges > 0
        local staticOnlyWeak = tostring(item.status or "") == "candidate-weak-static-name-match"
        result[feature] = {
            discovered = discovered,
            observed = observed,
            observedStateChange = observedStateChange,
            temporalStateChanges = featureInteractions[feature] and featureInteractions[feature].temporalStateChanges or 0,
            observableOutcomeCandidates = featureInteractions[feature] and featureInteractions[feature].outcomeCandidates or 0,
            interactionEvidence = featureInteractions[feature],
            implemented = false,
            tested = false,
            evidenceStatus = tostring(item.status or "not-discovered"),
            weightedSignalScore = tonumber(item.weightedSignalScore) or 0,
            staticTermDiversity = tonumber(item.termDiversity) or 0,
            readiness = not discovered and "not-discovered"
                or (featureInteractions[feature] and featureInteractions[feature].outcomeCandidates > 0 and "observable-outcome-candidate-needs-causal-validation")
                or (featureInteractions[feature] and featureInteractions[feature].count > 0 and "interaction-observed-needs-state-verification")
                or (staticOnlyWeak and "weak-static-candidate-needs-observed-interaction")
                or "needs-observed-interaction",
            controllerCandidates = item.counts.controllers,
            remoteCandidates = item.counts.remotes,
            guiCandidates = item.counts.gui,
            verificationRequired = {
                "Associate a normal interaction with this feature",
                "Confirm a relevant before/after state change",
                "Implement the feature in the game-specific script",
                "Execute and verify the implementation"
            },
            note = "Only feature-consistent observable changes become candidates; temporal correlation is not causation or verification",
            unattributedInteractionEvents = unattributedInteractionCount or 0
        }
    end
    return result
end

local function buildFeatureEvidence(objects)
    local features = {}
    local decorativeWorldClasses={Part=true,MeshPart=true,UnionOperation=true,TrussPart=true,
        WedgePart=true,CornerWedgePart=true,Model=true,ParticleEmitter=true,
        Trail=true,Beam=true,Smoke=true,Fire=true,Sparkles=true,Decal=true,Texture=true}
    local function contextualSignal(pathLower,className,kind)
        if kind~="world" then return true end
        if pathLower:find("button",1,true) or pathLower:find("prompt",1,true)
            or pathLower:find("detector",1,true) or pathLower:find("menu",1,true)
            or pathLower:find("shop",1,true) or pathLower:find("quest",1,true)
            or pathLower:find("inventory",1,true) or pathLower:find("leaderstats",1,true)
            or pathLower:find("data",1,true) or pathLower:find("value",1,true)
            or pathLower:find("controller",1,true) or pathLower:find("remote",1,true)
            or pathLower:find("tool",1,true) then
            return true
        end
        if decorativeWorldClasses[className] then return false end
        return false
    end

    local function sortedTermList(termMap)
        local terms = {}
        for term, present in pairs(termMap) do
            if present == true then terms[#terms + 1] = term end
        end
        table.sort(terms)
        return terms
    end

    for name in pairs(FEATURE_TERMS) do
        features[name] = {
            counts={controllers=0,remotes=0,gui=0,values=0,world=0},
            examples={}, status="not-discovered",
            confidence="not-observed", serverVerified=false,
            weightedSignalScore=0,
            termDiversity=0,
            matchedTerms={},
            missingEvidence={"Observed normal interaction","Before/after state verification","Authorised implementation test"}
        }
    end
    for _,obj in ipairs(objects) do
        local path = tostring(obj.path or "")
        local leaf = path:match("([^%.]+)$") or path
        leaf = leaf:gsub("%[occurrence:%d+%]$", "")
        -- Split camelCase/PascalCase and punctuation into tokens. In particular,
        -- LiveRequest must NOT match the "quest" feature.
        local separated = leaf:gsub("(%l)(%u)", "%1 %2"):gsub("(%u)(%u%l)", "%1 %2")
        local tokens = {}
        for token in string.lower(separated):gmatch("[%a%d]+") do
            tokens[token] = true
        end
        local class = tostring(obj.class or "")
        local kind = "world"
        if class=="ModuleScript" or class=="LocalScript" then kind="controllers"
        elseif class=="RemoteEvent" or class=="RemoteFunction" or class=="UnreliableRemoteEvent" then kind="remotes"
        elseif class=="TextButton" or class=="ImageButton" or class=="ProximityPrompt" or class=="ClickDetector" then kind="gui"
        elseif class=="IntValue" or class=="NumberValue" or class=="BoolValue" or class=="StringValue" then kind="values" end
        local pathLower=path:lower()
        for name,terms in pairs(FEATURE_TERMS) do
            for _,term in ipairs(terms) do
                if tokens[term] or tokens[term.."s"] or
                   (term=="rebirth" and tokens.rebirthing) then
                    if contextualSignal(pathLower,class,kind) then
                        local item=features[name]
                        item.counts[kind]=item.counts[kind]+1
                        item.matchedTerms[term]=true
                        if #item.examples < 6 then
                            item.examples[#item.examples+1]={path=path:sub(1,220),class=class,kind=kind}
                        end
                    end
                    break
                end
            end
        end
    end

    for _, item in pairs(features) do
        local counts = item.counts
        local nonWorldSignals = (counts.controllers or 0) + (counts.remotes or 0)
            + (counts.gui or 0) + (counts.values or 0)
        local worldSignals = counts.world or 0
        local termList = sortedTermList(item.matchedTerms)
        local termDiversity = #termList
        local weightedScore = (counts.controllers or 0) * 5
            + (counts.remotes or 0) * 5
            + (counts.gui or 0) * 4
            + (counts.values or 0) * 2
            + worldSignals

        item.weightedSignalScore = weightedScore
        item.termDiversity = termDiversity
        item.matchedTerms = termList

        if weightedScore <= 0 then
            item.status = "not-discovered"
            item.confidence = "not-observed"
        elseif nonWorldSignals == 0 and termDiversity <= 1 and worldSignals <= 2 then
            item.status = "candidate-weak-static-name-match"
            item.confidence = "weak-name-only-static-candidate"
        elseif nonWorldSignals >= 2 or (nonWorldSignals >= 1 and termDiversity >= 2) or weightedScore >= 8 then
            item.status = "candidate-multi-signal-static-match"
            item.confidence = "context-multi-signal-static-candidate"
        else
            item.status = "candidate-needs-verification"
            item.confidence = "context-bounded-name-candidate-only"
        end
    end

    return features
end

EVIDENCE_HELPERS.featureForName = featureForName
EVIDENCE_HELPERS.interactionGuiContext = interactionGuiContext
EVIDENCE_HELPERS.guiControlSnapshot = guiControlSnapshot
EVIDENCE_HELPERS.interactionPathIdentity = interactionPathIdentity
EVIDENCE_HELPERS.safeNearbyGuiState = safeNearbyGuiState
EVIDENCE_HELPERS.compareNearbyGuiState = compareNearbyGuiState
EVIDENCE_HELPERS.safeInteractionState = safeInteractionState
EVIDENCE_HELPERS.safeInventorySummary = safeInventorySummary
EVIDENCE_HELPERS.compareInventoryGuiSamples = compareInventoryGuiSamples
EVIDENCE_HELPERS.compareFeatureSnapshots = compareFeatureSnapshots
EVIDENCE_HELPERS.buildReadiness = buildReadiness
EVIDENCE_HELPERS.buildFeatureEvidence = buildFeatureEvidence
EVIDENCE_HELPERS.featureInteractions = featureInteractions
end

local function trim(value)
    return (value:gsub("^%s+", ""):gsub("%s+$", ""))
end
local QUICK_PROFILE_PATH_TERMS = {
    "egg", "hatch", "pet", "shop", "sell", "quest", "reward", "rebirth",
    "portal", "teleport", "travel", "inventory", "equip", "upgrade", "currency",
    "coins", "gems", "gold", "bubble", "capacity", "train", "index"
}

local function activeScanProfile()
    return SCAN_PROFILES[activeScanProfileId] or SCAN_PROFILES.full
end

local function setObservationIdleSeconds(seconds)
    for i, value in ipairs(OBSERVATION_IDLE_OPTIONS) do
        if value == seconds then
            observationIdleIndex = i
            break
        end
    end
    AUTO_EVIDENCE_IDLE_SECONDS = OBSERVATION_IDLE_OPTIONS[observationIdleIndex]
end

local function applyScanProfile(profileId)
    activeScanProfileId = profileId == "quick" and "quick" or "full"
    local profile = activeScanProfile()
    AUTO_EVIDENCE_MAX_RESCANS = profile.maxAutomaticRescans
    setObservationIdleSeconds(profile.defaultObservationSeconds)
    autoEvidenceRescans = 0
    autoEvidenceLastFailure = nil
    autoEvidenceLastScan = 0
    if refreshEvidenceControls then refreshEvidenceControls("profile-changed") end
end

local function cycleObservationIdleSeconds()
    observationIdleIndex = (observationIdleIndex % #OBSERVATION_IDLE_OPTIONS) + 1
    AUTO_EVIDENCE_IDLE_SECONDS = OBSERVATION_IDLE_OPTIONS[observationIdleIndex]
    if refreshEvidenceControls then refreshEvidenceControls("observation-seconds") end
end

local function quickPathHint(path)
    local lower = string.lower(path)
    for _, token in ipairs(QUICK_PROFILE_PATH_TERMS) do
        if lower:find(token, 1, true) then return true end
    end
    return false
end

local function shouldRecordObjectForProfile(profile, obj, path, label)
    if not profile or profile.quickTargeted ~= true then return true end
    if obj:IsA("RemoteEvent") or obj:IsA("RemoteFunction") or obj:IsA("UnreliableRemoteEvent")
        or obj:IsA("ProximityPrompt") or obj:IsA("ClickDetector")
        or obj:IsA("Tool") or obj:IsA("ValueBase")
        or obj:IsA("ModuleScript") or obj:IsA("LocalScript") or obj:IsA("Script") then
        return true
    end
    if label == "PlayerGui" and (obj:IsA("LayerCollector") or obj:IsA("GuiObject")) then
        return true
    end
    return quickPathHint(path)
end

applyScanProfile(activeScanProfileId)



local function validEndpoint(value)
    if type(value) ~= "string" then return false end
    local host, path = value:match("^https://([^/]+)(/.*)$")
    return host ~= nil
        and path ~= nil
        and path:match("^/ingest/[^/]+/?$") ~= nil
end

local function loadEndpoint()
    if type(readfile) ~= "function" then return end
    local ok, value = pcall(readfile, CONFIG_FILE)
    if ok and validEndpoint(trim(value)) then
        endpoint = trim(value)
    end
end

local function saveEndpoint()
    if not validEndpoint(endpoint) then return false end
    if type(writefile) ~= "function" then return false end
    return pcall(writefile, CONFIG_FILE, endpoint)
end

loadEndpoint()

local gui = Instance.new("ScreenGui")
gui.Name = "LycolesUniversalInspector"
gui.ResetOnSpawn = false
gui.DisplayOrder = 999999
gui.Parent = player:WaitForChild("PlayerGui")

