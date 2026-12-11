function aiReportSortedKeys(map)
    local keys = {}
    if type(map) ~= "table" then return keys end
    for key, _ in pairs(map) do
        if type(key) == "string" then keys[#keys + 1] = key end
    end
    table.sort(keys)
    return keys
end

if type(setOutputText) ~= "function" then
    setOutputText = function(text)
        if type(output) == "table" then output.Text = tostring(text or "") end
    end
end


function aiReportMarkdownBulletList(values, emptyMessage)
    if type(values) ~= "table" or #values == 0 then
        return "- " .. tostring(emptyMessage or "None recorded")
    end
    local lines = {}
    for _, value in ipairs(values) do
        lines[#lines + 1] = "- " .. tostring(value)
    end
    return table.concat(lines, "\n")
end

function aiReportSafeComponent(value, fallback)
    local text = tostring(value or "")
    text = text:gsub("[^%w%-_]", "_")
    text = text:gsub("_+", "_")
    if text == "" then text = fallback or "unknown" end
    if #text > 80 then text = text:sub(1, 80) end
    return text
end

function aiReportBuildPrivacySafeInteractionDiagnostics(diagnostics)
    local source = type(diagnostics) == "table" and diagnostics or {}
    local summary = {
        schemaVersion = "30.6.ai-report.interaction-diagnostics-summary.1",
        privacyFiltered = true,
        privacyPolicy = "AI-first diagnostics exclude raw object paths, player identifiers, and full runtime collections; consult canonical/raw evidence when authorized.",
        excludedFields = {
            "recentInteractions",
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
        },
    }
    local scalarKeys = {
        "observerReady", "enabledAtExport", "listenersAttached", "callbacksFired",
        "stateDeltaEvents", "pendingObservationEvents", "cumulativeChangeEvents",
        "totalInteractionEvents", "attributedEvents", "unattributedEvents",
        "interactionHistoryLimit", "historyTotal", "targetedCaptureTimelineEventsTotal",
    }
    for _, key in ipairs(scalarKeys) do
        local value = source[key]
        local valueType = type(value)
        if valueType == "boolean" or valueType == "number" or valueType == "string" then
            summary[key] = value
        end
    end
    local nestedKeys = {
        "callbackSourceBreakdown", "callbackAttributionBreakdown", "spatialStats",
        "workflowStats", "workflowGenerationDiagnostics", "inputObserverState",
    }
    for _, key in ipairs(nestedKeys) do
        if type(source[key]) == "table" then
            local nested = {}
            for nestedKey, value in pairs(source[key]) do
                local valueType = type(value)
                if valueType == "boolean" or valueType == "number" or valueType == "string" then
                    nested[tostring(nestedKey)] = value
                end
            end
            summary[key] = nested
        end
    end
    return summary
end

function aiReportInferInputFeatureFromTargetMetadata(metadata)
    if type(metadata) ~= "table" or type(metadata.clickTargetSummary) ~= "table" then
        return nil, nil, nil
    end
    local target = metadata.clickTargetSummary
    if target.classification ~= "confirmed-gui-target" then return nil, nil, nil end

    local featureTerms = {
        training = {"training", "gym", "strength", "agility", "treadmill"},
        progression = {"progression", "bubble", "capacity", "blow", "farm"},
        rebirth = {"rebirth"}, pets = {"pet", "hatch", "egg"},
        shops = {"shop", "purchase", "store", "sell", "upgrade"},
        travel = {"teleport", "portal"}, bosses = {"boss", "arena"},
        quests = {"quest", "mission"}, combat = {"combat", "attack", "damage", "weapon", "gun", "ammo", "reload", "shoot"},
        inventory = {"inventory", "equip"}, rewards = {"reward", "claim"},
    }
    local scores, evidence = {}, {}
    local function add(feature, weight, signal)
        scores[feature] = (scores[feature] or 0) + weight
        evidence[feature] = evidence[feature] or {}
        evidence[feature][#evidence[feature] + 1] = signal
    end
    local function scanPath(path)
        if type(path) ~= "string" then return end
        for segment in path:gmatch("[^%.]+") do
            local lower = segment:lower()
            for feature, terms in pairs(featureTerms) do
                for _, term in ipairs(terms) do
                    if lower:find(term, 1, true) then
                        add(feature, 2, "target-path:" .. lower)
                        break
                    end
                end
            end
        end
    end
    scanPath(target.topmostGuiPath)
    local ranked = {}
    for feature, score in pairs(scores) do
        ranked[#ranked + 1] = {feature = feature, score = score, evidence = evidence[feature]}
    end
    table.sort(ranked, function(left, right)
        if left.score == right.score then return left.feature < right.feature end
        return left.score > right.score
    end)
    local first, second = ranked[1], ranked[2]
    if not first or first.score < 2 or (second and first.score <= second.score) then
        return nil, nil, nil
    end
    return first.feature, "confirmed-gui-target-path", {
        score = first.score,
        evidence = first.evidence,
        targetPath = target.topmostGuiPath,
    }
end

function aiReportDecodePendingParts()
    local expectedParts = type(pendingParts) == "table" and #pendingParts or 0
    if expectedParts <= 0 then
        return nil, "no-inspection-parts"
    end

    local decoded = {
        scanId = nil,
        placeId = nil,
        partCount = expectedParts,
        parts = {},
        objects = {},
        duplicateObjectIdentities = 0,
        totalPartBytes = 0,
        interactionHistoryChunks = {},
        interactionDiagnosticsChunks = {},
        interactionHistoryItemCount = 0,
        interactionHistoryRecords = {},
        interactionFeatureCounts = {},
        interactionTransactionCount = 0,
        explicitSystemRelationships = {},
        interactionDiagnosticsSummary = nil,
        interactionDiagnosticsCollectionTotals = {},
    }

    local objectIdentitySeen = {}
    local interactionTransactionFeatures = {}

    local function numberOrNil(value)
        if type(value) == "number" then return value end
        if type(value) == "string" then
            local parsed = tonumber(value)
            if type(parsed) == "number" then return parsed end
        end
        return nil
    end

    for index, body in ipairs(pendingParts) do
        if type(body) ~= "string" or body == "" then
            return nil, "invalid-part-body-" .. tostring(index)
        end
        decoded.totalPartBytes = decoded.totalPartBytes + #body
        local okDecode, payload = pcall(function()
            return HttpService:JSONDecode(body)
        end)
        if not okDecode or type(payload) ~= "table" then
            return nil, "invalid-part-json-" .. tostring(index)
        end
        if payload.partIndex ~= index or payload.partCount ~= expectedParts then
            return nil, "part-order-mismatch-" .. tostring(index)
        end
        if type(payload.scanId) ~= "string" or payload.scanId == "" then
            return nil, "missing-part-scan-id-" .. tostring(index)
        end
        if decoded.scanId == nil then
            decoded.scanId = payload.scanId
        elseif decoded.scanId ~= payload.scanId then
            return nil, "scan-id-mismatch-" .. tostring(index)
        end

        if decoded.placeId == nil and type(payload.placeId) == "number" then
            decoded.placeId = payload.placeId
        elseif type(payload.placeId) == "number" and decoded.placeId ~= payload.placeId then
            return nil, "place-id-mismatch-" .. tostring(index)
        end

        if type(payload.interactionDiagnostics) == "table" then
            local summary = payload.interactionDiagnostics
            local diagnosticsSummary = decoded.interactionDiagnosticsSummary or {}
            local totalEvents = numberOrNil(summary.totalInteractionEvents)
            if totalEvents then
                diagnosticsSummary.totalInteractionEvents = math.max(diagnosticsSummary.totalInteractionEvents or 0, totalEvents)
            end
            local historyTotal = numberOrNil(summary.historyTotal)
            if historyTotal then
                diagnosticsSummary.historyTotal = math.max(diagnosticsSummary.historyTotal or 0, historyTotal)
            end
            local callbacksFired = numberOrNil(summary.callbacksFired)
            if callbacksFired then
                diagnosticsSummary.callbacksFired = math.max(diagnosticsSummary.callbacksFired or 0, callbacksFired)
            end

            local targetedTimelineEvents = numberOrNil(summary.targetedCaptureTimelineEventsTotal)
            if targetedTimelineEvents then
                diagnosticsSummary.targetedCaptureTimelineEventsTotal = math.max(
                    diagnosticsSummary.targetedCaptureTimelineEventsTotal or 0,
                    targetedTimelineEvents
                )
            end

            if type(summary.workflowStats) == "table" then
                local recordedWorkflowEvents = numberOrNil(summary.workflowStats.recordedEvents)
                if recordedWorkflowEvents then
                    diagnosticsSummary.workflowRecordedEvents = math.max(
                        diagnosticsSummary.workflowRecordedEvents or 0,
                        recordedWorkflowEvents
                    )
                end
            end

            if type(summary.chunkedInteractionDiagnosticCollections) == "table" then
                for _, key in ipairs(summary.chunkedInteractionDiagnosticCollections) do
                    if type(key) == "string" and key ~= "" then
                        local totalKey = key .. "Total"
                        local countValue = numberOrNil(summary[totalKey])
                        if countValue then
                            decoded.interactionDiagnosticsCollectionTotals[key] = math.max(
                                decoded.interactionDiagnosticsCollectionTotals[key] or 0,
                                countValue
                            )
                        end
                    end
                end
            end
            decoded.interactionDiagnosticsSummary = diagnosticsSummary
        end

        local objectCount = 0
        if type(payload.objects) == "table" then
            for _, obj in ipairs(payload.objects) do
                if type(obj) == "table" then
                    objectCount = objectCount + 1
                    decoded.objects[#decoded.objects + 1] = obj
                    local identityKey = tostring(obj.path or "") .. "|" .. tostring(obj.class or "")
                        .. "|" .. tostring(obj.category or "")
                    if objectIdentitySeen[identityKey] then
                        decoded.duplicateObjectIdentities = decoded.duplicateObjectIdentities + 1
                    else
                        objectIdentitySeen[identityKey] = true
                    end
                end
            end
        end

        if type(payload.interactionHistoryChunk) == "table" and #payload.interactionHistoryChunk > 0 then
            decoded.interactionHistoryChunks[#decoded.interactionHistoryChunks + 1] = {
                partIndex = index,
                start = tonumber(payload.interactionHistoryStart) or 1,
                itemCount = #payload.interactionHistoryChunk,
            }

            decoded.interactionHistoryItemCount = decoded.interactionHistoryItemCount + #payload.interactionHistoryChunk

            for _, historyItem in ipairs(payload.interactionHistoryChunk) do
                if type(historyItem) == "table" then
                    decoded.interactionHistoryRecords[#decoded.interactionHistoryRecords + 1] = historyItem

                    local feature = historyItem.featureCandidate
                    if (type(feature) ~= "string" or feature == "") and type(historyItem.workflow) == "table" then
                        local workflowFeature = historyItem.workflow.featureCandidate
                        if type(workflowFeature) == "string" and workflowFeature ~= "" then
                            feature = workflowFeature
                        end
                    end

                    if type(feature) == "string" and feature ~= "" then
                        decoded.interactionFeatureCounts[feature] = (decoded.interactionFeatureCounts[feature] or 0) + 1

                        if historyItem.transactionId ~= nil then
                            local txId = tostring(historyItem.transactionId)
                            local txFeatures = interactionTransactionFeatures[txId]
                            if type(txFeatures) ~= "table" then
                                txFeatures = {}
                                interactionTransactionFeatures[txId] = txFeatures
                            end
                            txFeatures[feature] = true
                        end
                    end
                end
            end
        end

        if type(payload.interactionDiagnosticsChunk) == "table" and #payload.interactionDiagnosticsChunk > 0 then
            local sample = payload.interactionDiagnosticsChunk[1]
            decoded.interactionDiagnosticsChunks[#decoded.interactionDiagnosticsChunks + 1] = {
                partIndex = index,
                chunkKey = payload.interactionDiagnosticsChunkKey,
                start = tonumber(payload.interactionDiagnosticsChunkStart) or 1,
                itemCount = #payload.interactionDiagnosticsChunk,
                chunkKind = type(sample) == "table" and sample.chunkKind or nil,
                schemaVersion = type(sample) == "table" and sample.schemaVersion or nil,
            }
        end

        decoded.parts[#decoded.parts + 1] = {
            partIndex = index,
            bytes = #body,
            objectCount = objectCount,
            hasMetadata = type(payload.scanStats) == "table",
        }
    end

    local relationshipPairs = {}
    for transactionId, featureSet in pairs(interactionTransactionFeatures) do
        decoded.interactionTransactionCount = decoded.interactionTransactionCount + 1

        local featureList = {}
        for featureName, present in pairs(featureSet) do
            if present == true then featureList[#featureList + 1] = featureName end
        end
        table.sort(featureList)

        if #featureList >= 2 then
            for i = 1, #featureList do
                for j = i + 1, #featureList do
                    local fromSystem = featureList[i]
                    local toSystem = featureList[j]
                    local pairKey = fromSystem .. "->" .. toSystem
                    local bucket = relationshipPairs[pairKey]
                    if type(bucket) ~= "table" then
                        bucket = {
                            fromSystem = fromSystem,
                            toSystem = toSystem,
                            sharedTransactions = 0,
                            sampleTransactionIds = {},
                        }
                        relationshipPairs[pairKey] = bucket
                    end
                    bucket.sharedTransactions = bucket.sharedTransactions + 1
                    if #bucket.sampleTransactionIds < 5 then
                        bucket.sampleTransactionIds[#bucket.sampleTransactionIds + 1] = transactionId
                    end
                end
            end
        end
    end

    for _, relation in pairs(relationshipPairs) do
        decoded.explicitSystemRelationships[#decoded.explicitSystemRelationships + 1] = relation
    end

    table.sort(decoded.explicitSystemRelationships, function(left, right)
        if left.sharedTransactions == right.sharedTransactions then
            if left.fromSystem == right.fromSystem then
                return left.toSystem < right.toSystem
            end
            return left.fromSystem < right.fromSystem
        end
        return left.sharedTransactions > right.sharedTransactions
    end)

    if #decoded.explicitSystemRelationships > 48 then
        local limited = {}
        for i = 1, 48 do
            limited[#limited + 1] = decoded.explicitSystemRelationships[i]
        end
        decoded.explicitSystemRelationships = limited
    end

    if decoded.scanId == nil then
        return nil, "scan-id-unavailable"
    end
    if decoded.placeId == nil then
        decoded.placeId = game.PlaceId
    end
    return decoded, nil
end

function aiReportBuildSystems(featureEvidence, featureReadiness, relationshipHints)
    local systems = {}

    if type(featureEvidence) ~= "table" then featureEvidence = {} end
    if type(featureReadiness) ~= "table" then featureReadiness = {} end
    if type(relationshipHints) ~= "table" then relationshipHints = {} end

    local keys = {}
    local seen = {}
    for name, _ in pairs(featureEvidence) do
        if type(name) == "string" and name ~= "" and not seen[name] then
            seen[name] = true
            keys[#keys + 1] = name
        end
    end
    for name, _ in pairs(featureReadiness) do
        if type(name) == "string" and name ~= "" and not seen[name] then
            seen[name] = true
            keys[#keys + 1] = name
        end
    end
    table.sort(keys)

    local systemLookup = {}

    for _, name in ipairs(keys) do
        local evidence = type(featureEvidence[name]) == "table" and featureEvidence[name] or {}
        local readiness = type(featureReadiness[name]) == "table" and featureReadiness[name] or {}
        local observedStateChange = readiness.observedStateChange == true
        local observed = readiness.observed == true
        local evidenceStatus = tostring(evidence.status or "")
        local discovered = readiness.discovered == true or (evidenceStatus ~= "" and evidenceStatus ~= "not-discovered")

        local confidenceClass = "candidate-inferred-from-static-evidence"
        local evidenceTier = "static-candidate"
        local verificationStatus = "unverified"

        if observedStateChange then
            confidenceClass = "observed-client-state-change"
            evidenceTier = "observed-state-delta"
            verificationStatus = "observed-client-state-change"
        elseif observed then
            confidenceClass = "observed-client-interaction"
            evidenceTier = "observed-interaction"
            verificationStatus = "observed-client-interaction"
        elseif not discovered then
            confidenceClass = "not-observed"
            evidenceTier = "not-observed"
            verificationStatus = "not-observed"
        elseif evidenceStatus == "candidate-weak-static-name-match" then
            confidenceClass = "candidate-weak-static-name-match"
            evidenceTier = "weak-static-candidate"
            verificationStatus = "name-only-candidate"
        elseif evidenceStatus == "candidate-multi-signal-static-match" then
            confidenceClass = "candidate-multi-signal-static-match"
            evidenceTier = "multi-signal-static-candidate"
            verificationStatus = "static-multi-signal-candidate"
        end

        systems[#systems + 1] = {
            systemId = name,
            status = tostring(evidence.status or readiness.readiness or "candidate-needs-verification"),
            confidence = tostring(evidence.confidence or "not-classified"),
            confidenceClass = confidenceClass,
            evidenceTier = evidenceTier,
            verificationStatus = verificationStatus,
            observed = observed,
            observedStateChange = observedStateChange,
            discovered = discovered,
            readiness = tostring(readiness.readiness or "unknown"),
            evidence = evidence,
            readinessRecord = readiness,
        }

        systemLookup[name] = true
    end

    local relationships = {}
    for _, hint in ipairs(relationshipHints) do
        if type(hint) == "table" then
            local fromSystem = hint.fromSystem
            local toSystem = hint.toSystem
            local sharedTransactions = tonumber(hint.sharedTransactions) or 0

            if type(fromSystem) == "string" and fromSystem ~= ""
                and type(toSystem) == "string" and toSystem ~= ""
                and fromSystem ~= toSystem
                and sharedTransactions > 0
                and systemLookup[fromSystem] == true
                and systemLookup[toSystem] == true then
                relationships[#relationships + 1] = {
                    fromSystem = fromSystem,
                    toSystem = toSystem,
                    relationshipType = "co-observed-in-shared-transaction",
                    confidenceClass = "observed-client-transaction-link-non-causal",
                    evidenceBasis = "Both systems were observed under the same runtime interaction transaction IDs. This is correlation evidence, not causality proof.",
                    sharedTransactions = sharedTransactions,
                    sampleTransactionIds = hint.sampleTransactionIds,
                    causalVerification = false,
                    serverAuthorityVerified = false,
                }
            end
        end
    end

    return systems, relationships
end

function aiReportBuildObjectInventory(objects, decoded)
    local byClass = {}
    local byCategory = {}
    local byRoot = {}
    local hierarchySample = {}
    local representativeObjectsSample = {}
    local representativeObjectKeys = {}

    local function sortedTopCounts(map, limit)
        local rows = {}
        for key, count in pairs(map) do
            rows[#rows + 1] = {name = key, count = count}
        end
        table.sort(rows, function(left, right)
            if left.count == right.count then
                return left.name < right.name
            end
            return left.count > right.count
        end)
        if #rows <= limit then return rows end
        local trimmed = {}
        for i = 1, limit do trimmed[#trimmed + 1] = rows[i] end
        return trimmed
    end

    for _, obj in ipairs(objects) do
        local className = tostring(obj.class or "Unknown")
        local category = tostring(obj.category or "other")
        local path = tostring(obj.path or "")
        byClass[className] = (byClass[className] or 0) + 1
        byCategory[category] = (byCategory[category] or 0) + 1

        local root = path:match("^([^.]+)") or "unknown"
        byRoot[root] = (byRoot[root] or 0) + 1

        if #hierarchySample < 1200 then
            local parentPath = path:match("^(.*)%.[^.]+$")
            if parentPath and parentPath ~= "" then
                hierarchySample[#hierarchySample + 1] = {
                    parentPath = parentPath,
                    childPath = path,
                    childClass = className,
                }
            end
        end

        if #representativeObjectsSample < 1800 and path ~= "" then
            local key = path .. "|" .. className
            if representativeObjectKeys[key] ~= true then
                representativeObjectKeys[key] = true
                representativeObjectsSample[#representativeObjectsSample + 1] = {
                    path = path,
                    class = className,
                    category = category,
                }
            end
        end
    end

    local objectCount = #objects
    local expectedParts = type(decoded) == "table" and decoded.partCount or nil

    return {
        schemaVersion = "30.6.ai-report.object-inventory.2",
        generatedAt = os.date("!%Y-%m-%dT%H:%M:%SZ"),
        inventoryMode = "ai-first-summary-with-raw-evidence-references",
        objectCount = objectCount,
        classCounts = byClass,
        categoryCounts = byCategory,
        rootCounts = byRoot,
        topClasses = sortedTopCounts(byClass, 32),
        topRoots = sortedTopCounts(byRoot, 24),
        hierarchyEdgesSample = hierarchySample,
        hierarchyEdgesSampleTruncated = #hierarchySample >= 1200,
        representativeObjectsSample = representativeObjectsSample,
        representativeObjectsSampleTruncated = objectCount > #representativeObjectsSample,
        rawEvidenceReference = {
            partPathPattern = "RawEvidence/part-*.json",
            expectedPartCount = expectedParts,
            completeObjectRecordsPreserved = true,
            retrievalHint = "Use RawEvidence numbered part files for full object records and lossless replay.",
        },
        duplicateHeavyObjectListingAvoided = true,
        duplicateHeavyObjectListingReason = "Full object listing is preserved in RawEvidence parts to keep AI-first summary compact.",
    }
end

function aiReportComputeClassificationMetrics(expectedSystems, systems, options)
    if type(options) ~= "table" then options = {} end

    local expectedSet = {}
    if type(expectedSystems) == "table" then
        if #expectedSystems > 0 then
            for _, value in ipairs(expectedSystems) do
                if type(value) == "string" and value ~= "" then expectedSet[value] = true end
            end
        else
            for key, value in pairs(expectedSystems) do
                if value == true and type(key) == "string" and key ~= "" then
                    expectedSet[key] = true
                end
            end
        end
    end

    local predictedSet = {}
    local observedOnly = options.observedOnly == true
    local excludeWeakStatic = options.excludeWeakStatic == true

    if type(systems) == "table" then
        for _, system in ipairs(systems) do
            if type(system) == "table" then
                local systemId = system.systemId
                if type(systemId) == "string" and systemId ~= "" then
                    local include = false
                    if observedOnly then
                        include = system.observed == true or system.observedStateChange == true
                    else
                        include = system.discovered == true or tostring(system.status or "") ~= "not-discovered"
                    end
                    if include and excludeWeakStatic and system.evidenceTier == "weak-static-candidate" then
                        include = false
                    end
                    if include then predictedSet[systemId] = true end
                end
            end
        end
    end

    local truePositives = {}
    local falsePositives = {}
    local falseNegatives = {}

    for systemId, _ in pairs(predictedSet) do
        if expectedSet[systemId] == true then
            truePositives[#truePositives + 1] = systemId
        else
            falsePositives[#falsePositives + 1] = systemId
        end
    end

    for systemId, _ in pairs(expectedSet) do
        if predictedSet[systemId] ~= true then
            falseNegatives[#falseNegatives + 1] = systemId
        end
    end

    table.sort(truePositives)
    table.sort(falsePositives)
    table.sort(falseNegatives)

    local expectedCount = 0
    for _, present in pairs(expectedSet) do
        if present == true then expectedCount = expectedCount + 1 end
    end
    local predictedCount = 0
    for _, present in pairs(predictedSet) do
        if present == true then predictedCount = predictedCount + 1 end
    end

    local tp = #truePositives
    local fp = #falsePositives
    local fn = #falseNegatives

    local precision = (tp + fp) > 0 and tp / (tp + fp) or 0
    local recall = (tp + fn) > 0 and tp / (tp + fn) or 0
    local f1 = (precision + recall) > 0 and (2 * precision * recall) / (precision + recall) or 0

    return {
        expectedCount = expectedCount,
        predictedCount = predictedCount,
        truePositives = truePositives,
        falsePositives = falsePositives,
        falseNegatives = falseNegatives,
        tp = tp,
        fp = fp,
        fn = fn,
        precision = precision,
        recall = recall,
        f1 = f1,
    }
end

function aiReportEstimateLegacyObjectInventoryBytes(objectInventory, objects)
    if type(objectInventory) ~= "table" then return 0 end
    if type(objects) ~= "table" then objects = {} end
    local legacyInventory = {
        schemaVersion = "30.6.ai-report.object-inventory.1",
        generatedAt = objectInventory.generatedAt,
        objectCount = objectInventory.objectCount,
        classCounts = objectInventory.classCounts,
        categoryCounts = objectInventory.categoryCounts,
        rootCounts = objectInventory.rootCounts,
        hierarchyEdgesSample = objectInventory.hierarchyEdgesSample,
        hierarchyEdgesSampleTruncated = objectInventory.hierarchyEdgesSampleTruncated,
        objects = objects,
    }
    local encoded = encodeStage("ai-report-object-inventory-legacy-estimate", legacyInventory)
    if type(encoded) ~= "string" then return 0 end
    return #encoded
end


function aiReportCloneExportValue(value, depth)
    depth = depth or 0
    local kind = type(value)
    if kind == "nil" then return nil end
    if kind == "boolean" or kind == "number" or kind == "string" then return value end
    if kind ~= "table" then return tostring(value) end
    if depth >= 6 then return "[max-depth]" end

    local cloned = {}
    local count = 0
    local numericMax = 0
    local numericCount = 0
    local numericOnly = true

    for key, _ in pairs(value) do
        count = count + 1
        if type(key) == "number" and key >= 1 and key % 1 == 0 then
            if key > numericMax then numericMax = key end
            numericCount = numericCount + 1
        else
            numericOnly = false
        end
        if count >= 320 then break end
    end

    if numericOnly and numericCount > 0 and numericMax == numericCount then
        for i = 1, math.min(numericMax, 320) do
            cloned[i] = aiReportCloneExportValue(value[i], depth + 1)
        end
        return cloned
    end

    local keys = {}
    for key, _ in pairs(value) do
        keys[#keys + 1] = key
    end
    table.sort(keys, function(left, right)
        return tostring(left) < tostring(right)
    end)

    for i = 1, math.min(#keys, 320) do
        local key = keys[i]
        local keyText = type(key) == "string" and key or tostring(key)
        cloned[keyText] = aiReportCloneExportValue(value[key], depth + 1)
    end
    if #keys > 320 then cloned.__truncatedKeys = #keys - 320 end
    return cloned
end

function aiReportBuildInteractionRecordKey(record)
    if type(record) ~= "table" then return "invalid-record" end
    local sequence = tostring(record.sequence or "")
    local observedAt = tostring(record.observedAt or "")
    local transactionId = tostring(record.transactionId or "")
    local pathIdentity = tostring(record.pathIdentity or record.path or "")
    local actionKind = tostring(record.actionKind or "")
    local featureCandidate = tostring(record.featureCandidate or "")
    local controlType = tostring(record.controlType or "")
    return table.concat({sequence, observedAt, transactionId, pathIdentity, actionKind, featureCandidate, controlType}, "|")
end

function aiReportMergeRuntimeInteractionRecords(scanRecords, liveRecords)
    if type(scanRecords) ~= "table" then scanRecords = {} end
    if type(liveRecords) ~= "table" then liveRecords = {} end

    local merged = {}
    local indexByKey = {}
    local duplicateInputsSuppressed = 0

    local function addRecord(sourceLabel, record)
        if type(record) ~= "table" then return end
        local key = aiReportBuildInteractionRecordKey(record)
        local index = indexByKey[key]
        if index then
            local existing = merged[index]
            if sourceLabel == "scan-snapshot" then
                existing.fromScanSnapshot = true
            elseif sourceLabel == "live-retained" then
                existing.fromLiveObserver = true
            end
            duplicateInputsSuppressed = duplicateInputsSuppressed + 1
            return
        end

        local cloned = aiReportCloneExportValue(record, 0)
        cloned.runtimeRecordKey = key
        cloned.fromScanSnapshot = sourceLabel == "scan-snapshot"
        cloned.fromLiveObserver = sourceLabel == "live-retained"
        merged[#merged + 1] = cloned
        indexByKey[key] = #merged
    end

    for _, record in ipairs(scanRecords) do
        addRecord("scan-snapshot", record)
    end
    for _, record in ipairs(liveRecords) do
        addRecord("live-retained", record)
    end

    table.sort(merged, function(left, right)
        local leftSequence = tonumber(left.sequence) or 0
        local rightSequence = tonumber(right.sequence) or 0
        if leftSequence == rightSequence then
            local leftObserved = tostring(left.observedAt or "")
            local rightObserved = tostring(right.observedAt or "")
            if leftObserved == rightObserved then
                return tostring(left.runtimeRecordKey or "") < tostring(right.runtimeRecordKey or "")
            end
            return leftObserved < rightObserved
        end
        return leftSequence < rightSequence
    end)

    local scanSnapshotOnly = 0
    local liveRetainedOnly = 0
    local shared = 0
    for _, record in ipairs(merged) do
        if record.fromScanSnapshot and record.fromLiveObserver then
            shared = shared + 1
        elseif record.fromScanSnapshot then
            scanSnapshotOnly = scanSnapshotOnly + 1
        elseif record.fromLiveObserver then
            liveRetainedOnly = liveRetainedOnly + 1
        end
    end

    return merged, {
        mergedCount = #merged,
        sharedCount = shared,
        scanSnapshotOnlyCount = scanSnapshotOnly,
        liveRetainedOnlyCount = liveRetainedOnly,
        scanSnapshotInputCount = #scanRecords,
        liveRetainedInputCount = #liveRecords,


        duplicateInputsSuppressed = duplicateInputsSuppressed,
    }
end

function aiReportBuildCanonicalRelationshipCandidates(records, systems)
    if type(records) ~= "table" then records = {} end
    local knownSystems = {}
    if type(systems) == "table" then
        for _, system in ipairs(systems) do
            if type(system) == "table" and type(system.systemId) == "string" then
                knownSystems[system.systemId] = true
            end
        end
    end

    local transactionFeatures = {}
    local transactionCount = 0
    for _, record in ipairs(records) do
        if type(record) == "table" then
            local transactionId = record.transactionId
            local feature = record.featureCandidate
            if transactionId ~= nil and type(feature) == "string" and feature ~= ""
                and knownSystems[feature] then
                local key = tostring(transactionId)
                if not transactionFeatures[key] then
                    transactionFeatures[key] = {}
                    transactionCount = transactionCount + 1
                end
                transactionFeatures[key][feature] = true
            end
        end
    end

    local pairBuckets = {}
    local multiFeatureTransactions = 0
    local transactionsWithFeatureEvidence = 0
    for transactionId, featureSet in pairs(transactionFeatures) do
        local featureList = {}
        for feature, _ in pairs(featureSet) do featureList[#featureList + 1] = feature end
        table.sort(featureList)
        if #featureList > 0 then transactionsWithFeatureEvidence = transactionsWithFeatureEvidence + 1 end
        if #featureList >= 2 then
            multiFeatureTransactions = multiFeatureTransactions + 1
            for i = 1, #featureList do
                for j = i + 1, #featureList do
                    local pairKey = featureList[i] .. "->" .. featureList[j]
                    local bucket = pairBuckets[pairKey]
                    if not bucket then
                        bucket = {
                            fromSystem = featureList[i],
                            toSystem = featureList[j],
                            sharedTransactions = 0,
                            sampleTransactionIds = {},
                        }
                        pairBuckets[pairKey] = bucket
                    end
                    bucket.sharedTransactions = bucket.sharedTransactions + 1
                    if #bucket.sampleTransactionIds < 4 then
                        bucket.sampleTransactionIds[#bucket.sampleTransactionIds + 1] = transactionId
                    end
                end
            end
        end
    end

    local relationships = {}
    for _, relationship in pairs(pairBuckets) do
        relationships[#relationships + 1] = {
            fromSystem = relationship.fromSystem,
            toSystem = relationship.toSystem,
            relationshipType = "co-observed-in-canonical-export-transaction",
            confidenceClass = "observed-client-transaction-link-non-causal",
            evidenceBasis = "Both systems were observed under one retained runtime transaction ID. This is correlation evidence, not causality proof.",
            sharedTransactions = relationship.sharedTransactions,
            sampleTransactionIds = relationship.sampleTransactionIds,
            causalVerification = false,
            serverAuthorityVerified = false,
            source = "canonical-runtime-export",
        }
    end
    table.sort(relationships, function(left, right)
        if left.sharedTransactions == right.sharedTransactions then
            return left.fromSystem .. "->" .. left.toSystem < right.fromSystem .. "->" .. right.toSystem
        end
        return left.sharedTransactions > right.sharedTransactions
    end)
    while #relationships > 48 do table.remove(relationships) end

    return relationships, {
        recordCount = #records,
        transactionCount = transactionCount,
        transactionsWithFeatureEvidence = transactionsWithFeatureEvidence,
        multiFeatureTransactions = multiFeatureTransactions,
        relationshipCount = #relationships,
        zeroRelationshipReason = #relationships > 0 and nil
            or (#records == 0 and "no-canonical-runtime-interaction-records")
            or (transactionsWithFeatureEvidence == 0 and "no-feature-attributed-transaction-records")
            or (multiFeatureTransactions == 0 and "no-shared-transaction-feature-pairs")
            or "no-relationship-candidate-passed-evidence-policy",
    }
end


function aiReportCollectLiveInteractionHistoryRecords()
    local records = {}
    if type(interactionHistory) ~= "table" then return records end
    for _, item in ipairs(interactionHistory) do
        records[#records + 1] = aiReportCloneExportValue(item, 0)
    end
    return records
end

function aiReportCollectLiveRuntimeSampleCollections(targetedCapture)
    local collections = {}
    local statuses = {}

    local function exportCollection(name, source)
        if type(source) == "table" then
            local exported = {}
            for _, item in ipairs(source) do
                exported[#exported + 1] = aiReportCloneExportValue(item, 0)
            end
            collections[name] = exported
            statuses[name] = {
                available = true,
                retainedCount = #source,
                exportedCount = #exported,
                truncated = false,
                unavailableReason = nil,
            }
        else
            collections[name] = {}
            statuses[name] = {
                available = false,
                retainedCount = 0,
                exportedCount = 0,
                truncated = false,
                unavailableReason = "not-retained-in-session",
            }
        end
    end

    exportCollection("cursorObservationHistory", cursorObservationHistory)
    exportCollection("clickTargetObservations", clickTargetObservations)
    exportCollection("clickOutcomeRelationships", clickOutcomeRelationships)
    exportCollection("inputGestureObservations", inputGestureObservations)
    exportCollection("characterOrientationSamples", characterOrientationSamples)
    exportCollection("cameraOrientationSamples", cameraOrientationSamples)
    exportCollection("playerPositionHistory", playerPositionHistory)
    exportCollection("eventPositionSnapshots", eventPositionSnapshots)
    exportCollection("spatialLocationHistory", spatialLocationHistory)

    local timeline = nil
    if type(targetedCapture) == "table" and type(targetedCapture.timelineEvents) == "table" then
        timeline = targetedCapture.timelineEvents
    end
    exportCollection("targetedCaptureTimelineEvents", timeline)

    return collections, statuses
end

function aiReportRuntimeFreshnessSignature()
    local callbacks = 0
    local inputCallbacks = 0
    local historyCount = 0
    local interactionEvents = 0
    local movementEvents = 0
    local stateSnapshotCalls = 0

    if type(observerStats) == "table" then
        callbacks = tonumber(observerStats.callbacksFired) or 0
        inputCallbacks = tonumber(observerStats.inputInteractionCallbacksFired) or 0
        movementEvents = tonumber(observerStats.movementEventsObserved) or 0
        stateSnapshotCalls = tonumber(observerStats.stateSnapshotCalls) or 0
    end
    if type(interactionHistory) == "table" then
        historyCount = #interactionHistory
    end
    if type(interactionEventCount) == "number" then
        interactionEvents = math.max(0, math.floor(interactionEventCount))
    end

    local targetedTicks = 0
    if type(WORKFLOW_HELPERS) == "table" and type(WORKFLOW_HELPERS.getTargetedCaptureSnapshot) == "function" then
        local okSnapshot, targetedSnapshot = pcall(WORKFLOW_HELPERS.getTargetedCaptureSnapshot, false)
        if okSnapshot and type(targetedSnapshot) == "table" and type(targetedSnapshot.summary) == "table" then
            targetedTicks = tonumber(targetedSnapshot.summary.ticks) or 0
        end
    end

    return table.concat({
        tostring(callbacks),
        tostring(inputCallbacks),
        tostring(historyCount),
        tostring(interactionEvents),
        tostring(movementEvents),
        tostring(stateSnapshotCalls),
        tostring(targetedTicks),
    }, ":")
end

function aiReportCollectLiveObserverSnapshot()
    local snapshot = {
        capturedAt = os.date("!%Y-%m-%dT%H:%M:%SZ"),
        callbacksFired = 0,
        inputInteractionCallbacksFired = 0,
        objectInteractionCallbacksFired = 0,
        movementEventsObserved = 0,
        stateSnapshotCalls = 0,
        inputBindingReady = false,
        sweepCompleted = false,
        interactionEventCount = 0,
        interactionHistoryCount = 0,
        interactionHistorySampleStartIndex = nil,
        interactionHistorySample = {},
    }

    if type(observerStats) == "table" then
        snapshot.callbacksFired = tonumber(observerStats.callbacksFired) or 0
        snapshot.inputInteractionCallbacksFired = tonumber(observerStats.inputInteractionCallbacksFired) or 0
        snapshot.objectInteractionCallbacksFired = tonumber(observerStats.objectInteractionCallbacksFired) or 0
        snapshot.movementEventsObserved = tonumber(observerStats.movementEventsObserved) or 0
        snapshot.stateSnapshotCalls = tonumber(observerStats.stateSnapshotCalls) or 0
        snapshot.inputBindingReady = observerStats.inputBindingReady == true
        snapshot.sweepCompleted = observerStats.sweepCompleted == true
    end

    if type(interactionEventCount) == "number" then
        snapshot.interactionEventCount = math.max(0, math.floor(interactionEventCount))
    end

    if type(interactionHistory) == "table" then
        local total = #interactionHistory
        snapshot.interactionHistoryCount = total
        if total > 0 then
            local startIndex = math.max(1, total - 119)
            snapshot.interactionHistorySampleStartIndex = startIndex
            for i = startIndex, total do
                snapshot.interactionHistorySample[#snapshot.interactionHistorySample + 1] = aiReportCloneExportValue(interactionHistory[i], 0)
            end
        end
    end

    return snapshot
end

function aiReportFileEntries(files)
    local entries = {}
    local total = 0
    local keys = aiReportSortedKeys(files)
    for _, path in ipairs(keys) do
        local body = files[path]
        local bytes = type(body) == "string" and #body or 0
        total = total + bytes
        entries[#entries + 1] = {
            path = path,
            bytes = bytes,
        }
    end
    return entries, total
end

function aiReportDeriveReceiverLinks(scanId)
    if type(scanId) ~= "string" or scanId == "" then
        return nil, "scan-id-unavailable"
    end
    if not validEndpoint(endpoint) then
        return nil, "receiver-endpoint-unavailable"
    end
    local host, readKey = endpoint:match("^https://([^/]+)/ingest/([^/]+)/?$")
    if not host or not readKey then
        return nil, "receiver-endpoint-unavailable"
    end
    local root = "https://" .. host .. "/reports/" .. HttpService:UrlEncode(readKey)
        .. "/" .. HttpService:UrlEncode(scanId)
    return {
        metadataUrl = root .. "/metadata",
        integrityUrl = root .. "/integrity",
        manifestUrl = root .. "/manifest",
        downloadUrl = root .. "/download",
        firstPartUrl = root .. "/part-1",
    }, nil
end

function aiReportRequiredFiles()
    return {
        "AI_Instructions.md",
        "GameOverview.md",
        "GameplaySystems.json",
        "ObjectInventory.json",
        "RuntimeObservations.json",
        "CapabilityAssessment.json",
        "InspectionLimitations.md",
        "ReportManifest.json",
        "RawEvidence/manifest.json",
        "RawEvidence/runtime-observations-canonical.json",
    }
end


function aiReportBuildPackage()
    local okInspection, inspectionError = validateInspectionForAiReportExport()
    if not okInspection then
        return nil, inspectionError
    end

    if type(WORKFLOW_HELPERS) == "table" then
        if type(WORKFLOW_HELPERS.flushInputObservationQueueForExport) == "function" then
            pcall(WORKFLOW_HELPERS.flushInputObservationQueueForExport)
        end
        if type(WORKFLOW_HELPERS.captureTargetedObservationTick) == "function" then
            pcall(WORKFLOW_HELPERS.captureTargetedObservationTick, "ai-report-export")
        end
    end

    local decoded, decodeError = aiReportDecodePendingParts()
    if not decoded then
        return nil, decodeError
    end

    local featureEvidence = type(pendingManifest.featureEvidence) == "table" and pendingManifest.featureEvidence or {}
    local featureReadiness = type(pendingManifest.featureReadiness) == "table" and pendingManifest.featureReadiness or {}
    local systems, systemRelationships = aiReportBuildSystems(
        featureEvidence,
        featureReadiness,
        decoded.explicitSystemRelationships
    )

    local objectInventory = aiReportBuildObjectInventory(decoded.objects, decoded)
    local objectInventoryJson = encodeStage("ai-report-object-inventory", objectInventory)
    local objectInventoryBytes = #objectInventoryJson
    local estimatedLegacyObjectInventoryBytes = aiReportEstimateLegacyObjectInventoryBytes(
        objectInventory,
        decoded.objects
    )
    local objectInventoryByteReduction = math.max(0, estimatedLegacyObjectInventoryBytes - objectInventoryBytes)
    local objectInventoryReductionRatio = estimatedLegacyObjectInventoryBytes > 0
        and (objectInventoryByteReduction / estimatedLegacyObjectInventoryBytes)
        or 0

    local diagnosticsSummary = type(decoded.interactionDiagnosticsSummary) == "table" and decoded.interactionDiagnosticsSummary or {}
    local liveObserverSnapshot = aiReportCollectLiveObserverSnapshot()
    local reportedInteractionEvents = tonumber(diagnosticsSummary.totalInteractionEvents) or 0
    local reportedHistoryTotal = tonumber(diagnosticsSummary.historyTotal) or 0
    local reportedCallbacksFired = tonumber(diagnosticsSummary.callbacksFired) or 0
    local reportedTargetedTimelineEvents = tonumber(diagnosticsSummary.targetedCaptureTimelineEventsTotal) or 0
    if reportedTargetedTimelineEvents <= 0
        and type(pendingManifest.interactionDiagnostics) == "table"
        and type(pendingManifest.interactionDiagnostics.targetedCaptureTimelineEvents) == "table" then
        reportedTargetedTimelineEvents = #pendingManifest.interactionDiagnostics.targetedCaptureTimelineEvents
    end

    local liveInteractionEvents = tonumber(liveObserverSnapshot.interactionEventCount) or 0
    local liveHistoryTotal = tonumber(liveObserverSnapshot.interactionHistoryCount) or 0
    local liveCallbacksFired = tonumber(liveObserverSnapshot.callbacksFired) or 0

    local effectiveInteractionEvents = math.max(reportedInteractionEvents, liveInteractionEvents)
    local effectiveHistoryTotal = math.max(reportedHistoryTotal, liveHistoryTotal)
    local effectiveCallbacksFired = math.max(reportedCallbacksFired, liveCallbacksFired)

    local historyChunkCount = #decoded.interactionHistoryChunks
    local historyItemCount = tonumber(decoded.interactionHistoryItemCount) or 0
    local snapshotStaleAtExport = liveHistoryTotal > historyItemCount
        or liveCallbacksFired > reportedCallbacksFired
        or liveInteractionEvents > reportedInteractionEvents
    local liveHistorySupplementApplied = liveHistoryTotal > historyItemCount

    local interactionHistoryLiveSupplement = nil
    if liveHistorySupplementApplied then
        interactionHistoryLiveSupplement = {
            source = "live-observer-post-scan-session",
            scanSnapshotHistoryItems = historyItemCount,
            liveObserverHistoryItems = liveHistoryTotal,
            supplementItemCount = math.max(0, liveHistoryTotal - historyItemCount),
            sampleStartIndex = liveObserverSnapshot.interactionHistorySampleStartIndex,
            sampleItemCount = type(liveObserverSnapshot.interactionHistorySample) == "table"
                and #liveObserverSnapshot.interactionHistorySample or 0,
            sample = liveObserverSnapshot.interactionHistorySample,
            note = "Supplement captures runtime interactions observed after the latest completed scan snapshot; canonical runtime records are preserved in RawEvidence/runtime-observations-canonical.json while numbered scan parts remain scan-snapshot derived.",
        }
    end

    local interactionHistoryDiagnosis = {
        chunkCount = historyChunkCount,
        chunkItemCount = historyItemCount,
        scanSnapshotHistoryItemCount = historyItemCount,
        liveObserverHistoryItemCount = liveHistoryTotal,
        effectiveHistoryItemCount = effectiveHistoryTotal,
        reportedHistoryTotal = reportedHistoryTotal,
        reportedInteractionEvents = reportedInteractionEvents,
        reportedCallbacksFired = reportedCallbacksFired,
        effectiveInteractionEvents = effectiveInteractionEvents,
        effectiveCallbacksFired = effectiveCallbacksFired,
        targetedCaptureTimelineEvents = reportedTargetedTimelineEvents,
        snapshotStaleAtExport = snapshotStaleAtExport,
        status = "history-captured",
        likelyCause = "captured-and-exported",
        guidance = "Use interactionHistoryChunkReferences and RawEvidence parts for full transaction traces.",
    }

    if liveHistorySupplementApplied then
        interactionHistoryDiagnosis.status = "history-captured-live-supplement"
        interactionHistoryDiagnosis.likelyCause = "scan-snapshot-stale-runtime-observations-advanced-after-scan"
        interactionHistoryDiagnosis.guidance = "Canonical export-time runtime records already preserve the retained live interactions; no rescan is required. Run a fresh scan only when you specifically need those interactions duplicated into numbered scan-snapshot parts."
    elseif historyChunkCount <= 0 or historyItemCount <= 0 then
        interactionHistoryDiagnosis.status = "history-not-captured"
        if effectiveInteractionEvents > 0 or effectiveHistoryTotal > 0 then
            interactionHistoryDiagnosis.likelyCause = "interaction-events-summary-present-but-no-history-chunks"
            interactionHistoryDiagnosis.guidance = "Retry in a controlled run and trigger supported controls (GuiButton/ProximityPrompt/ClickDetector/Tool/input observer) while capture is active."
        elseif reportedTargetedTimelineEvents > 0 and effectiveCallbacksFired <= 0 then
            interactionHistoryDiagnosis.likelyCause = "passive-targeted-capture-without-supported-interaction-callbacks"
            interactionHistoryDiagnosis.guidance = "Targeted capture sampled passive camera/loadout/match signals, but no supported gameplay input callbacks were observed. Verify INTERACT observer readiness and trigger supported controls during active capture."
        else
            interactionHistoryDiagnosis.likelyCause = "no-supported-runtime-interactions-observed"
            interactionHistoryDiagnosis.guidance = "During authorised capture, trigger representative gameplay controls and bounded user inputs to generate read-only interaction evidence."
        end
    end

    local observerLifecycleState = "inactive"
    if interactionObserveEnabled then
        if liveObserverSnapshot.inputBindingReady and liveObserverSnapshot.sweepCompleted then
            observerLifecycleState = "active"
        elseif liveObserverSnapshot.inputBindingReady then
            observerLifecycleState = "active-awaiting-control-sweep"
        else
            observerLifecycleState = "active-awaiting-input-bindings"
        end
    end


    local targetedCaptureExport = nil
    if type(WORKFLOW_HELPERS) == "table" and type(WORKFLOW_HELPERS.targetedCaptureForExport) == "function" then
        local okTargeted, payload = pcall(WORKFLOW_HELPERS.targetedCaptureForExport, {
            kind = "ai-report-export",
            scanId = tostring(pendingManifest.scanId or decoded.scanId or "unknown"),
        })
        if okTargeted and type(payload) == "table" then
            targetedCaptureExport = payload
        end
    end

    local liveRetainedHistoryRecords = aiReportCollectLiveInteractionHistoryRecords()
    local mergedRuntimeHistoryRecords, mergedRuntimeHistoryStats = aiReportMergeRuntimeInteractionRecords(
        decoded.interactionHistoryRecords,
        liveRetainedHistoryRecords
    )
    local canonicalRelationshipCandidates, canonicalRelationshipDiagnostics =
        aiReportBuildCanonicalRelationshipCandidates(mergedRuntimeHistoryRecords, systems)
    local existingRelationshipKeys = {}
    for _, relationship in ipairs(systemRelationships) do
        if type(relationship) == "table" then
            existingRelationshipKeys[tostring(relationship.fromSystem) .. "->" .. tostring(relationship.toSystem)] = true
        end
    end
    for _, relationship in ipairs(canonicalRelationshipCandidates) do
        local key = tostring(relationship.fromSystem) .. "->" .. tostring(relationship.toSystem)
        if not existingRelationshipKeys[key] then
            systemRelationships[#systemRelationships + 1] = relationship
            existingRelationshipKeys[key] = true
        end
    end
    local runtimeSampleCollections, runtimeSampleCollectionStatuses = aiReportCollectLiveRuntimeSampleCollections(targetedCaptureExport)

    local passiveSampleTotals = {}
    local passiveSampleUnavailable = {}
    local passiveSampleTruncated = {}
    local passiveSampleExportedTotal = 0
    for _, key in ipairs(aiReportSortedKeys(runtimeSampleCollectionStatuses)) do
        local status = runtimeSampleCollectionStatuses[key]
        local exportedCount = (type(status) == "table" and tonumber(status.exportedCount)) or 0
        passiveSampleTotals[key] = exportedCount
        passiveSampleExportedTotal = passiveSampleExportedTotal + exportedCount

        if type(status) == "table" and status.available ~= true then
            passiveSampleUnavailable[#passiveSampleUnavailable + 1] = key .. ":" .. tostring(status.unavailableReason or "unavailable")
        end
        if type(status) == "table" and status.truncated == true then
            passiveSampleTruncated[#passiveSampleTruncated + 1] = key
        end
    end

    local objectCallbackCount = tonumber(observerStats.objectInteractionCallbacksFired) or 0
    local objectListenerCount = tonumber(observerStats.listenersAttached) or 0
    local objectCallbackDiagnosis = {
        observedCallbacks = objectCallbackCount,
        listenersAttached = objectListenerCount,
        status = objectCallbackCount > 0 and "object-callbacks-observed"
            or (objectListenerCount > 0 and "listeners-bound-no-object-activation-observed"
                or "no-supported-object-controls-discovered"),
        guidance = objectCallbackCount > 0
            and "Object callback evidence is available for supported controls that fired during capture."
            or (objectListenerCount > 0
                and "Listeners were attached, but no supported GuiButton/ProximityPrompt/ClickDetector/Tool activation callback fired during this session. Input callbacks and passive samples remain separate evidence."
                or "The observer did not discover supported object controls to bind; this does not prove that the game has no interactive controls."),
    }
    local attributionQuality = {
        inputCallbacksTotal = tonumber(observerStats.inputInteractionCallbacksFired) or 0,
        inputCallbacksAttributed = tonumber(observerStats.inputCallbacksAttributed) or 0,
        inputCallbacksUnattributed = tonumber(observerStats.inputCallbacksUnattributed) or 0,
        targetContextAttributed = tonumber(observerStats.inputCallbacksTargetContextAttributed) or 0,
        actionContextAttributed = tonumber(observerStats.inputCallbacksActionContextAttributed) or 0,
        attributionConflicts = tonumber(observerStats.inputCallbacksAttributionConflicts) or 0,
        targetAttributionUnavailable = tonumber(observerStats.inputCallbacksTargetAttributionUnavailable) or 0,
        objectCallbackDiagnosis = objectCallbackDiagnosis,
        interpretation = "Input-context attribution is action/tool context; target-context attribution requires a confirmed GUI target and an unambiguous existing feature vocabulary. Unattributed input is retained as evidence but not promoted to a gameplay feature.",
        evidencePolicy = "Counts measure classification evidence quality, not gameplay success, causality, or server authority.",
    }


    local runtimeObservations = {
        schemaVersion = "30.6.ai-report.runtime-observations.2",
        generatedAt = os.date("!%Y-%m-%dT%H:%M:%SZ"),
        interactionDiagnostics = aiReportBuildPrivacySafeInteractionDiagnostics(pendingManifest.interactionDiagnostics),
        automationDiagnostics = pendingManifest.automationDiagnostics,
        diagnosticCoverage = pendingManifest.diagnostics,
        interactionCaptureSummary = interactionHistoryDiagnosis,
        interactionFeatureSummary = decoded.interactionFeatureCounts,
        interactionTransactionCount = decoded.interactionTransactionCount,
        explicitRelationshipCandidates = decoded.explicitSystemRelationships,
        canonicalRelationshipCandidates = canonicalRelationshipCandidates,
        canonicalRelationshipDiagnostics = canonicalRelationshipDiagnostics,
        attributionQuality = attributionQuality,
        observerLifecycleState = observerLifecycleState,
        liveObserverSnapshot = {
            capturedAt = liveObserverSnapshot.capturedAt,
            callbacksFired = liveObserverSnapshot.callbacksFired,
            inputInteractionCallbacksFired = liveObserverSnapshot.inputInteractionCallbacksFired,
            objectInteractionCallbacksFired = liveObserverSnapshot.objectInteractionCallbacksFired,
            movementEventsObserved = liveObserverSnapshot.movementEventsObserved,
            stateSnapshotCalls = liveObserverSnapshot.stateSnapshotCalls,
            inputBindingReady = liveObserverSnapshot.inputBindingReady,
            sweepCompleted = liveObserverSnapshot.sweepCompleted,
            interactionEventCount = liveObserverSnapshot.interactionEventCount,
            interactionHistoryCount = liveObserverSnapshot.interactionHistoryCount,
        },
        observationFreshness = {
            scanSnapshotInteractionHistoryItems = historyItemCount,
            liveObserverInteractionHistoryItems = liveHistoryTotal,
            scanSnapshotReportedInteractionEvents = reportedInteractionEvents,
            liveObserverInteractionEvents = liveInteractionEvents,
            scanSnapshotReportedCallbacksFired = reportedCallbacksFired,
            liveObserverCallbacksFired = liveCallbacksFired,
            snapshotStaleAtExport = snapshotStaleAtExport,
        },
        interactionHistoryLiveSupplement = interactionHistoryLiveSupplement,
        canonicalRuntimeInteractionSummary = mergedRuntimeHistoryStats,
        passiveRuntimeSampleSummary = {
            exportedTotal = passiveSampleExportedTotal,
            collectionTotals = passiveSampleTotals,
            unavailableCollections = passiveSampleUnavailable,
            truncatedCollections = passiveSampleTruncated,
            activeTargetedCapture = type(targetedCaptureExport) == "table" and targetedCaptureExport.active == true,
        },
        passiveRuntimeSampleCollectionStatus = runtimeSampleCollectionStatuses,
        relationshipEvidencePolicy = {
            correlationEvidenceOnly = true,
            causalityVerified = false,
            serverAuthorityVerified = false,
            note = "Shared transaction evidence indicates correlation windows only; causation requires controlled follow-up validation.",
        },
        interactionHistoryChunkReferences = decoded.interactionHistoryChunks,
        interactionDiagnosticsChunkReferences = decoded.interactionDiagnosticsChunks,
        note = "Scan-snapshot interaction history and diagnostics chunks are preserved in RawEvidence numbered parts; retained export-time runtime records are preserved in RawEvidence/runtime-observations-canonical.json.",
    }

    local readinessSummary = {
        discovered = 0,
        observed = 0,
        observedStateChange = 0,
        tested = 0,
        implemented = 0,
    }
    for _, system in ipairs(systems) do
        local readiness = type(system.readinessRecord) == "table" and system.readinessRecord or {}
        if readiness.discovered == true then readinessSummary.discovered = readinessSummary.discovered + 1 end
        if readiness.observed == true then readinessSummary.observed = readinessSummary.observed + 1 end
        if readiness.observedStateChange == true then
            readinessSummary.observedStateChange = readinessSummary.observedStateChange + 1
        end
        if readiness.tested == true then readinessSummary.tested = readinessSummary.tested + 1 end
        if readiness.implemented == true then readinessSummary.implemented = readinessSummary.implemented + 1 end
    end

    local capabilityAssessment = {
        schemaVersion = "30.6.ai-report.capability-assessment.1",
        generatedAt = os.date("!%Y-%m-%dT%H:%M:%SZ"),
        readinessSummary = readinessSummary,
        systems = systems,
        relationships = systemRelationships,
        featureSnapshotDelta = pendingManifest.featureSnapshotDelta,
        confidencePolicy = {
            observedClientStateChange = "Client-visible interaction with observed client-state deltas.",
            observedClientInteraction = "Client-visible interaction observed, without server-authority proof.",
            candidateInferredFromStaticEvidence = "Derived from names, hierarchy, or static client-visible candidates only.",
            candidateWeakStaticNameMatch = "Weak static name-only match; requires stronger runtime or structural evidence.",
            candidateMultiSignalStaticMatch = "Static candidate supported by multiple independent client-visible signals.",
            notObserved = "No qualifying evidence in this inspection snapshot.",
        },
    }

    local knownLimitations = {}
    if type(pendingManifest.diagnostics) == "table" and type(pendingManifest.diagnostics.knownLimitations) == "table" then
        for _, item in ipairs(pendingManifest.diagnostics.knownLimitations) do
            if type(item) == "string" and item ~= "" then
                knownLimitations[#knownLimitations + 1] = item
            end
        end
    end
    if type(pendingManifest.automationDiagnostics) == "table"
        and type(pendingManifest.automationDiagnostics.limitations) == "table" then
        for _, item in ipairs(pendingManifest.automationDiagnostics.limitations) do
            if type(item) == "string" and item ~= "" then
                knownLimitations[#knownLimitations + 1] = item
            end
        end
    end


    local observedFacts = {}
    local inferredHypotheses = {}
    for _, system in ipairs(systems) do
        local systemId = tostring(system.systemId or "unknown-system")
        local confidenceClass = tostring(system.confidenceClass or "not-classified")
        if system.observedStateChange == true then
            observedFacts[#observedFacts + 1] = {
                systemId = systemId,
                observationClass = "observed-client-state-change",
                confidenceClass = confidenceClass,
                sourceFiles = {"GameplaySystems.json", "CapabilityAssessment.json", "RuntimeObservations.json"},
            }
        elseif system.observed == true then
            observedFacts[#observedFacts + 1] = {
                systemId = systemId,
                observationClass = "observed-client-interaction",
                confidenceClass = confidenceClass,
                sourceFiles = {"GameplaySystems.json", "CapabilityAssessment.json", "RuntimeObservations.json"},
            }
        else
            inferredHypotheses[#inferredHypotheses + 1] = {
                systemId = systemId,
                hypothesisClass = "inferred-from-static-or-partial-client-evidence",
                confidenceClass = confidenceClass,
                sourceFiles = {"GameplaySystems.json", "ObjectInventory.json"},
            }
        end
    end

    local missingInformation = {}
    for _, limitation in ipairs(knownLimitations) do
        missingInformation[#missingInformation + 1] = {
            class = "known-limitation",
            detail = limitation,
            blocking = true,
        }
    end
    if snapshotStaleAtExport then
        missingInformation[#missingInformation + 1] = {
            class = "snapshot-freshness",
            detail = "Export used stale snapshot counters relative to live observer state.",
            blocking = true,
        }
    end
    if #passiveSampleUnavailable > 0 then
        missingInformation[#missingInformation + 1] = {
            class = "runtime-sample-unavailable",
            detail = "One or more passive runtime sample collections were unavailable.",
            blocking = false,
        }
    end
    if #passiveSampleTruncated > 0 then
        missingInformation[#missingInformation + 1] = {
            class = "runtime-sample-truncated",
            detail = "One or more passive runtime sample collections were truncated.",
            blocking = false,
        }
    end

    local evidenceNavigation = {
        schemaVersion = "30.6.ai-report.evidence-navigation.1",
        generatedAt = os.date("!%Y-%m-%dT%H:%M:%SZ"),
        identity = {
            placeId = pendingManifest.placeId,
            scanId = pendingManifest.scanId,
        },
        fileReferences = {
            overview = "GameOverview.md",
            instructions = "AI_Instructions.md",
            systems = "GameplaySystems.json",
            capability = "CapabilityAssessment.json",
            runtime = "RuntimeObservations.json",
            canonicalRuntime = "RawEvidence/runtime-observations-canonical.json",
            inventory = "ObjectInventory.json",
            limitations = "InspectionLimitations.md",
            manifest = "ReportManifest.json",
            rawPartsPattern = "RawEvidence/part-*.json",
        },
        observedFacts = observedFacts,
        inferredHypotheses = inferredHypotheses,
        missingInformation = missingInformation,
        confidenceSummary = {
            observedStateChangeSystems = readinessSummary.observedStateChange,
            observedInteractionSystems = readinessSummary.observed,
            inferredOnlySystems = math.max(0, #systems - readinessSummary.observed),
            canonicalRuntimeRecords = mergedRuntimeHistoryStats.mergedCount,
            causalVerification = false,
            serverAuthorityVerified = false,
            gameplayVerified = false,
            runtimeVerified = false,
        },
        distinctionPolicy = {
            observedFactsDefinition = "Observed facts require explicit client-visible runtime interaction evidence.",
            inferredHypothesesDefinition = "Inferred hypotheses are non-authoritative deductions from partial/static client-visible evidence.",
            evidenceOnly = true,
        },
        provenance = {
            sourceMode = "local-multipart",
            completeRawObjectEvidence = "RawEvidence/part-*.json",
            canonicalRuntimeEvidence = "RawEvidence/runtime-observations-canonical.json",
        },
    }

    local instructionsMd = table.concat({
        "# Lycoles AI Report Instructions",
        "",
        "This package contains Roblox client-visible inspection evidence for manual external AI analysis.",
        "",
        "## Evidence interpretation rules",
        "- Treat `observed` evidence as client-observed signals only; it does not prove server authority.",
        "- Treat `candidate` or inferred classifications as hypotheses requiring verification.",
        "- Do not invent remotes, payload formats, or server-side logic not present in evidence.",
        "- Distinguish static hierarchy evidence from runtime outcome evidence.",
        "",
        "## Package structure",
        "- `GameOverview.md`: prioritised summary with references into supporting files.",
        "- `GameplaySystems.json`: system-level evidence and readiness records.",
        "- `ObjectInventory.json`: compact AI-first inventory index with representative samples and raw-evidence references.",
        "- `RuntimeObservations.json`: runtime observation summaries, capture diagnostics, and chunk references.",
        "- `RawEvidence/runtime-observations-canonical.json`: export-time canonical runtime record set (merged interaction history + passive sample collections + availability disclosures).",
        "- `CapabilityAssessment.json`: confidence classifications and capability status.",
        "- `EvidenceNavigation.json`: cross-file evidence map, observed-vs-inferred distinctions, and missing-information registry.",
        "- `InspectionLimitations.md`: explicit evidence limits and unsupported assumptions.",
        "- `ReportManifest.json`: package metadata, completeness markers, and file index.",
        "- `RawEvidence/`: original numbered multipart inspection payloads and manifest snapshot.",
        "",
        "## Unavailable information",
        "- Server-side implementation internals and authoritative server outcomes are unavailable.",
        "- Script source extraction and unrestricted remote invocation payload capture are unavailable.",
        "",
        "## Recommended external AI workflow",
        "1. Read `GameOverview.md`, `EvidenceNavigation.json`, and `InspectionLimitations.md` first.",
        "2. Use `GameplaySystems.json` and `CapabilityAssessment.json` for scoped feature planning.",
        "3. Validate assumptions against `ObjectInventory.json`, `RuntimeObservations.json`, and `RawEvidence/` before script drafting.",
    }, "\n")

    local systemLines = {}
    for _, system in ipairs(systems) do
        systemLines[#systemLines + 1] = "- " .. system.systemId .. ": " .. system.status
            .. " | confidenceClass=" .. system.confidenceClass
    end

    local overviewMd = table.concat({
        "# Game Overview",
        "",
        "## Identity",
        "- Game: " .. tostring(pendingManifest.gameName or "Unknown"),
        "- Place ID: " .. tostring(pendingManifest.placeId or decoded.placeId),
        "- Scan ID: " .. tostring(pendingManifest.scanId or decoded.scanId),
        "- Inspected at: " .. tostring(pendingManifest.inspectedAt or "unknown"),
        "- Snapshot completeness: " .. ((type(pendingManifest.scanStats) == "table" and pendingManifest.scanStats.complete == true) and "complete" or "partial"),
        "",
        "## Prioritised evidence summary",
        "- Multipart parts: " .. tostring(#pendingParts),
        "- Total object records: " .. tostring(#decoded.objects),
        "- Duplicate object identities detected: " .. tostring(decoded.duplicateObjectIdentities),
        "- ObjectInventory bytes (compact): " .. tostring(objectInventoryBytes),
        "- ObjectInventory bytes (legacy estimate): " .. tostring(estimatedLegacyObjectInventoryBytes),
        "- ObjectInventory reduction estimate: " .. tostring(math.floor(objectInventoryReductionRatio * 10000 + 0.5) / 100) .. "%",
        "- Observer lifecycle state at export: " .. tostring(observerLifecycleState),
        "- Runtime callbacks fired (snapshot/live): " .. tostring(reportedCallbacksFired) .. "/" .. tostring(liveCallbacksFired),
        "- Runtime interaction history chunks: " .. tostring(#decoded.interactionHistoryChunks),
        "- Runtime interaction history items (snapshot/live): " .. tostring(decoded.interactionHistoryItemCount or 0)
            .. "/" .. tostring(liveHistoryTotal),
        "- Canonical merged runtime interactions: " .. tostring(mergedRuntimeHistoryStats.mergedCount)
            .. " (scan=" .. tostring(mergedRuntimeHistoryStats.scanSnapshotInputCount)
            .. ", live=" .. tostring(mergedRuntimeHistoryStats.liveRetainedInputCount)
            .. ", shared=" .. tostring(mergedRuntimeHistoryStats.sharedCount) .. ")",
        "- Passive runtime samples exported: " .. tostring(passiveSampleExportedTotal),
        "- Passive runtime collections unavailable: " .. tostring(#passiveSampleUnavailable),
        "- Input attribution (target-context/action-context/conflicts/unavailable): "
            .. tostring(observerStats.inputCallbacksTargetContextAttributed or 0) .. "/"
            .. tostring(observerStats.inputCallbacksActionContextAttributed or 0) .. "/"
            .. tostring(observerStats.inputCallbacksAttributionConflicts or 0) .. "/"
            .. tostring(observerStats.inputCallbacksTargetAttributionUnavailable or 0),
        "- Runtime diagnostics chunks: " .. tostring(#decoded.interactionDiagnosticsChunks),
        "- Snapshot stale at export: " .. tostring(snapshotStaleAtExport),
        "- Explicit system relationship candidates: " .. tostring(#decoded.explicitSystemRelationships),
        "- Canonical relationship candidates: " .. tostring(#canonicalRelationshipCandidates),
        "- Canonical relationship zero reason: " .. tostring(canonicalRelationshipDiagnostics.zeroRelationshipReason or "n/a"),
        "",
        "## Gameplay systems (evidence-backed)",
        (#systemLines > 0 and table.concat(systemLines, "\n") or "- None were classified by this snapshot."),
        "",
        "## Evidence references",
        "- Canonical full object/runtime evidence: `RawEvidence/part-*.json`.",
        "- Compact object index and prioritisation: `ObjectInventory.json`.",
        "- Runtime observations and chunk references: `RuntimeObservations.json`.",
        "- Canonical export-time runtime records: `RawEvidence/runtime-observations-canonical.json`.",
        "- Cross-file evidence navigation and observed-vs-inferred mapping: `EvidenceNavigation.json`.",
        "- Capability and confidence status: `CapabilityAssessment.json`.",
        "- Complete transport/provenance context: `ReportManifest.json`.",
    }, "\n")

    local limitationsMd = table.concat({
        "# Inspection Limitations",
        "",
        "The following limits are explicit and must be preserved in downstream analysis:",
        aiReportMarkdownBulletList(knownLimitations, "No additional limitations were recorded in this snapshot."),
        "",
        "Additional safeguards:",
        "- Static object matches are not equivalent to verified gameplay behavior.",
        "- Client-visible values may be stale or non-authoritative.",
        "- Runtime observations may include correlated signals without causal proof.",
        "- Generated scripts from this evidence require separate runtime/gameplay verification.",
    }, "\n")

    local gameplaySystems = {
        schemaVersion = "30.6.ai-report.gameplay-systems.1",
        generatedAt = os.date("!%Y-%m-%dT%H:%M:%SZ"),
        systems = systems,
        relationships = systemRelationships,
        featureEvidence = featureEvidence,
        featureReadiness = featureReadiness,
        featureSnapshotDelta = pendingManifest.featureSnapshotDelta,
        relationshipCoverage = (#systemRelationships > 0)
            and "explicit-shared-transaction-observation"
            or "no-explicit-cross-system-relationship-evidence",
    }


    local runtimeCanonicalEvidence = {
        schemaVersion = "30.6.ai-report.runtime-canonical.1",
        generatedAt = os.date("!%Y-%m-%dT%H:%M:%SZ"),
        exportMode = "consistent-export-time-snapshot",
        observerLifecycleState = observerLifecycleState,
        scanSnapshot = {
            scanId = decoded.scanId,
            partCount = #pendingParts,
            interactionHistoryChunkCount = historyChunkCount,
            interactionHistoryItemCount = historyItemCount,
            interactionDiagnosticsChunkCount = #decoded.interactionDiagnosticsChunks,
            reportedInteractionEvents = reportedInteractionEvents,
            reportedCallbacksFired = reportedCallbacksFired,
            collectionTotals = decoded.interactionDiagnosticsCollectionTotals,
        },
        liveObserverSnapshot = {
            capturedAt = liveObserverSnapshot.capturedAt,
            interactionEventCount = liveInteractionEvents,
            interactionHistoryCount = liveHistoryTotal,
            callbacksFired = liveCallbacksFired,
            inputInteractionCallbacksFired = liveObserverSnapshot.inputInteractionCallbacksFired,
            objectInteractionCallbacksFired = liveObserverSnapshot.objectInteractionCallbacksFired,
            movementEventsObserved = liveObserverSnapshot.movementEventsObserved,
            stateSnapshotCalls = liveObserverSnapshot.stateSnapshotCalls,
            inputBindingReady = liveObserverSnapshot.inputBindingReady,
            sweepCompleted = liveObserverSnapshot.sweepCompleted,
        },
        interactionRecords = {
            merged = mergedRuntimeHistoryRecords,
            summary = mergedRuntimeHistoryStats,
            canonicalRelationshipCandidates = canonicalRelationshipCandidates,
            canonicalRelationshipDiagnostics = canonicalRelationshipDiagnostics,
            attributionQuality = attributionQuality,
            sourceSemantics = {
                fromScanSnapshot = "Record was present in canonical scan snapshot interaction chunks.",
                fromLiveObserver = "Record was retained by live observer state at export time.",
                shared = "Record appeared in both scan snapshot chunks and live observer retention.",
            },
            distinction = {
                genuineObservedInteractions = "Merged interaction records come from supported callback/input capture pathways.",
                passiveSamplesSeparated = true,
            },
        },
        passiveRuntimeSamples = {
            collections = runtimeSampleCollections,
            collectionStatus = runtimeSampleCollectionStatuses,
            collectionTotals = passiveSampleTotals,
            exportedTotal = passiveSampleExportedTotal,
            unavailableCollections = passiveSampleUnavailable,
            truncatedCollections = passiveSampleTruncated,
            targetedCaptureSnapshot = targetedCaptureExport,
            distinction = {
                passiveSampleDefinition = "Passive samples are timeline/state/spatial/context captures and are not equivalent to observed gameplay interaction callbacks.",
                genuineInteractionRecordsStoredSeparately = true,
            },
        },
        freshness = {
            snapshotStaleAtExport = snapshotStaleAtExport,
            liveHistorySupplementApplied = liveHistorySupplementApplied,
        },
        unsupportedOrUnavailable = {
            unavailableCollections = passiveSampleUnavailable,
            truncatedCollections = passiveSampleTruncated,
            note = "Unavailable or truncated collections are explicitly listed; missing data should not be inferred.",
        },
    }

    local files = {}
    files["AI_Instructions.md"] = instructionsMd
    files["GameOverview.md"] = overviewMd
    files["GameplaySystems.json"] = encodeStage("ai-report-gameplay-systems", gameplaySystems)
    files["ObjectInventory.json"] = objectInventoryJson
    files["RuntimeObservations.json"] = encodeStage("ai-report-runtime-observations", runtimeObservations)
    files["RawEvidence/runtime-observations-canonical.json"] = encodeStage("ai-report-runtime-canonical", runtimeCanonicalEvidence)
    files["CapabilityAssessment.json"] = encodeStage("ai-report-capability-assessment", capabilityAssessment)
    files["EvidenceNavigation.json"] = encodeStage("ai-report-evidence-navigation", evidenceNavigation)
    files["InspectionLimitations.md"] = limitationsMd
    files["RawEvidence/manifest.json"] = type(last) == "string" and last
        or encodeStage("ai-report-manifest-fallback", pendingManifest)
    for index, body in ipairs(pendingParts) do
        files["RawEvidence/part-" .. string.format("%04d", index) .. ".json"] = body
    end

    local fileEntries, totalBytes = aiReportFileEntries(files)
    local reportManifest = {
        schemaVersion = "30.6.ai-report-package.1",
        generatedAt = os.date("!%Y-%m-%dT%H:%M:%SZ"),
        inspectorVersion = VERSION,
        game = {
            gameName = pendingManifest.gameName,
            placeId = pendingManifest.placeId,
            scanId = pendingManifest.scanId,
            inspectedAt = pendingManifest.inspectedAt,
        },
        inspection = {
            expectedParts = #pendingParts,
            objectCount = #decoded.objects,
            duplicateObjectIdentities = decoded.duplicateObjectIdentities,
            interactionHistoryChunks = #decoded.interactionHistoryChunks,
            interactionHistoryItems = decoded.interactionHistoryItemCount or 0,
            interactionDiagnosticsChunks = #decoded.interactionDiagnosticsChunks,
            explicitSystemRelationshipCandidates = #decoded.explicitSystemRelationships,
            canonicalRelationshipCandidates = #canonicalRelationshipCandidates,
            canonicalRelationshipZeroReason = canonicalRelationshipDiagnostics.zeroRelationshipReason,
            canonicalRuntimeInteractionRecords = mergedRuntimeHistoryStats.mergedCount,
            scanSnapshotRuntimeInteractionRecords = mergedRuntimeHistoryStats.scanSnapshotInputCount,
            liveRetainedRuntimeInteractionRecords = mergedRuntimeHistoryStats.liveRetainedInputCount,
            sharedRuntimeInteractionRecords = mergedRuntimeHistoryStats.sharedCount,
            passiveRuntimeSampleExportedTotal = passiveSampleExportedTotal,
            passiveRuntimeSampleUnavailableCollections = passiveSampleUnavailable,
            passiveRuntimeSampleTruncatedCollections = passiveSampleTruncated,
            scanComplete = type(pendingManifest.scanStats) == "table" and pendingManifest.scanStats.complete == true,
            scanProfile = type(pendingManifest.scanStats) == "table" and pendingManifest.scanStats.profile or nil,
        },
        provenance = {
            reportTransport = pendingManifest.reportTransport,
            localExport = pendingManifest.localExport,
            sourceMode = "local-multipart",
            sourcePartCount = #pendingParts,
            sourceTotalPartBytes = decoded.totalPartBytes,
        },
        sizeDiagnostics = {
            objectInventoryBytes = objectInventoryBytes,
            estimatedLegacyObjectInventoryBytes = estimatedLegacyObjectInventoryBytes,
            objectInventoryByteReduction = objectInventoryByteReduction,
            objectInventoryReductionRatio = objectInventoryReductionRatio,
        },
        observationFreshness = {
            observerLifecycleState = observerLifecycleState,
            scanSnapshotInteractionHistoryItems = historyItemCount,
            liveObserverInteractionHistoryItems = liveHistoryTotal,
            scanSnapshotReportedInteractionEvents = reportedInteractionEvents,
            liveObserverInteractionEvents = liveInteractionEvents,
            scanSnapshotReportedCallbacksFired = reportedCallbacksFired,
            liveObserverCallbacksFired = liveCallbacksFired,
            snapshotStaleAtExport = snapshotStaleAtExport,
            liveHistorySupplementApplied = liveHistorySupplementApplied,
            canonicalRuntimeMergedInteractionRecords = mergedRuntimeHistoryStats.mergedCount,
            canonicalRuntimeDuplicateInputsSuppressed = mergedRuntimeHistoryStats.duplicateInputsSuppressed,
            passiveRuntimeSampleCollectionTotals = passiveSampleTotals,
        },
        summaryOmissions = {
            "The prioritised summary omits full raw object duplication and full interaction chunks.",
            "Use RawEvidence numbered parts for complete scan snapshot detail and RawEvidence/runtime-observations-canonical.json for retained export-time runtime evidence.",
        },

        files = fileEntries,
        totalBytes = totalBytes,
    }
    files["ReportManifest.json"] = encodeStage("ai-report-manifest", reportManifest)

    local summaryLine = "AI report ready: " .. tostring(#decoded.objects) .. " objects, "
        .. tostring(#pendingParts) .. " parts, " .. tostring(#systems) .. " systems"

    return {
        scanId = decoded.scanId,
        placeId = decoded.placeId,
        files = files,
        summaryLine = summaryLine,
        summaryObjectCount = #decoded.objects,
        summaryPartCount = #pendingParts,
        summarySystemCount = #systems,
        folderName = "Lycoles_AI_Report_" .. aiReportSafeComponent(decoded.placeId, "place")
            .. "_" .. aiReportSafeComponent(decoded.scanId, "scan"),
        reportManifest = reportManifest,
    }, nil
end

