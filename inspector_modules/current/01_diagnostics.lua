-- RUNTIME_DIAGNOSTICS_BEGIN
local runtimeDiagnostics = {
    startedClock = os.clock(),
    stages = {},
    failures = {},
    label = nil,
    outputEvents = {},
    outputPending = {},
    outputRender = nil,
    outputPinnedText = "",
    outputMaxLines = 220,
}
local function pushRuntimeStage(stage, detail)
    local entry = {
        stage=tostring(stage or "unknown"),
        detail=tostring(detail or ""),
        t=math.floor((os.clock()-runtimeDiagnostics.startedClock)*1000+0.5)/1000,
    }
    runtimeDiagnostics.stages[#runtimeDiagnostics.stages+1] = entry
    if #runtimeDiagnostics.stages > 120 then table.remove(runtimeDiagnostics.stages, 1) end
    runtimeDiagnostics.lastStage = entry.stage
    runtimeDiagnostics.lastDetail = entry.detail
    runtimeDiagnostics.lastAt = entry.t
    local badge = runtimeDiagnostics.label
    if badge and badge.Parent then badge.Text = "Runtime: " .. entry.stage end
    local eventLine = os.date("!%H:%M:%S") .. " [stage] " .. entry.stage
        .. (entry.detail ~= "" and (" :: " .. entry.detail) or "")
    local eventTarget = runtimeDiagnostics.outputRender and runtimeDiagnostics.outputEvents
        or runtimeDiagnostics.outputPending
    eventTarget[#eventTarget + 1] = eventLine
    while #eventTarget > (runtimeDiagnostics.outputMaxLines or 220) do
        table.remove(eventTarget, 1)
    end
    if runtimeDiagnostics.outputRender then runtimeDiagnostics.outputRender() end
end
function pushRuntimeFailure(stage, err)
    local entry = {
        stage=tostring(stage or "unknown"),
        error=tostring(err or "unknown"),
        t=math.floor((os.clock()-runtimeDiagnostics.startedClock)*1000+0.5)/1000,
    }
    runtimeDiagnostics.failures[#runtimeDiagnostics.failures+1] = entry
    if #runtimeDiagnostics.failures > 80 then table.remove(runtimeDiagnostics.failures, 1) end
    runtimeDiagnostics.lastFailure = entry
    local badge = runtimeDiagnostics.label
    if badge and badge.Parent then badge.Text = "Runtime error: " .. entry.stage end
    local eventLine = os.date("!%H:%M:%S") .. " [error] " .. entry.stage
        .. " :: " .. entry.error
    local eventTarget = runtimeDiagnostics.outputRender and runtimeDiagnostics.outputEvents
        or runtimeDiagnostics.outputPending
    eventTarget[#eventTarget + 1] = eventLine
    while #eventTarget > (runtimeDiagnostics.outputMaxLines or 220) do
        table.remove(eventTarget, 1)
    end
    if runtimeDiagnostics.outputRender then runtimeDiagnostics.outputRender() end
end
pcall(function()
    _G.LycolesInspectorDiagnostics = function() return runtimeDiagnostics end
end)
if type(getgenv) == "function" then
    pcall(function()
        getgenv().LycolesInspectorDiagnostics = function() return runtimeDiagnostics end
    end)
end
pushRuntimeStage("entry", "script-loaded")
-- RUNTIME_DIAGNOSTICS_END


local function stopWorkflowRecording(reason)
    if not workflowRecording.active then return end
    workflowRecording.active=false
    workflowRecording.id=nil
    workflowRecording.startedClock=nil
    workflowRecording.startedElapsed=nil
    workflowRecording.source=nil
    workflowRecording.automatic=false
    workflowRecordingStats.lastRecordedEventCount=workflowRecording.eventCount
    workflowRecording.eventCount=0
    workflowRecordingStats.stopped=workflowRecordingStats.stopped+1
    workflowRecordingStats.lastStopReason=reason
    if reason=="duration-limit" then
        workflowRecordingStats.durationExpired=workflowRecordingStats.durationExpired+1
    elseif reason=="event-limit" then
        workflowRecordingStats.capacityReached=workflowRecordingStats.capacityReached+1
    end
    if refreshWorkflowRecorder then refreshWorkflowRecorder(reason) end
end
local function startWorkflowRecording(source)
    if workflowRecording.active then return false end
    local linkageSource=source=="automatic-activity-window"
        and "automatic-activity-window" or "explicit-user-armed-recording"
    local startedClock=os.clock()
    workflowRecording.active=true
    workflowRecording.source=linkageSource
    workflowRecording.automatic=linkageSource=="automatic-activity-window"
    workflowRecording.id=(workflowRecording.automatic and "auto-recorded-" or "user-recorded-")
        ..HttpService:GenerateGUID(false)
    workflowRecording.startedClock=startedClock
    workflowRecording.startedElapsed=math.floor((startedClock-sessionStartedClock)*1000+0.5)/1000
    workflowRecording.eventCount=0
    workflowRecordingStats.started=workflowRecordingStats.started+1
    if workflowRecording.automatic then
        workflowRecordingStats.automaticStarts=workflowRecordingStats.automaticStarts+1
    else
        workflowRecordingStats.manualStarts=workflowRecordingStats.manualStarts+1
    end
    local recordingId=workflowRecording.id
    task.delay(LIMITS.workflowRecordingSeconds,function()
        if alive and workflowRecording.active and workflowRecording.id==recordingId then
            stopWorkflowRecording("duration-limit")
        end
    end)
    if refreshWorkflowRecorder then refreshWorkflowRecorder("started") end
    return true
end
local function ensureWorkflowRecordingForActivity(source)
    if workflowRecording.active then return true end
    return startWorkflowRecording(source or "automatic-activity-window")
end
local function recordWorkflowInteraction(activationClock,sessionElapsedSeconds,source)
    if not ensureWorkflowRecordingForActivity(source) then return nil end
    if activationClock-workflowRecording.startedClock>LIMITS.workflowRecordingSeconds then
        stopWorkflowRecording("duration-limit")
        if not ensureWorkflowRecordingForActivity(source) then return nil end
    end
    workflowRecording.eventCount=workflowRecording.eventCount+1
    workflowRecordingStats.recordedEvents=workflowRecordingStats.recordedEvents+1
    local linkageSource=workflowRecording.source or "explicit-user-armed-recording"
    local explicitUserArmed=linkageSource=="explicit-user-armed-recording"
    local result={recordingId=workflowRecording.id,order=workflowRecording.eventCount,
        startedElapsedSeconds=workflowRecording.startedElapsed,
        maxDurationSeconds=LIMITS.workflowRecordingSeconds,
        maxEvents=LIMITS.maxWorkflowRecordingEvents,
        linkageSource=linkageSource,explicitUserArmed=explicitUserArmed,
        automaticWindow=not explicitUserArmed,
        establishesOrdering=true,causalityProven=false,runtimeVerified=false,gameplayVerified=false}
    if workflowRecording.eventCount>=LIMITS.maxWorkflowRecordingEvents then
        stopWorkflowRecording("event-limit")
    elseif refreshWorkflowRecorder then
        refreshWorkflowRecorder("event-recorded")
    end
    return result
end

local observerStats = {
    listenersAttached=0, callbacksFired=0,
    objectInteractionCallbacksFired=0,inputInteractionCallbacksFired=0,
    objectCallbacksAttributed=0,objectCallbacksUnattributed=0,
    inputCallbacksAttributed=0,inputCallbacksUnattributed=0,
    inputCallbacksTargetContextAttributed=0,inputCallbacksActionContextAttributed=0,
    inputCallbacksAttributionConflicts=0,inputCallbacksTargetAttributionUnavailable=0,
    stateDeltaEvents=0, bindingErrors=0,
    sweepCompleted=false, sweepScanned=0, lastEventPath=nil,
    activationCount=0, deactivationCount=0, lastEnabledAt=nil,lastDisabledAt=nil,
    lastDisabledReason=nil,lastSweepError=nil,sweepStartedAt=nil,sweepFinishedAt=nil,
    lastCallbackAt=nil,preActivationListenersAttached=0,preActivationCaptures=0,
    preActivationBaselinesUsed=0,callbackBaselinesUsed=0,stalePreActivationCaptures=0,
    preActivationCaptureFailures=0,inputEventsCaptured=0,inputEventsDropped=0,
    inputEventWindowsCompleted=0,inputEventWindowFailures=0,toolEquipsObserved=0,
    toolUnequipsObserved=0,movementEventsObserved=0,animationEventsObserved=0,
    lastInputEventAt=nil,inputBindingReady=false,
    inputQueueEnqueued=0,inputQueueProcessed=0,inputQueueDropped=0,inputQueuePeak=0,
    inputQueueOverBudgetFrames=0,inputQueueBackpressureActivations=0,
    queueFrameCount=0,queueFrameSecondsTotal=0,queueFramePeakSeconds=0,
    callbacksThisSecond=0,callbacksPeakPerSecond=0,lastCallbackSecond=nil,
    stateSnapshotCalls=0,stateSnapshotSeconds=0,stateSnapshotPeakSeconds=0,
    clickInputsObserved=0,clickInputsProcessed=0,clickInputsGameProcessed=0,
    clickCaptureAttempts=0,clickCapturesRecorded=0,clickCaptureFailures=0,
    clickCaptureComponentFailures=0,clickTargetsResolved=0,clickTargetsUnresolved=0,
    clickInspectorOwned=0,
    clickLinksAttempted=0,clickLinksMatched=0,clickLinksMissed=0,
    clickLinksAmbiguous=0,clickLinksExpired=0,clickLinksPruned=0,
    clickLinksMissedMissingSource=0,clickLinksMissedNoEligibleCandidate=0,
    inputGesturesStarted=0,inputGesturesCompleted=0,inputGesturesInterrupted=0,
    inputGestureClickCandidates=0,inputGestureCameraDragCandidates=0,
    inputGestureHeldCandidates=0,inputGestureGuiInteractionCandidates=0,
    inputGestureWorldInteractionCandidates=0,inputGestureAmbiguousInputs=0,
    inputGestureLikelyCameraMovements=0,inputGestureLikelyGameplayInteractions=0,
    clickCaptureFailureStageCounts={},clickCaptureFailureReasonCounts={},
    clickCaptureFailureSamples={},clickCaptureComponentFailureSamples={},
    guiSignalCacheBuilds=0,guiSignalCacheHits=0,guiSignalCacheInvalidations=0,
    clickLinkMissReasonCounts={},clickLinkMissSamples={},
    scanInvocationCount=0,scanRequestType="startup-baseline"
}
local snapshotId = nil
local inputObserverState = {
    captureByKey = {},
    buttonsDown = {},
    lastMovementCapture = 0,
    lastSequence = 0,
    recent = {},
    movementBaseline = nil,
    queue = {},
    queueHead = 1,
    queueTail = 0,
    phase = "idle",
    phaseSince = os.clock(),
    phaseTransitions = 0,
    phaseReason = "startup",
    lastActivityClock = 0,
    lastMeaningfulActionClock = 0,
    backpressureActive = false,
    backpressureCount = 0,
    pendingClicks = {},
    pendingClickHead = 1,
    pendingClickTail = 0,
    activePointerGestures = {},
    lastCursorSampleClock = 0,
    lastCursorSamplePosition = nil,
}

local observationSequence = 0
-- Feature candidates are based on the final object name, not arbitrary ancestor
-- paths. This prevents 'LiveRequest' being classified as a quest.
