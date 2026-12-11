local function uploadPart(requestFn, receiver, body, scanId, partIndex, partCount)
    local lastError = "request not attempted"
    for attempt = 1, LIMITS.uploadAttempts do
        if not alive then return false, "inspector closed" end
        local ok, response = pcall(requestFn, {
            Url = receiver, Method = "POST",
            Headers = {["Content-Type"] = "application/json"},
            Body = body
        })
        local code = ok and response and tonumber(response.StatusCode)
        if code == 200 or code == 201 then
            local decodedOk, ack = pcall(function()
                return HttpService:JSONDecode(response.Body or "")
            end)
            if decodedOk and type(ack) == "table" and ack.ok == true
                and ack.scanId == scanId and ack.partIndex == partIndex
                and ack.partCount == partCount and type(ack.id) == "string"
                and type(ack.sha256) == "string" and #ack.sha256 == 64
                and ack.sha256:match("^[a-f0-9]+$") then
                return true, {id=ack.id,sha256=ack.sha256}
            end
            lastError = "invalid acknowledgement"
        else
            lastError = "HTTP " .. tostring(code or "request error")
        end
        warn("Lycoles upload attempt failed", partIndex, attempt, lastError)
        if attempt < LIMITS.uploadAttempts then
            task.wait(UPLOAD_RETRY_DELAYS[attempt])
        end
    end
    return false, lastError
end

local function transmit()
    pushRuntimeStage("transmit-invoked", "receiver-upload")
    if uploading then
        status.Text = "Upload already running"
        pushRuntimeFailure("transmit", "already-running")
        return
    end
    if not pendingParts or #pendingParts == 0 then
        status.Text = "Scan not finished"
        pushRuntimeFailure("transmit", "scan-not-finished")
        return
    end
    endpoint = trim(url.Text)
    if not validEndpoint(endpoint) then
        uploadState.status="configuration-error"
        uploadState.lastError="invalid receiver endpoint"
        refreshLocalManifest("upload-blocked")
        refreshGeneratedHandoff("Upload blocked")
        status.Text = "Use https://HOST/ingest/KEY"
        pushRuntimeFailure("transmit", "invalid-endpoint")
        return
    end
    local requestFn = (syn and syn.request) or http_request or request
    if type(requestFn) ~= "function" then
        uploadState.status="configuration-error"
        uploadState.lastError="HTTP requests unavailable"
        refreshLocalManifest("upload-blocked")
        refreshGeneratedHandoff("Upload blocked")
        status.Text = "HTTP requests unavailable"
        pushRuntimeFailure("transmit", "request-function-unavailable")
        return
    end
    saveEndpoint()
    local receiver = endpoint
    local parts = pendingParts
    local firstOk, first = pcall(function() return HttpService:JSONDecode(parts[1]) end)
    if not firstOk or type(first)~="table" then
        uploadState.status="configuration-error"
        uploadState.lastError="malformed first part"
        refreshLocalManifest("upload-blocked")
        refreshGeneratedHandoff("Upload blocked")
        status.Text = "Upload blocked: malformed first part"
        pushRuntimeFailure("transmit", "malformed-first-part")
        return
    end
    local scanId = first.scanId
    local partCount = #parts
    -- Reject mismatched parts before any upload; the receiver requires
    -- consistent scan identity, ordering and total count.
    for i, body in ipairs(parts) do
        local ok, item = pcall(function() return HttpService:JSONDecode(body) end)
        if not ok or type(item)~="table" or item.scanId~=scanId
            or item.partIndex~=i or item.partCount~=partCount
            or item.placeId~=game.PlaceId then
            uploadState.status="configuration-error"
            uploadState.lastError="inconsistent part "..tostring(i)
            refreshLocalManifest("upload-blocked")
        refreshGeneratedHandoff("Upload blocked")
            status.Text="Upload blocked: inconsistent part "..tostring(i)
            pushRuntimeFailure("transmit", "inconsistent-part-"..tostring(i))
            return
        end
    end
    local acknowledgedBefore=0
    for i=1,partCount do
        if pendingAcknowledged[i] then acknowledgedBefore=acknowledgedBefore+1 end
    end
    uploadState.attempted=true
    uploadState.status="uploading"
    pushRuntimeStage("transmitting", "parts-"..tostring(partCount))
    uploadState.acknowledgedParts=acknowledgedBefore
    uploadState.expectedParts=partCount
    uploadState.lastError=nil
    refreshLocalManifest("upload-started")
    refreshGeneratedHandoff("Upload started")
    uploading = true
    uploadGeneration = uploadGeneration + 1
    local generation = uploadGeneration
    task.spawn(function()
        local started = os.clock()
        local succeeded, failed, nextIndex, active = 0, nil, 1, 0
        for i = 1, partCount do
            if pendingAcknowledged[i] then succeeded = succeeded + 1 end
        end
        uploadState.acknowledgedParts=succeeded
        local workers = math.min(LIMITS.maxConcurrentUploads, partCount)
        for _ = 1, workers do
            active = active + 1
            task.spawn(function()
                while alive and generation == uploadGeneration and not failed do
                    local i = nextIndex
                    nextIndex = nextIndex + 1
                    if i > partCount then break end
                    if not pendingAcknowledged[i] then
                        local ok, message = uploadPart(requestFn, receiver, parts[i], scanId, i, partCount)
                        if not ok then
                            failed = "Part " .. i .. "/" .. partCount .. " failed (" .. tostring(message) .. ")"
                            break
                        end
                        pendingAcknowledged[i] = message
                        succeeded = succeeded + 1
                        uploadState.acknowledgedParts=succeeded
                        status.Text = "Receiver ACK " .. succeeded .. "/" .. partCount .. " parts"
                    end
                end
                active = active - 1
            end)
        end
        while active > 0 and alive and generation == uploadGeneration do task.wait(0.1) end
        uploading = false
        if not alive or generation ~= uploadGeneration then return end
        local elapsed = math.floor((os.clock()-started)*100)/100
        uploadState.acknowledgedParts=succeeded
        if failed then
            uploadState.status="failed"
            uploadState.lastError=failed
            status.Text = "ACK " .. succeeded .. "/" .. partCount .. ": " .. failed .. "; retry upload with receiver tooling"
            pushRuntimeFailure("transmitting", failed)
        elseif succeeded == partCount then
            uploadState.status="acknowledged"
            uploadState.lastError=nil
            status.Text = "Upload acknowledged: " .. succeeded .. "/" .. partCount
                .. " parts in " .. tostring(elapsed) .. "s; verify receiver integrity separately"
            pushRuntimeStage("completed", "upload-acknowledged")
        else
            uploadState.status="incomplete"
            uploadState.lastError="not all parts acknowledged"
            status.Text = "Upload incomplete: " .. succeeded .. "/" .. partCount .. "; retry upload with receiver tooling"
            pushRuntimeFailure("transmitting", "not-all-parts-acknowledged")
        end
        refreshLocalManifest("post-upload")
        refreshGeneratedHandoff("Upload finished")
    end)
end

local function cancelActiveOperation()
    if running then
        scanGeneration = scanGeneration + 1
        running = false
        status.Text = "Scan cancelled; start a new snapshot when ready"
        pushRuntimeFailure("scan-started", "operator-cancelled")
        refreshGeneratedHandoff("Scan cancelled")
        return true
    end
    if uploading then
        uploadGeneration = uploadGeneration + 1
        uploading = false
        uploadState.status = "cancelled"
        uploadState.lastError = "operator cancelled"
        pushRuntimeFailure("transmitting", "operator-cancelled")
        refreshLocalManifest("upload-cancelled")
        refreshGeneratedHandoff("Upload cancelled")
        status.Text = "Upload cancelled; resume with receiver upload tooling when ready"
        return true
    end
    status.Text = "No active scan or upload to cancel"
    pushRuntimeFailure("cancel", "no-active-operation")
    return false
end


-- Convert inspection data to JSON-safe primitives without circular references.
local function jsonSafe(value, active, depth)
    local kind = typeof(value)
    if kind == "nil" then return nil end
    if kind == "string" then return value end
    if kind == "boolean" then return value end
    if kind == "number" then
        if value ~= value or value == math.huge or value == -math.huge then return nil end
        return value
    end
    if kind == "Vector3" then return {x=value.X,y=value.Y,z=value.Z} end
    if kind == "Vector2" then return {x=value.X,y=value.Y} end
    if kind == "Color3" then return {r=value.R,g=value.G,b=value.B} end
    if kind == "UDim" then return {scale=value.Scale,offset=value.Offset} end
    if kind == "UDim2" then return {x=jsonSafe(value.X,active,depth+1),y=jsonSafe(value.Y,active,depth+1)} end
    if kind == "EnumItem" then return tostring(value) end
    if kind == "Instance" then return value.ClassName end
    if kind ~= "table" then return tostring(value) end
    if depth >= 24 then return "[max-depth]" end
    if active[value] then return "[circular-reference]" end
    active[value] = true
    local output = {}
    for key, child in pairs(value) do
        local keyKind = typeof(key)
        if keyKind == "string" or keyKind == "number" then
            local safeChild = jsonSafe(child, active, depth+1)
            if safeChild ~= nil then output[key] = safeChild end
        end
    end
    active[value] = nil
    return output
end

local function encodeStage(stage, value)
    local ok, encoded = pcall(function()
        return HttpService:JSONEncode(jsonSafe(value, {}, 0))
    end)
    if not ok then error(stage .. ": " .. tostring(encoded), 2) end
    return encoded
end

-- SCAN_CONTEXT_HELPERS_BEGIN
WORKFLOW_HELPERS.ensureReportScanContext = function(report)
    if type(report) ~= "table" then
        return HttpService:GenerateGUID(false), true, "report-unavailable"
    end
    local existing = report.scanId
    if type(existing) == "string" and existing ~= "" then
        return existing, false, "existing"
    end
    local generated = HttpService:GenerateGUID(false)
    report.scanId = generated
    return generated, true, "generated"
end

WORKFLOW_HELPERS.manifestExportContext = function(report)
    local scanId = type(report) == "table" and report.scanId or nil
    if type(scanId) ~= "string" or scanId == "" then
        return {
            kind = "manifest",
            scanId = "none",
            missingScanId = true,
            diagnostic = "scan-context-uninitialized",
        }
    end
    return {
        kind = "manifest",
        scanId = scanId,
        missingScanId = false,
    }
end
-- SCAN_CONTEXT_HELPERS_END


refreshLocalManifest = function(phase)
    if not pendingManifest then return false end
    pendingManifest.uploadedParts = uploadState.acknowledgedParts
    pendingManifest.reportTransport = uploadSnapshot(phase)
    local ok, encoded = pcall(function()
        return encodeStage("scan-manifest-refresh", pendingManifest)
    end)
    if ok then last=encoded end
    return ok
end

local function prepareParts(report)
    local prepareStarted = os.clock()
    local scanId, generatedAtPackaging = WORKFLOW_HELPERS.ensureReportScanContext(report)
    report.scanContextDiagnostics = report.scanContextDiagnostics or {}
    report.scanContextDiagnostics.generatedAtPackaging = generatedAtPackaging == true
    local objects = report.objects
    local chunks = {}
    local chunk = {}
    local function encodedSize(items)
        return #encodeStage('part-size', {
            version = report.version, placeId = report.placeId,
            gameId = report.gameId, placeVersion = report.placeVersion,
            inspectedAt = report.inspectedAt, gameName = report.gameName,
            scanId = scanId, partIndex = 99999, partCount = 99999,
            counts = report.counts, groups = report.groups,
            scanStats = report.scanStats, sessionId = report.sessionId, snapshotId = report.snapshotId, parentSnapshotId = report.parentSnapshotId, featureEvidence = report.featureEvidence, objects = items
        })
    end
    -- Linear-time batching; repeated JSON-encoding of growing chunks
    -- becomes prohibitively slow for universal scans.
    local chunkBytes = 0
    for _, entry in ipairs(objects) do
        local okEntry, encodedEntry = pcall(function()
            return encodeStage('object ' .. tostring(entry.path), entry)
        end)
        local cleanEntry = entry
        if not okEntry then
            -- Preserve the object's identity even when its optional metadata
            -- cannot be serialized. Never abort a whole scan for one object.
            cleanEntry = {
                path = tostring(entry.path or "unknown"):sub(1,400),
                class = tostring(entry.class or "Instance"),
                category = tostring(entry.category or "other"),
                serializationFallback = true
            }
            local okFallback, fallbackJson = pcall(function()
                return encodeStage('fallback-object', cleanEntry)
            end)
            if okFallback then
                encodedEntry = fallbackJson
            else
                cleanEntry = {path = "unserializable-object", class = "Unknown",
                    category = "other", serializationFallback = true}
                encodedEntry = '{"path":"unserializable-object","class":"Unknown","category":"other","serializationFallback":true}'
            end
        end
        local entryBytes = #encodedEntry + 2
        if chunkBytes + entryBytes > 96500 and #chunk > 0 then
            table.insert(chunks, chunk)
            chunk = {}
            chunkBytes = 0
        end
        table.insert(chunk, cleanEntry)
        chunkBytes = chunkBytes + entryBytes
    end
    if #chunk > 0 or #chunks == 0 then table.insert(chunks, chunk) end
    -- Exact-size multipart packing. Shared evidence is sent once (part 1),
    -- rather than copied into every chunk. Never truncate or drop an object.
    -- Metadata and interaction history may each exceed one receiver part.
    -- Export diagnostics in bounded, independently sized parts; never
    -- attach the complete history to the object-bearing first part.
    local limit = math.min(MAX_PART_BYTES, 140000)
    local diagnostics = report.interactionDiagnostics or {}
    local history = diagnostics.recentInteractions or {}
    local summary = {}
    local packagingDiagnostics = {
        schemaVersion = "30.6.packaging-diagnostics.3",
        status = "preparing",
        maxAllowedBytes = limit,
        summaryEncodedBytes = 0,
        summaryExternalizedFieldCount = 0,
        summaryExternalizedFields = {},
        generatedPartCount = 0,
        largestPartBytes = 0,
        overflowEvents = 0,
        recordFragmentations = {},
        fragmentedRecordCount = 0,
        fragmentedRecordTotalFragments = 0,
    }
    local collectionChunkKeys = {
        "cursorObservationHistory",
        "clickTargetObservations",
        "clickOutcomeRelationships",
        "inputGestureObservations",
        "characterOrientationSamples",
        "cameraOrientationSamples",
        "playerPositionHistory",
        "eventPositionSnapshots",
        "spatialLocationHistory",
        "targetedCaptureTimelineEvents",
    }
    local collectionChunkLookup = {}
    for _, key in ipairs(collectionChunkKeys) do collectionChunkLookup[key] = true end
    for k,v in pairs(diagnostics) do
        if k~="recentInteractions" and not collectionChunkLookup[k] then summary[k]=v end
    end
    summary.recentInteractions={}
    summary.historyExportMode="separate-bounded-parts"
    summary.historyTotal=#history
    summary.interactionDiagnosticsChunkSchema="30.6.interaction-diagnostics-chunk.1"
    summary.interactionDiagnosticsChunkMode="separate-bounded-parts"
    local chunkedCollections={}
    local chunkedSummaryFields={}
    local diagnosticCollectionBatches={}
    local ITEM_FRAGMENT_SCHEMA = "30.6.interaction-diagnostics-item-fragment.1"
    local HISTORY_FRAGMENT_SCHEMA = "30.6.interaction-history-fragment.1"
    local SUMMARY_FRAGMENT_SCHEMA = "30.6.interaction-diagnostics-fragment-chunk.2"
    local function sortedStringKeys(tbl)
        local keys = {}
        for key, _ in pairs(tbl) do
            if type(key) == "string" then keys[#keys+1] = key end
        end
        table.sort(keys)
        return keys
    end
    local function appendFragmentationDiagnostic(fieldPath, encodedBytes, fragmentCount)
        packagingDiagnostics.fragmentedRecordCount = packagingDiagnostics.fragmentedRecordCount + 1
        packagingDiagnostics.fragmentedRecordTotalFragments =
            packagingDiagnostics.fragmentedRecordTotalFragments + fragmentCount
        if #packagingDiagnostics.recordFragmentations < 24 then
            packagingDiagnostics.recordFragmentations[#packagingDiagnostics.recordFragmentations+1] = {
                fieldPath = tostring(fieldPath or "unknown"):sub(1,220),
                encodedBytes = encodedBytes,
                fragmentCount = fragmentCount,
            }
        end
    end
    local function hexEncodeString(value)
        local pieces = {}
        for i = 1, #value do
            pieces[#pieces+1] = string.format("%02x", string.byte(value, i))
        end
        return table.concat(pieces)
    end
    local function buildJsonHexFragmentRecords(options)
        local encodedValue = options.encodedValue
        local encodedHex = hexEncodeString(encodedValue)
        local records = {}
        local startIndex = 1
        local baselinePieceChars = math.max(512, limit - 8000)
        while startIndex <= #encodedHex do
            local pieceChars = math.min(baselinePieceChars, #encodedHex - startIndex + 1)
            local piece = encodedHex:sub(startIndex, startIndex + pieceChars - 1)
            local testRecord = {
                schemaVersion = options.schemaVersion,
                chunkKind = options.chunkKind,
                chunkKey = options.chunkKey,
                collectionKey = options.collectionKey,
                summaryField = options.summaryField,
                recordId = options.recordId,
                originalIndex = options.originalIndex,
                fieldPath = options.fieldPath,
                fragmentEncoding = "hex-utf8-json",
                fragmentIndex = 1,
                fragmentCount = 999999,
                encodedLength = #encodedValue,
                fragmentHex = piece,
                fragmentHexLength = #piece,
            }
            local encodedRecord = encodeStage("diag-fragment-test-"..tostring(options.recordId), testRecord)
            local encodedRecordBytes = #encodedRecord + 2
            while encodedRecordBytes > limit - 1500 and #piece > 64 do
                pieceChars = math.max(64, math.floor(#piece * 0.75))
                piece = encodedHex:sub(startIndex, startIndex + pieceChars - 1)
                testRecord.fragmentHex = piece
                testRecord.fragmentHexLength = #piece
                encodedRecord = encodeStage("diag-fragment-test-shrink-"..tostring(options.recordId), testRecord)
                encodedRecordBytes = #encodedRecord + 2
            end
            if encodedRecordBytes > limit - 1500 then
                error("Single interaction diagnostics chunk item exceeds receiver limit ("
                    .. tostring(options.chunkKey or options.collectionKey or options.summaryField or "unknown")
                    .. " fragment-wrapper)")
            end
            records[#records+1] = piece
            startIndex = startIndex + #piece
        end

        local fragments = {}
        local fragmentCount = #records
        for index, piece in ipairs(records) do
            fragments[#fragments+1] = {
                schemaVersion = options.schemaVersion,
                chunkKind = options.chunkKind,
                chunkKey = options.chunkKey,
                collectionKey = options.collectionKey,
                summaryField = options.summaryField,
                recordId = options.recordId,
                originalIndex = options.originalIndex,
                fieldPath = options.fieldPath,
                fragmentEncoding = "hex-utf8-json",
                fragmentIndex = index,
                fragmentCount = fragmentCount,
                encodedLength = #encodedValue,
                fragmentHex = piece,
                fragmentHexLength = #piece,
            }
        end
        appendFragmentationDiagnostic(options.fieldPath, #encodedValue, fragmentCount)
        return fragments, #encodedValue
    end
    local function queueInteractionDiagnosticsListBatches(key, values, options)
        if type(values)~="table" then return end
        options = options or {}
        if not options.skipSummaryMarkers then
            summary[key]={}
            summary[key.."Total"]=#values
            summary[key.."ExportMode"]="separate-bounded-parts"
            chunkedCollections[#chunkedCollections+1]=key
        end
        local batch={}
        local batchStart=1
        local batchBytes=0
        local function flushBatch()
            if #batch==0 then return end
            diagnosticCollectionBatches[#diagnosticCollectionBatches+1]={
                key=key,items=batch,start=batchStart,chunkKind=options.chunkKind,
                summaryField=options.summaryField
            }
            batch={}
            batchBytes=0
        end
        local function enqueueRecord(record, estimate, logicalIndex)
            if batchBytes+estimate>limit-1500 and #batch>0 then
                flushBatch()
                batchStart=logicalIndex
            end
            batch[#batch+1]=record
            batchBytes=batchBytes+estimate
        end
        for i,item in ipairs(values) do
            local encoded=encodeStage("diag-"..key.."-item-"..i,item)
            local estimate=#encoded+2
            if (not options.disableOversizedFragmentation) and estimate>limit-1500 then
                local fieldPath = options.fieldPathPrefix
                    and (options.fieldPathPrefix .. "[" .. tostring(i) .. "]")
                    or ("interactionDiagnostics." .. tostring(key) .. "[" .. tostring(i) .. "]")
                local fragments = buildJsonHexFragmentRecords({
                    schemaVersion = ITEM_FRAGMENT_SCHEMA,
                    chunkKind = "diagnostic-item-fragment",
                    chunkKey = key,
                    collectionKey = key,
                    recordId = tostring(key) .. ":" .. tostring(i),
                    originalIndex = i,
                    fieldPath = fieldPath,
                    encodedValue = encoded,
                })
                for _, fragment in ipairs(fragments) do
                    local fragmentEncoded = encodeStage("diag-"..key.."-fragment-"..tostring(fragment.fragmentIndex), fragment)
                    enqueueRecord(fragment, #fragmentEncoded + 2, i)
                end
            else
                enqueueRecord(item, estimate, i)
            end
        end
        flushBatch()
    end
    local function queueDiagnosticCollectionBatches(key, values)
        queueInteractionDiagnosticsListBatches(key, values)
    end
    for _, key in ipairs(collectionChunkKeys) do
        queueDiagnosticCollectionBatches(key, diagnostics[key])
    end
    local function queueSummaryFieldFragments(fieldKey, fieldValue)
        local chunkKey = fieldKey .. "ChunkedFragments"
        local encodedValue = encodeStage("diag-summary-field-json-"..fieldKey, fieldValue)
        local fragments, encodedLength = buildJsonHexFragmentRecords({
            schemaVersion = SUMMARY_FRAGMENT_SCHEMA,
            chunkKind = "summary-fragment",
            chunkKey = chunkKey,
            summaryField = fieldKey,
            recordId = "summary:" .. tostring(fieldKey),
            originalIndex = 1,
            fieldPath = "interactionDiagnostics." .. tostring(fieldKey),
            encodedValue = encodedValue,
        })
        queueInteractionDiagnosticsListBatches(chunkKey, fragments, {
            skipSummaryMarkers = true,
            chunkKind = "summary-fragment",
            summaryField = fieldKey,
            disableOversizedFragmentation = true,
            fieldPathPrefix = "interactionDiagnostics." .. tostring(fieldKey),
        })
        summary[fieldKey] = {}
        summary[fieldKey.."ExportMode"] = "separate-bounded-parts"
        summary[fieldKey.."ChunkSchema"] = SUMMARY_FRAGMENT_SCHEMA
        summary[fieldKey.."ChunkKind"] = "json-fragment"
        summary[fieldKey.."ChunkEncoding"] = "hex-utf8-json"
        summary[fieldKey.."ChunkKey"] = chunkKey
        summary[fieldKey.."EncodedLength"] = encodedLength
        chunkedSummaryFields[#chunkedSummaryFields+1] = {
            field = fieldKey,
            chunkKey = chunkKey,
            chunkKind = "json-fragment",
            chunkEncoding = "hex-utf8-json",
            encodedLength = encodedLength,
            fragmentCount = #fragments,
        }
        return encodedLength
    end
    local function summaryExternalizationCandidates()
        local candidates = {}
        for _, key in ipairs(sortedStringKeys(summary)) do
            if key ~= "recentInteractions"
                and key ~= "chunkedInteractionDiagnosticCollections"
                and key ~= "chunkedInteractionDiagnosticSummaryFields"
                and summary[key.."ExportMode"] == nil then
                local value = summary[key]
                if type(value) == "table" then
                    local encoded = encodeStage("summary-field-size-"..key, {[key] = value})
                    candidates[#candidates+1] = {key = key, bytes = #encoded, value = value}
                end
            end
        end
        table.sort(candidates, function(a,b)
            if a.bytes == b.bytes then return a.key < b.key end
            return a.bytes > b.bytes
        end)
        return candidates
    end
    local function tryExternalizeLargestSummaryField()
        local candidates = summaryExternalizationCandidates()
        local chosen = candidates[1]
        if not chosen then return nil, nil end
        local bytes = queueSummaryFieldFragments(chosen.key, chosen.value)
        packagingDiagnostics.summaryExternalizedFieldCount = packagingDiagnostics.summaryExternalizedFieldCount + 1
        packagingDiagnostics.summaryExternalizedFields[#packagingDiagnostics.summaryExternalizedFields+1] = chosen.key
        return chosen.key, bytes
    end
    summary.chunkedInteractionDiagnosticCollections=chunkedCollections
    summary.chunkedInteractionDiagnosticSummaryFields=chunkedSummaryFields
    local function makePart(items,index,total,meta,historyBatch,historyStart,diagKey,diagBatch,diagStart)
        return {
            version=report.version,placeId=report.placeId,gameId=report.gameId,
            placeVersion=report.placeVersion,inspectedAt=report.inspectedAt,
            gameName=report.gameName,scanId=scanId,partIndex=index,partCount=total,
            featureRequest=meta and report.featureRequest or nil,
            counts=meta and report.counts or nil,
            groups=meta and report.groups or nil,
            scanStats=meta and report.scanStats or nil,
            sessionId=report.sessionId,snapshotId=report.snapshotId,
            parentSnapshotId=report.parentSnapshotId,
            featureEvidence=meta and report.featureEvidence or nil,
            featureReadiness=meta and report.featureReadiness or nil,
            interactionDiagnostics=meta and summary or nil,
            featureSnapshotDelta=meta and report.featureSnapshotDelta or nil,
            automationDiagnostics=meta and report.automationDiagnostics or nil,
            diagnostics=meta and report.diagnostics or nil,
            interactionHistoryChunk=historyBatch,
            interactionHistoryStart=historyStart,
            interactionDiagnosticsChunkKey=diagKey,
            interactionDiagnosticsChunk=diagBatch,
            interactionDiagnosticsChunkStart=diagStart,
            objects=items
        }
    end
    -- Incremental history sizing: avoid repeatedly encoding a growing batch.
    -- Exact-size validation below still splits any unexpectedly large part.
    local historyBatches={}
    local currentHistory={}
    local currentStart=1
    local historyBytes=0
    local function flushHistoryBatch()
        if #currentHistory==0 then return end
        historyBatches[#historyBatches+1]={items=currentHistory,start=currentStart}
        currentHistory={}
        historyBytes=0
    end
    local function enqueueHistoryRecord(record, estimate, logicalIndex)
        if historyBytes+estimate>limit-1500 and #currentHistory>0 then
            flushHistoryBatch()
            currentStart=logicalIndex
        end
        currentHistory[#currentHistory+1]=record
        historyBytes=historyBytes+estimate
    end
    for i,item in ipairs(history) do
        local encoded=encodeStage("history-item-"..i,item)
        local estimate=#encoded+2
        if estimate>limit-1500 then
            local fragments = buildJsonHexFragmentRecords({
                schemaVersion = HISTORY_FRAGMENT_SCHEMA,
                chunkKind = "history-item-fragment",
                chunkKey = "recentInteractions",
                collectionKey = "recentInteractions",
                recordId = "history:" .. tostring(i),
                originalIndex = i,
                fieldPath = "interactionDiagnostics.recentInteractions[" .. tostring(i) .. "]",
                encodedValue = encoded,
            })
            for _, fragment in ipairs(fragments) do
                local fragmentEncoded = encodeStage("history-fragment-"..tostring(fragment.fragmentIndex), fragment)
                enqueueHistoryRecord(fragment, #fragmentEncoded + 2, i)
            end
        else
            enqueueHistoryRecord(item, estimate, i)
        end
    end
    flushHistoryBatch()
    -- Reserve a dedicated metadata part, so object payloads cannot force
    -- large shared diagnostics into an oversized first object part.
    local payloads={{items={},meta=true}}
    for _,batch in ipairs(historyBatches) do
        payloads[#payloads+1]={items={},history=batch.items,historyStart=batch.start}
    end
    for _,batch in ipairs(diagnosticCollectionBatches) do
        payloads[#payloads+1]={items={},diagKey=batch.key,diag=batch.items,diagStart=batch.start}
    end
    for _,items in ipairs(chunks) do payloads[#payloads+1]={items=items} end
    local changed=true
    while changed do
        changed=false
        local total=#payloads
        for i=1,total do
            local entry=payloads[i]
            local body=encodeStage("size-check-"..i,
                makePart(entry.items,i,total,entry.meta,entry.history,entry.historyStart,
                    entry.diagKey,entry.diag,entry.diagStart))
            if entry.meta then packagingDiagnostics.summaryEncodedBytes = #body end
            if #body>limit then
                packagingDiagnostics.overflowEvents = packagingDiagnostics.overflowEvents + 1
                if entry.meta then
                    local previousBatchCount = #diagnosticCollectionBatches
                    local externalizedKey, externalizedBytes = tryExternalizeLargestSummaryField()
                    if externalizedKey == nil then
                        error("Shared scan summary exceeds receiver limit ("
                            .. tostring(#body) .. "/" .. tostring(limit) .. ")")
                    end
                    packagingDiagnostics.status = "summary-externalized"
                    packagingDiagnostics.lastExternalizedField = externalizedKey
                    packagingDiagnostics.lastExternalizedBytes = externalizedBytes
                    for batchIndex = previousBatchCount + 1, #diagnosticCollectionBatches do
                        local batch = diagnosticCollectionBatches[batchIndex]
                        payloads[#payloads+1] = {
                            items = {},
                            diagKey = batch.key,
                            diag = batch.items,
                            diagStart = batch.start,
                        }
                    end
                elseif entry.history then
                    if #entry.history<=1 then
                        error("Single history event exceeds receiver limit")
                    end
                    local midpoint=math.floor(#entry.history/2)
                    local left,right={},{}
                    for j,v in ipairs(entry.history) do
                        if j<=midpoint then left[#left+1]=v else right[#right+1]=v end
                    end
                    payloads[i]={items={},history=left,historyStart=entry.historyStart}
                    table.insert(payloads,i+1,{items={},history=right,
                        historyStart=entry.historyStart+midpoint})
                elseif entry.diag then
                    if #entry.diag<=1 then
                        local diagPath = "interactionDiagnostics." .. tostring(entry.diagKey)
                        local encodedItemBytes = 0
                        if type(entry.diag[1]) == "table" then
                            if type(entry.diag[1].fieldPath) == "string" and entry.diag[1].fieldPath ~= "" then
                                diagPath = entry.diag[1].fieldPath
                            end
                            local okEncoded, encodedItem = pcall(function()
                                return encodeStage("diag-overflow-item-size", entry.diag[1])
                            end)
                            if okEncoded then encodedItemBytes = #encodedItem end
                        end
                        error("Single interaction diagnostics chunk item exceeds receiver limit ("
                            ..tostring(entry.diagKey).."; path="..tostring(diagPath)
                            .."; itemBytes="..tostring(encodedItemBytes)
                            .."; limit="..tostring(limit)..")")
                    end
                    local midpoint=math.floor(#entry.diag/2)
                    local left,right={},{}
                    for j,v in ipairs(entry.diag) do
                        if j<=midpoint then left[#left+1]=v else right[#right+1]=v end
                    end
                    payloads[i]={items={},diagKey=entry.diagKey,diag=left,diagStart=entry.diagStart}
                    table.insert(payloads,i+1,{items={},diagKey=entry.diagKey,
                        diag=right,diagStart=entry.diagStart+midpoint})
                else
                    if #entry.items<=1 then
                        error("Single object exceeds receiver limit")
                    end
                    local midpoint=math.floor(#entry.items/2)
                    local left,right={},{}
                    for j,v in ipairs(entry.items) do
                        if j<=midpoint then left[#left+1]=v else right[#right+1]=v end
                    end
                    payloads[i]={items=left}
                    table.insert(payloads,i+1,{items=right})
                end
                changed=true
                break
            end
        end
    end
    local parts={}
    local largestPartBytes = 0
    for i,entry in ipairs(payloads) do
        local body=encodeStage("part-"..i,
            makePart(entry.items,i,#payloads,entry.meta,entry.history,entry.historyStart,
                entry.diagKey,entry.diag,entry.diagStart))
        if #body>limit then error("Unexpected oversized part "..i) end
        if #body > largestPartBytes then largestPartBytes = #body end
        parts[#parts+1]=body
    end
    packagingDiagnostics.generatedPartCount = #parts
    packagingDiagnostics.largestPartBytes = largestPartBytes
    packagingDiagnostics.status = "packaged"
    report.localPerformance = report.localPerformance or {}
    report.localPerformance.serializationSeconds = math.floor((os.clock()-prepareStarted)*1000+0.5)/1000
    report.localPerformance.uploadParts = #parts
    local bytes = 0
    for _, body in ipairs(parts) do bytes = bytes + #body end
    report.localPerformance.uploadBytes = bytes
    packagingDiagnostics.totalPartBytes = bytes
    packagingDiagnostics.durationSeconds = report.localPerformance.serializationSeconds
    report.localPerformance.packagingDiagnostics = packagingDiagnostics
    report.interactionDiagnosticsManifestSummary = summary
    return parts, scanId, summary
end

-- Dynamic discovery records newly replicated instances without accessing script source.
-- Changes are uploaded as independent, searchable delta scans.
