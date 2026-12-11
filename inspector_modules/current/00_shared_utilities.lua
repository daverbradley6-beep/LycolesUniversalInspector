
-- Lycoles Universal Inspector v30.6.68
-- Universal read-only Roblox inspector.
-- Receiver URL is stored locally, never in the public repository.

local Players = game:GetService("Players")
local HttpService = game:GetService("HttpService")
local player = Players.LocalPlayer
assert(player, "LocalPlayer unavailable")

if type(_G.LycolesInspectorClose) == "function" then
    pcall(_G.LycolesInspectorClose)
end

local CONFIG_FILE = "LycolesInspectorReceiver.txt"
local VERSION = "30.6.68"

local endpoint = ""
local autoSend = false
local last = nil
local pendingParts = nil
local pendingManifest = nil
local MAX_PART_BYTES = 105000
local running = false
local uploading = false
local uploadGeneration = 0
local pendingAcknowledged = {}
local uploadState = {
    attempted=false,status="not-attempted",acknowledgedParts=0,
    expectedParts=0,lastError=nil,dynamicInstanceOrdinal=0,
    inspectionActive=false,observationConnections={},autoSchedulerStarted=false,
    observationGeneration=0,
    queueDiagnostics={
        changeQueueDropped=0,watchQueueDropped=0,
        evidenceLossPossible=false,lastOverflowReason=nil,lastOverflowAt=nil,
    },
}
local function uploadAttemptStage()
    if uploadState.status=="configuration-error" then
        return uploadState.attempted and "attempted-previously-currently-blocked"
            or "blocked-before-attempt"
    end
    if uploadState.status=="cancelled" then
        return uploadState.attempted and "attempted-cancelled" or "cancelled-before-attempt"
    end
    if uploadState.attempted then return "attempted" end
    return "not-attempted"
end
local function receiverReportStatus()
    if uploadState.expectedParts>0
        and uploadState.acknowledgedParts==uploadState.expectedParts then
        return "acknowledged-awaiting-integrity"
    end
    if uploadState.status=="uploading" then return "upload-in-progress" end
    if uploadState.status=="cancelled" and uploadState.acknowledgedParts==0 then
        return "upload-cancelled"
    end
    if uploadState.acknowledgedParts>0 then return "partially-acknowledged" end
    if uploadState.status=="failed" or uploadState.status=="incomplete" then
        return "upload-incomplete"
    end
    if uploadState.status=="configuration-error" then return "configuration-blocked" end
    return "unavailable"
end

local refreshLocalManifest = nil
local function uploadSnapshot(phase)
    local digests = {}
    for partIndex,ack in pairs(pendingAcknowledged) do
        if type(partIndex)=="number" and type(ack)=="table"
            and type(ack.sha256)=="string" and ack.sha256:match("^[a-f0-9]+$")
            and #ack.sha256==64 then
            digests[#digests+1]={partIndex=partIndex,sha256=ack.sha256}
        end
    end
    table.sort(digests,function(a,b) return a.partIndex < b.partIndex end)
    return {
        reportGenerated = pendingParts ~= nil or uploadState.expectedParts > 0,
        inspectionActive = uploadState.inspectionActive == true,
        manifestSnapshotPhase = phase,
        uploadAttempted = uploadState.attempted,
        uploadAttemptStatus = uploadAttemptStage(),
        uploadStatus = uploadState.status,
        receiverReportStatus = receiverReportStatus(),
        downstreamAvailabilityStatus = "not-validated",
        acknowledgedParts = uploadState.acknowledgedParts,
        expectedParts = uploadState.expectedParts,
        acknowledgedPartDigests = digests,
        acknowledgedDigestParts = #digests,
        lastError = uploadState.lastError,
        receiverIntegrityVerified = false,
        downstreamReportAvailable = false,
        note = "Receiver acknowledgements require separate integrity verification before downstream use"
    }
end
local UPLOAD_RETRY_DELAYS = {1, 3, 6}
local LIMITS = {
    uploadAttempts = 3,
    maxConcurrentUploads = 1,
    scanYieldBudgetSeconds = 0.012,
    watchIntervalSeconds = 30,
    watchBatchSize = 1500,
    maxPendingChangeQueue = 3000,
    maxPendingWatchQueue = 3000,
    maxStateSnapshotCandidates = 1000,
    maxInteractionHistory = 180,
    maxPendingActions = 24,
    maxStateChanges = 24,
    maxGuiChanges = 16,
    maxTransactionSignatures = 2000,
    maxPendingGuiReveals = 100,
    guiRevealFollowupSeconds = 15,
    followupLinkMaxAgeSeconds = 6,
    followupLinkMinContextOverlap = 3,
    workflowRecordingSeconds = 60,
    maxWorkflowRecordingEvents = 8,
    maxInputObservationQueue = 96,
    inputQueueFrameBudgetSeconds = 0.003,
    inputQueueMaxPerFrame = 4,
    inputQueueBackpressureWatermark = 48,
    inputQueueCriticalWatermark = 80,
    inputObservationIdleSeconds = 1.2,
    stateSnapshotDefaultCandidateBudget = 260,
    maxPlayerPositionHistory = 720,
    maxEventPositionSnapshots = 1400,
    maxNearbyWorldObjects = 16,
    nearbyWorldObjectRadiusStuds = 42,
    spatialZoneCandidateLimit = 80,
    spatialZoneRefreshSeconds = 6,
    minAdaptivePositionSampleSeconds = 0.15,
    maxAdaptivePositionSampleSeconds = 1.1,
    minAdaptivePositionDistanceStuds = 2.5,
    teleportDiscontinuityStuds = 120,
    maxCursorObservationHistory = 520,
    maxClickTargetObservations = 320,
    maxClickOutcomeRelationships = 320,
    maxInputGestureObservations = 360,
    maxCharacterOrientationSamples = 900,
    maxCameraOrientationSamples = 900,
    cursorMovementSampleSeconds = 0.35,
    cursorMovementMinPixels = 6,
    inputGestureCameraSampleSeconds = 0.12,
    inputGestureClickMaxDurationSeconds = 0.34,
    inputGestureHeldMinDurationSeconds = 0.3,
    inputGestureDragMinDisplacementPixels = 18,
    inputGestureCameraTurnMinDegrees = 8,
    inputGestureCameraDragMinDegrees = 16,
    clickLinkMaxAgeSeconds = 0.9,
    clickRaycastDistanceStuds = 700,
    maxClickGuiCandidates = 8,
    maxClickDiagnosticSamples = 18,
    maxTargetedRequests = 12,
    targetedCaptureTickSeconds = 0.35,
    targetedCaptureDefaultDurationSeconds = 240,
    maxTargetedEntitySnapshots = 420,
    maxTargetedEntityEvents = 240,
    maxTargetedCameraSamples = 900,
    maxTargetedCameraCorrelations = 640,
    maxTargetedInputSamples = 900,
    maxTargetedWeaponSnapshots = 520,
    maxTargetedLoadoutSnapshots = 420,
    maxTargetedMatchStateSamples = 520,
    maxTargetedTransitions = 420,
    maxTargetedSessionErrors = 180,
    maxTargetedProgressLogs = 240,
}
local alive = true
local watchEnabled = true
local watchConnections = {}
generationUi = _G.LycolesGenerationUi or {ready=false}
_G.LycolesGenerationUi = generationUi

local watchQueue = {}
local watchCount = 0
local watchBusy = false
local lastGameName = nil
local ROOT_LABELS = {"ReplicatedStorage", "ReplicatedFirst", "Workspace", "PlayerGui", "LocalPlayer", "Character", "Lighting", "Teams", "SoundService"}
local QUICK_ROOT_LABELS = {"ReplicatedStorage", "Workspace", "PlayerGui", "LocalPlayer", "Character"}

local watchSeen = {}
local watchSkippedCharacters = 0
local watchUploaded = 0
local changeQueue = {}
local changeCount = 0
local pendingObservationEvents = 0
local observed = setmetatable({}, {__mode = "k"})
local stateSnapshotCandidates = {}
local stateSnapshotCandidateSeen = setmetatable({}, {__mode = "k"})
local changeUploaded = 0
local interactionObserveEnabled = true
local AUTO_EVIDENCE_ENABLED = true
local OBSERVATION_IDLE_OPTIONS = {8, 12, 20, 30}
local observationIdleIndex = 2
local SCAN_PROFILES = {
    full = {
        label = "FULL", scanMode = "universal-snapshot-v4.1", rootLabels = ROOT_LABELS,
        requiredRoots = {ReplicatedStorage=true, Workspace=true, PlayerGui=true, LocalPlayer=true},
        maxAutomaticRescans = 4, defaultObservationSeconds = 12, quickTargeted = false,
        recordingPolicy = "full-client-visible-root-inventory"
    },
    quick = {
        label = "QUICK", scanMode = "quick-targeted-snapshot-v1", rootLabels = QUICK_ROOT_LABELS,
        requiredRoots = {ReplicatedStorage=true, Workspace=true, PlayerGui=true, LocalPlayer=true},
        maxAutomaticRescans = 1, defaultObservationSeconds = 8, quickTargeted = true,
        recordingPolicy = "targeted-client-visible-evidence-not-full-inventory"
    }
}
local activeScanProfileId = "full"
local AUTO_EVIDENCE_IDLE_SECONDS = OBSERVATION_IDLE_OPTIONS[observationIdleIndex]
local AUTO_EVIDENCE_COOLDOWN_SECONDS = 45
local AUTO_EVIDENCE_MAX_RESCANS = SCAN_PROFILES[activeScanProfileId].maxAutomaticRescans
local autoEvidenceLastInteraction = 0
local autoEvidenceLastScan = 0
local autoEvidenceLastSequence = 0
local autoEvidenceRescans = 0
local autoEvidenceLastFailure = nil
local interactionObserved = setmetatable({}, {__mode = "k"})
local universalInputObserved = setmetatable({}, {__mode = "k"})
local interactionObservedCount = 0
local interactionEventCount = 0
local attributedInteractionCount = 0
playerPositionHistory = {}
eventPositionSnapshots = {}
spatialLocationHistory = {}
cursorObservationHistory = {}
clickTargetObservations = {}
clickOutcomeRelationships = {}
inputGestureObservations = {}
characterOrientationSamples = {}
cameraOrientationSamples = {}

spatialCharacterGeneration = 0
spatialSampleSequence = 0
cursorObservationSequence = 0
clickObservationSequence = 0
inputGestureSequence = 0
orientationSampleSequence = 0
spatialLastValidSample = nil
spatialZoneContextCache = {updatedClock = 0, candidates = {}}
clickOutcomeById = {}
clickTargetById = {}
inputGestureById = {}
gestureByClickObservationId = {}
spatialStats = {
    samplesCaptured = 0,
    samplesSkipped = 0,
    invalidSamples = 0,
    teleportsDetected = 0,
    respawnGenerations = 0,
    eventSnapshotsRecorded = 0,
    nearbyWorldObjectLookups = 0,
    nearbyWorldObjectFailures = 0,
    cursorSamplesCaptured = 0,
    clickTargetsCaptured = 0,
    clickOutcomeLinks = 0,
    inputGesturesCaptured = 0,
    characterOrientationCaptured = 0,
    cameraOrientationCaptured = 0,
}

local unattributedInteractionCount = 0
local interactionHistory = {}
local OBSERVATION_WINDOWS = {0.35, 1.25, 3.0}
local transactionEvidenceSeen = {}
local transactionEvidenceCount = 0
local pendingActions = {}
local pendingGuiReveals = {}
local workflowStats = {linkedConfirmations=0, linkedFollowups=0, cancelled=0, expired=0, completedCandidates=0, backfilledOutcomeCandidates=0, guiTransitions=0, observationFailures=0, classifiedByContext=0, actionOutcomesCorroborated=0, multiWindowSamples=0, uniqueStateEvents=0, uniqueGuiEvents=0, travelCandidates=0, rewardClaimGuiCandidates=0, guiRevealCandidates=0, guiRevealFollowups=0, guiRevealCandidatesExpired=0, guiRevealCandidatesDropped=0}
local sessionId = HttpService:GenerateGUID(false)
local sessionStartedClock = os.clock()
local workflowRecording = {
    active=false,id=nil,startedClock=nil,startedElapsed=nil,eventCount=0,
    source=nil,automatic=false
}
local workflowRecordingStats = {started=0,stopped=0,durationExpired=0,capacityReached=0,

    recordedEvents=0,lastRecordedEventCount=0,lastStopReason=nil,
    automaticStarts=0,manualStarts=0}
local refreshWorkflowRecorder = nil
local refreshEvidenceControls = nil
local scanGeneration = 0
local WORKFLOW_HELPERS = {}


WORKFLOW_HELPERS.addObservationConnection = function(connection)
    if connection then
        uploadState.observationConnections[#uploadState.observationConnections+1] = connection
    end
    return connection
end
WORKFLOW_HELPERS.disconnectObservationConnections = function()
    local connections = uploadState.observationConnections
    uploadState.observationConnections = {}
    for _, connection in ipairs(connections) do
        pcall(function() connection:Disconnect() end)
    end
end

