function aiReportValidatePackage(package)
    if type(package) ~= "table" or type(package.files) ~= "table" then
        return false, "invalid-ai-report-package"
    end
    local required = aiReportRequiredFiles()
    for _, path in ipairs(required) do
        if type(package.files[path]) ~= "string" or package.files[path] == "" then
            return false, "missing-required-file:" .. path
        end
    end
    if type(pendingParts) ~= "table" or #pendingParts == 0 then
        return false, "no-source-parts"
    end
    for index = 1, #pendingParts do
        local partPath = "RawEvidence/part-" .. string.format("%04d", index) .. ".json"
        if type(package.files[partPath]) ~= "string" then
            return false, "missing-raw-part:" .. tostring(index)
        end
    end
    return true, nil
end

function aiReportValidateDownloadedArtifact(document, expectedParts)
    if type(document) ~= "table" then
        return false, "download-artifact-unreadable"
    end
    if type(document.files) ~= "table" then
        return false, "download-artifact-missing-files"
    end
    for _, path in ipairs(aiReportRequiredFiles()) do
        if type(document.files[path]) ~= "string" or document.files[path] == "" then
            return false, "download-artifact-missing-required-file:" .. path
        end
    end
    if type(expectedParts) == "number" and expectedParts > 0 then
        for index = 1, expectedParts do
            local partPath = "RawEvidence/part-" .. string.format("%04d", index) .. ".json"
            if type(document.files[partPath]) ~= "string" then
                return false, "download-artifact-missing-raw-part:" .. tostring(index)
            end
        end
    end
    return true, nil
end

function aiReportValidateLauncherManifest(document, expectedParts)
    if type(document) ~= "table" then
        return false, "launcher-manifest-unreadable"
    end
    if document.schemaVersion ~= "30.6.ai-report-browser-download-launcher-manifest.1" then
        return false, "launcher-manifest-schema-mismatch"
    end
    if type(document.fixedFiles) ~= "table" then
        return false, "launcher-manifest-missing-fixed-files"
    end
    for _, path in ipairs(aiReportRequiredFiles()) do
        if type(document.fixedFiles[path]) ~= "string" or document.fixedFiles[path] == "" then
            return false, "launcher-manifest-missing-required-file:" .. path
        end
    end
    if type(expectedParts) == "number" and expectedParts > 0 and document.partCount ~= expectedParts then
        return false, "launcher-manifest-part-count-mismatch"
    end
    if type(document.chunks) ~= "table" or #document.chunks <= 0 then
        return false, "launcher-manifest-missing-chunks"
    end
    for index, chunk in ipairs(document.chunks) do
        if type(chunk) ~= "table" or chunk.chunkIndex ~= index
            or type(chunk.partStart) ~= "number" or type(chunk.partEnd) ~= "number"
            or type(chunk.url) ~= "string" or chunk.url == "" then
            return false, "launcher-manifest-invalid-chunk:" .. tostring(index)
        end
    end
    return true, nil
end

function aiReportVerifyReadableArtifact(path, expectedBytes)
    if type(path) ~= "string" or path == "" then
        return false, "artifact-path-unavailable"
    end
    if type(readfile) ~= "function" then
        return false, "local-read-verification-unavailable"
    end
    if type(isfile) == "function" then
        local okFile, isPresent = pcall(isfile, path)
        if not okFile or isPresent ~= true then
            return false, "artifact-file-missing-after-write:" .. path
        end
    end
    local okRead, body = pcall(readfile, path)
    if not okRead or type(body) ~= "string" then
        return false, "artifact-file-unreadable:" .. path
    end
    if type(expectedBytes) == "number" and expectedBytes >= 0 and #body ~= expectedBytes then
        return false, "artifact-byte-mismatch:" .. path .. ":" .. tostring(#body) .. ":" .. tostring(expectedBytes)
    end
    return true, nil
end

function aiReportLocalExportCapabilities()
    return {
        writefile = type(writefile) == "function",
        makefolder = type(makefolder) == "function",
        readfile = type(readfile) == "function",
        isfile = type(isfile) == "function",
        isfolder = type(isfolder) == "function",
    }
end

function aiReportDescribeLocalExportCapabilities(capabilities)
    local cap = type(capabilities) == "table" and capabilities or aiReportLocalExportCapabilities()
    return table.concat({
        "writefile=" .. tostring(cap.writefile == true),
        "makefolder=" .. tostring(cap.makefolder == true),
        "readfile=" .. tostring(cap.readfile == true),
        "isfile=" .. tostring(cap.isfile == true),
        "isfolder=" .. tostring(cap.isfolder == true),
    }, ",")
end

function aiReportLooksLikeExistsError(message)
    local lower = tostring(message or ""):lower()
    return lower:find("exist", 1, true) ~= nil
        or lower:find("already", 1, true) ~= nil
        or lower:find("eexist", 1, true) ~= nil
end

function aiReportCreateExportRootFolder(baseRoot)
    local attempt = 0
    while attempt <= 5 do
        local candidate = baseRoot
        if attempt > 0 then
            candidate = baseRoot .. "_" .. os.date("!%Y%m%dT%H%M%SZ") .. "_" .. tostring(attempt)
        end

        local rootExists = false
        if type(isfolder) == "function" then
            local okExists, exists = pcall(isfolder, candidate)
            rootExists = okExists and exists == true
        end

        if rootExists then
            attempt = attempt + 1
        else
            local okMake, makeErr = pcall(makefolder, candidate)
            if okMake then
                return candidate, nil
            end

            local makeErrText = tostring(makeErr or "unknown")
            if type(isfolder) == "function" then
                local okAfter, existsAfter = pcall(isfolder, candidate)
                if okAfter and existsAfter == true then
                    attempt = attempt + 1
                else
                    return nil, "failed-to-create-root-folder:" .. makeErrText
                end
            elseif aiReportLooksLikeExistsError(makeErrText) then
                attempt = attempt + 1
            else
                return nil, "failed-to-create-root-folder:" .. makeErrText
            end
        end
    end

    return nil, "failed-to-create-root-folder:folder-name-collision"
end

function aiReportEnsureFolder(path, errorPrefix)
    local okMake, makeErr = pcall(makefolder, path)
    if okMake then
        return true, nil
    end

    local makeErrText = tostring(makeErr or "unknown")
    if type(isfolder) == "function" then
        local okExists, exists = pcall(isfolder, path)
        if okExists and exists == true then
            return true, nil
        end
    elseif aiReportLooksLikeExistsError(makeErrText) then
        return true, nil
    end

    return false, tostring(errorPrefix or "failed-to-create-folder") .. ":" .. makeErrText
end

function aiReportWriteDirectory(package)
    if type(writefile) ~= "function" or type(makefolder) ~= "function" then
        return nil, "local-directory-export-unavailable"
    end

    local root, rootErr = aiReportCreateExportRootFolder(package.folderName)
    if type(root) ~= "string" or root == "" then
        return nil, rootErr or "failed-to-create-root-folder"
    end

    local okRaw, rawErr = aiReportEnsureFolder(root .. "/RawEvidence", "failed-to-create-raw-folder")
    if not okRaw then
        return nil, rawErr
    end

    local totalBytes = 0
    local fileCount = 0
    local keys = aiReportSortedKeys(package.files)
    local writtenFiles = {}
    for _, relPath in ipairs(keys) do
        local body = package.files[relPath]
        local fullPath = root .. "/" .. relPath
        local okWrite, writeErr = pcall(writefile, fullPath, body)
        if not okWrite then
            return nil, "failed-to-write:" .. relPath .. ":" .. tostring(writeErr)
        end
        writtenFiles[#writtenFiles + 1] = {
            path = fullPath,
            bytes = #body,
        }
        totalBytes = totalBytes + #body
        fileCount = fileCount + 1
    end

    if type(isfolder) == "function" then
        local okFolder, folderPresent = pcall(isfolder, root)
        if not okFolder or folderPresent ~= true then
            return nil, "artifact-folder-missing-after-write:" .. root
        end
    end

    for _, item in ipairs(writtenFiles) do
        local okVerify, verifyErr = aiReportVerifyReadableArtifact(item.path, item.bytes)
        if not okVerify then
            return nil, "post-write-verification-failed:" .. tostring(verifyErr)
        end
    end

    return {
        mode = "direct-local-directory",
        path = root,
        localDirectory = root,
        manifestPath = root .. "/ReportManifest.json",
        bytes = totalBytes,
        fileCount = fileCount,
        detail = "Saved folder " .. root .. " (" .. tostring(fileCount) .. " files, " .. tostring(totalBytes)
            .. " bytes); readability verified",
    }, nil
end

function aiReportWriteSingleFile(package)
    if type(writefile) ~= "function" then
        return nil, "local-file-export-unavailable"
    end
    local payload = {
        schemaVersion = "30.6.ai-report-single-file.1",
        generatedAt = os.date("!%Y-%m-%dT%H:%M:%SZ"),
        game = package.reportManifest and package.reportManifest.game or nil,
        manifest = package.reportManifest,
        files = package.files,
        note = "Single-file fallback export because folder writes are unavailable in this executor.",
    }
    local body = encodeStage("ai-report-single-file", payload)
    local filename = package.folderName .. ".json"
    local okWrite, writeErr = pcall(writefile, filename, body)
    if not okWrite then
        return nil, "failed-to-write-single-file:" .. tostring(writeErr)
    end
    local okVerify, verifyErr = aiReportVerifyReadableArtifact(filename, #body)
    if not okVerify then
        return nil, "post-write-verification-failed:" .. tostring(verifyErr)
    end
    return {
        mode = "direct-single-file",
        path = filename,
        localFile = filename,
        bytes = #body,
        fileCount = 1,
        detail = "Saved " .. filename .. " (" .. tostring(#body) .. " bytes); readability verified",
    }, nil
end

function aiReportCreateDownloadLink(scanId, expectedParts)
    local links, linkErr = aiReportDeriveReceiverLinks(scanId)
    if not links then
        return nil, linkErr
    end
    if uploadState.expectedParts <= 0 or uploadState.acknowledgedParts ~= uploadState.expectedParts then
        return nil, "receiver-upload-not-fully-acknowledged"
    end

    local requestFn = (syn and syn.request) or http_request or request
    if type(requestFn) ~= "function" then
        return nil, "http-request-unavailable-for-link-validation"
    end

    local okMetadata, metadataResponse = pcall(requestFn, {
        Url = links.metadataUrl,
        Method = "GET",
        Headers = { ["Content-Type"] = "application/json" },
    })
    local metadataStatus = okMetadata and metadataResponse and tonumber(metadataResponse.StatusCode) or nil
    if metadataStatus ~= 200 then
        return nil, "receiver-metadata-unavailable-http-" .. tostring(metadataStatus or "request-error")
    end

    local function decodeBodyOrError(response, decodeErrorPrefix)
        if type(response.Body) ~= "string" or response.Body == "" then
            return nil, decodeErrorPrefix .. "-empty-body"
        end
        local okDecode, decoded = pcall(function()
            return HttpService:JSONDecode(response.Body)
        end)
        if not okDecode or type(decoded) ~= "table" then
            return nil, decodeErrorPrefix .. "-invalid-json"
        end
        return decoded, nil
    end

    local launcherUrl = links.downloadUrl .. "?launcher=1"
    local okLauncher, launcherResponse = pcall(requestFn, {
        Url = launcherUrl,
        Method = "GET",
        Headers = { ["Content-Type"] = "application/json" },
    })
    local launcherStatus = okLauncher and launcherResponse and tonumber(launcherResponse.StatusCode) or nil

    if launcherStatus == 200 then
        local launcherDoc, launcherDecodeErr = decodeBodyOrError(launcherResponse, "receiver-launcher")
        if not launcherDoc then
            return nil, launcherDecodeErr
        end
        if launcherDoc.schemaVersion == "30.6.ai-report-browser-download-launcher.1"
            and type(launcherDoc.manifestUrl) == "string" and launcherDoc.manifestUrl ~= ""
            and type(launcherDoc.launcherUrl) == "string" and launcherDoc.launcherUrl ~= "" then
            local okManifest, manifestResponse = pcall(requestFn, {
                Url = launcherDoc.manifestUrl,
                Method = "GET",
                Headers = { ["Content-Type"] = "application/json" },
            })
            local manifestStatus = okManifest and manifestResponse and tonumber(manifestResponse.StatusCode) or nil
            if manifestStatus ~= 200 then
                return nil, "receiver-launcher-manifest-unavailable-http-" .. tostring(manifestStatus or "request-error")
            end
            local manifestDoc, manifestDecodeErr = decodeBodyOrError(manifestResponse, "receiver-launcher-manifest")
            if not manifestDoc then
                return nil, manifestDecodeErr
            end
            local validManifest, manifestError = aiReportValidateLauncherManifest(manifestDoc, expectedParts)
            if not validManifest then
                return nil, "receiver-launcher-manifest-invalid:" .. tostring(manifestError)
            end
            return {
                mode = "secure-browser-download-launcher",
                path = launcherDoc.launcherUrl,
                bytes = #launcherResponse.Body,
                fileCount = (type(manifestDoc.fixedFiles) == "table" and #aiReportRequiredFiles() or 0)
                    + (type(manifestDoc.partCount) == "number" and manifestDoc.partCount or 0),
                downloadUrl = launcherDoc.launcherUrl,
                integrityUrl = links.integrityUrl,
                manifestUrl = launcherDoc.manifestUrl,
                firstPartUrl = links.firstPartUrl,
                detail = "Browser launcher URL ready: " .. launcherDoc.launcherUrl,
            }, nil
        end
    end

    local okDownload, response = pcall(requestFn, {
        Url = links.downloadUrl,
        Method = "GET",
        Headers = { ["Content-Type"] = "application/json" },
    })
    local statusCode = okDownload and response and tonumber(response.StatusCode) or nil
    if statusCode ~= 200 then
        return nil, "receiver-download-unavailable-http-" .. tostring(statusCode or "request-error")
    end

    local artifact, decodeErr = decodeBodyOrError(response, "receiver-download")
    if not artifact then
        return nil, decodeErr
    end

    if artifact.schemaVersion == "30.6.ai-report-browser-download-launcher.1"
        and type(artifact.manifestUrl) == "string" and artifact.manifestUrl ~= ""
        and type(artifact.launcherUrl) == "string" and artifact.launcherUrl ~= "" then
        local okManifest, manifestResponse = pcall(requestFn, {
            Url = artifact.manifestUrl,
            Method = "GET",
            Headers = { ["Content-Type"] = "application/json" },
        })
        local manifestStatus = okManifest and manifestResponse and tonumber(manifestResponse.StatusCode) or nil
        if manifestStatus ~= 200 then
            return nil, "receiver-launcher-manifest-unavailable-http-" .. tostring(manifestStatus or "request-error")
        end
        local manifestDoc, manifestDecodeErr = decodeBodyOrError(manifestResponse, "receiver-launcher-manifest")
        if not manifestDoc then
            return nil, manifestDecodeErr
        end
        local validManifest, manifestError = aiReportValidateLauncherManifest(manifestDoc, expectedParts)
        if not validManifest then
            return nil, "receiver-launcher-manifest-invalid:" .. tostring(manifestError)
        end
        return {
            mode = "secure-browser-download-launcher",
            path = artifact.launcherUrl,
            bytes = #response.Body,
            fileCount = (type(manifestDoc.fixedFiles) == "table" and #aiReportRequiredFiles() or 0)
                + (type(manifestDoc.partCount) == "number" and manifestDoc.partCount or 0),
            downloadUrl = artifact.launcherUrl,
            integrityUrl = links.integrityUrl,
            manifestUrl = artifact.manifestUrl,
            firstPartUrl = links.firstPartUrl,
            detail = "Browser launcher URL ready: " .. artifact.launcherUrl,
        }, nil
    end

    local validArtifact, artifactError = aiReportValidateDownloadedArtifact(artifact, expectedParts)
    if not validArtifact then
        return nil, "receiver-download-incomplete:" .. tostring(artifactError)
    end

    local fileCount = 0
    if type(artifact.files) == "table" then
        for _, _ in pairs(artifact.files) do
            fileCount = fileCount + 1
        end
    end

    return {
        mode = "secure-browser-download",
        path = links.downloadUrl,
        bytes = #response.Body,
        fileCount = fileCount,
        downloadUrl = links.downloadUrl,
        integrityUrl = links.integrityUrl,
        manifestUrl = links.manifestUrl,
        firstPartUrl = links.firstPartUrl,
        detail = "Browser download URL ready: " .. links.downloadUrl,
    }, nil
end

function aiReportClipboardFallback(package)
    if type(setclipboard) ~= "function" then
        return nil, "clipboard-unavailable"
    end
    local payload = {
        schemaVersion = "30.6.ai-report-clipboard.1",
        generatedAt = os.date("!%Y-%m-%dT%H:%M:%SZ"),
        game = package.reportManifest and package.reportManifest.game or nil,
        summary = {
            summaryLine = package.summaryLine,
            objectCount = package.summaryObjectCount,
            partCount = package.summaryPartCount,
            systemCount = package.summarySystemCount,
        },
        omittedEvidence = {
            "RawEvidence numbered parts omitted from clipboard fallback.",
            "Use local file export or receiver links for complete multipart evidence.",
        },
        references = {
            requiredFiles = {
                "AI_Instructions.md",
                "GameOverview.md",
                "GameplaySystems.json",
                "ObjectInventory.json",
                "RuntimeObservations.json",
                "CapabilityAssessment.json",
                "InspectionLimitations.md",
                "ReportManifest.json",
                "RawEvidence/part-*.json",
            },
        },
    }
    local body = encodeStage("ai-report-clipboard", payload)
    local okClipboard = pcall(setclipboard, body)
    if not okClipboard then
        return nil, "clipboard-write-failed"
    end
    return {
        mode = "clipboard-fallback",
        path = "clipboard",
        bytes = #body,
        fileCount = 1,
        detail = "Copied compact AI report payload to clipboard (raw multipart evidence omitted).",
    }, nil
end

exportAiReportPackage = function()
    if aiReportExportState.inProgress then
        status.Text = "AI report export already in progress"
        return
    end

    local ready, readyError = validateInspectionForAiReportExport()
    if not ready then
        status.Text = readyError
        refreshAiReportControls()
        return
    end

    aiReportExportState.inProgress = true
    aiReportExportState.lastError = nil
    aiReportExportState.lastStage = "starting"
    aiReportExportState.lastDiagnostic = nil
    aiReportExportState.lastDownloadUrl = nil
    refreshAiReportControls()

    task.spawn(function()
        local function failExport(stage, code, detail, partialDelivery)
            aiReportExportState.inProgress = false
            aiReportExportState.lastStage = stage
            aiReportExportState.lastError = code
            aiReportExportState.lastDiagnostic = detail
            status.Text = "Export failed [" .. tostring(stage) .. "]: " .. tostring(code)
            aiReportExportState.lastDeliveryMode = nil
            aiReportExportState.lastArtifactPath = nil
            aiReportExportState.lastArtifactBytes = 0
            aiReportExportState.lastDownloadUrl = nil
            local lines = {
                "AI report export failed.",
                "- Stage: " .. tostring(stage),
                "- Code: " .. tostring(code),
                "- Detail: " .. tostring(detail or "n/a"),
                "- Snapshot retained: yes (retry does not require reinspection).",
            }
            if type(partialDelivery) == "table" then
                aiReportExportState.lastDeliveryMode = partialDelivery.mode
                aiReportExportState.lastArtifactPath = partialDelivery.path
                aiReportExportState.lastArtifactBytes = partialDelivery.bytes or 0
                aiReportExportState.lastDownloadUrl = nil
                lines[#lines + 1] = "- Partial payload only: " .. tostring(partialDelivery.mode)
                lines[#lines + 1] = "- Partial location: " .. tostring(partialDelivery.path)
                lines[#lines + 1] = "- Partial detail: " .. tostring(partialDelivery.detail or "n/a")
                lines[#lines + 1] = "- Complete AI report delivery remains unavailable."
            end
            setOutputText( table.concat(lines, "\n"))
            refreshAiReportControls()
        end

        local runtimeFreshnessSignature = aiReportRuntimeFreshnessSignature()
        local packageSignature = tostring(pendingManifest and pendingManifest.scanId or "")
            .. ":" .. tostring(type(pendingParts) == "table" and #pendingParts or 0)
            .. ":" .. tostring(runtimeFreshnessSignature)
        local package = nil

        status.Text = "Preparing report [build]..."
        if aiReportExportState.cachedPackageSignature == packageSignature
            and type(aiReportExportState.cachedPackage) == "table" then
            package = aiReportExportState.cachedPackage
        else
            local buildError = nil
            package, buildError = aiReportBuildPackage()
            if not package then
                failExport("build", buildError or "package-build-failed", "Unable to prepare consolidated AI report package")
                return
            end
        end

        status.Text = "Consolidating evidence [build]..."
        task.wait()

        status.Text = "Validating report [validate]..."
        local valid, validationError = aiReportValidatePackage(package)
        if not valid then
            failExport("validate", validationError or "package-validation-failed", "Consolidated package did not satisfy required file contract")
            return
        end

        aiReportExportState.cachedPackage = package
        aiReportExportState.cachedPackageSignature = packageSignature

        local delivery = nil
        local deliveryError = nil
        local localDeliveryError = nil
        local receiverDeliveryError = nil
        local localCapabilities = aiReportLocalExportCapabilities()

        status.Text = "Saving report [delivery-local]..."
        if localCapabilities.writefile and localCapabilities.makefolder then
            delivery, localDeliveryError = aiReportWriteDirectory(package)
            if not delivery then
                local singleDelivery, singleError = aiReportWriteSingleFile(package)
                if singleDelivery then
                    singleDelivery.detail = tostring(singleDelivery.detail or "saved")
                        .. " (directory export failed first: " .. tostring(localDeliveryError) .. ")"
                    delivery = singleDelivery
                    localDeliveryError = nil
                else
                    localDeliveryError = "directory-export-failed:"
                        .. tostring(localDeliveryError)
                        .. ";single-file-export-failed:"
                        .. tostring(singleError)
                end
            end
        elseif localCapabilities.writefile then
            delivery, localDeliveryError = aiReportWriteSingleFile(package)
        else
            localDeliveryError = "local-file-export-unavailable"
        end

        deliveryError = localDeliveryError

        if not delivery then
            status.Text = "Preparing browser download [delivery-browser]..."
            delivery, receiverDeliveryError = aiReportCreateDownloadLink(package.scanId, package.summaryPartCount)
            deliveryError = receiverDeliveryError
        end

        if not delivery then
            local combinedError = receiverDeliveryError or localDeliveryError or "no-delivery-method-available"
            if localDeliveryError and receiverDeliveryError then
                combinedError = "local-export-failed:" .. tostring(localDeliveryError)
                    .. ";receiver-export-failed:" .. tostring(receiverDeliveryError)
            end

            status.Text = "Creating partial clipboard diagnostics..."
            local partialDelivery, partialError = aiReportClipboardFallback(package)
            if partialDelivery then
                failExport("delivery", "complete-delivery-unavailable", combinedError or partialError,
                    partialDelivery)
            else
                failExport("delivery", combinedError or partialError or "no-delivery-method-available",
                    "No complete artifact delivery path succeeded. local-capabilities="
                        .. aiReportDescribeLocalExportCapabilities(localCapabilities))
            end
            return
        end

        aiReportExportState.inProgress = false
        aiReportExportState.lastDeliveryMode = delivery.mode
        aiReportExportState.lastArtifactPath = delivery.path
        aiReportExportState.lastArtifactBytes = delivery.bytes or 0
        aiReportExportState.lastDownloadUrl = delivery.downloadUrl
        aiReportExportState.lastError = nil
        aiReportExportState.lastStage = "complete"
        aiReportExportState.lastDiagnostic = "delivery-ok:" .. tostring(delivery.mode)

        local completion = "Export completed [" .. tostring(delivery.mode) .. "]"
        if delivery.mode == "direct-local-directory" or delivery.mode == "direct-single-file" then
            completion = completion .. ": " .. tostring(delivery.path)
                .. " (" .. tostring(delivery.bytes or 0) .. " bytes)"
        elseif delivery.mode == "secure-browser-download" then
            completion = completion .. ": " .. tostring(delivery.downloadUrl)
        else
            completion = completion .. ": " .. tostring(delivery.path)
        end
        status.Text = completion

        setOutputText(table.concat({
            "AI Report Export",
            "- Stage: complete",
            "- Summary: " .. tostring(package.summaryLine),
            "- Delivery: " .. tostring(delivery.mode),
            "- Location/URL: " .. tostring(delivery.path),
            (delivery.localDirectory and ("- Local directory: " .. tostring(delivery.localDirectory))
                or "- Local directory: n/a"),
            (delivery.manifestPath and ("- Local manifest: " .. tostring(delivery.manifestPath))
                or "- Local manifest: n/a"),
            (delivery.localFile and ("- Local file: " .. tostring(delivery.localFile))
                or "- Local file: n/a"),
            "- Bytes: " .. tostring(delivery.bytes or 0),
            "- File count: " .. tostring(delivery.fileCount or 0),
            "- Local FS capabilities: " .. aiReportDescribeLocalExportCapabilities(localCapabilities),
            (delivery.integrityUrl and ("- Integrity URL: " .. tostring(delivery.integrityUrl)) or "- Integrity URL: n/a"),
            (delivery.manifestUrl and ("- Receiver manifest URL: " .. tostring(delivery.manifestUrl)) or "- Receiver manifest URL: n/a"),
            "- Detail: " .. tostring(delivery.detail or "completed"),
        }, "\n"))

        refreshGeneratedHandoff("AI report export completed")
        refreshAiReportControls()
    end)
end

do
    local buildFeatureEvidenceFn = EVIDENCE_HELPERS and EVIDENCE_HELPERS.buildFeatureEvidence or nil
    local buildReadinessFn = EVIDENCE_HELPERS and EVIDENCE_HELPERS.buildReadiness or nil
    local debugApi = {
        buildPackage = aiReportBuildPackage,
        validatePackage = aiReportValidatePackage,
        validateDownloadedArtifact = aiReportValidateDownloadedArtifact,
        deriveReceiverLinks = aiReportDeriveReceiverLinks,
        createDownloadLink = aiReportCreateDownloadLink,
        buildFeatureEvidence = buildFeatureEvidenceFn,
        buildReadiness = buildReadinessFn,
        buildSystems = aiReportBuildSystems,
        computeClassificationMetrics = aiReportComputeClassificationMetrics,
        estimateLegacyObjectInventoryBytes = aiReportEstimateLegacyObjectInventoryBytes,
        buildObjectInventory = aiReportBuildObjectInventory,
        collectLiveObserverSnapshot = aiReportCollectLiveObserverSnapshot,
        runtimeFreshnessSignature = aiReportRuntimeFreshnessSignature,
        inferInputFeatureFromTargetMetadata = aiReportInferInputFeatureFromTargetMetadata,
        buildCanonicalRelationshipCandidates = aiReportBuildCanonicalRelationshipCandidates,
        buildPrivacySafeInteractionDiagnostics = aiReportBuildPrivacySafeInteractionDiagnostics,
    }
    pcall(function()
        LycolesAiReportDebug = debugApi
    end)
    if type(_G) == "table" then
        pcall(function()
            _G.LycolesAiReportDebug = debugApi
        end)
    end
end
end

produceScript.MouseButton1Click:Connect(function()
    local request = trim(featureRequestInput.Text:gsub("[%c]+", " "))
    if request == "" then
        generatedStatus.Text = "Enter a client-visible capability request first."
        return
    end
    if #request > 240 then
        generatedStatus.Text = "Request is too long; use 240 bytes or fewer."
        return
    end
    featureRequestInput.Text = request
    if activeScanProfileId ~= "full" then
        applyScanProfile("full")
        status.Text = "Feature request capture switched to FULL scan for complete evidence"
    end
    if inspect("feature-request", request) then
        generatedStatus.Text = "Capturing a complete evidence package for offline generation.\n\nNo gameplay implementation or outcome is verified in-game."
    else
        generatedStatus.Text = "Evidence capture not started:\n" .. status.Text
    end
end)

scan.MouseButton1Click:Connect(function()
    pushRuntimeStage("button-clicked", uploadState.inspectionActive and "stop-scan" or "start-scan")
    if uploadState.inspectionActive then
        stopInspectionSession("operator-stopped")
    else
        startInspectionSession()
    end
end)

copy.MouseButton1Click:Connect(function()
    if not pendingManifest or not pendingManifest.scanId then
        status.Text = "Scan not finished"
        return
    end

    if type(setclipboard) ~= "function" then
        status.Text = "Clipboard unavailable"
        return
    end

    local ok,payload=pcall(function()
        local exportData=WORKFLOW_HELPERS.buildLiveObservationExport()
        return encodeStage("live-observation-export",exportData)
    end)
    if not ok then
        status.Text = "Live observation export failed (not full AI report package)"
        return
    end
    local copied=pcall(setclipboard,payload)
    if copied then
        status.Text = "Copied live observation JSON (partial diagnostics only)"
        setOutputText(table.concat({
            "Live observation JSON copied.",
            "- This payload is not a complete AI report package.",
            "- Use DOWNLOAD AI REPORT for complete artifact delivery.",
        }, "\n"))
    else
        status.Text = "Copy failed"
    end
end)



downloadAiReport.MouseButton1Click:Connect(function()
    exportAiReportPackage()
end)

copyAiReportLink.MouseButton1Click:Connect(function()
    if type(aiReportExportState.lastDownloadUrl) ~= "string" or aiReportExportState.lastDownloadUrl == "" then
        status.Text = "No report download link is available yet"
        return
    end
    if type(setclipboard) ~= "function" then
        status.Text = "Clipboard unavailable"
        return
    end
    local okCopy = pcall(setclipboard, aiReportExportState.lastDownloadUrl)
    status.Text = okCopy and "Copied report download link" or "Failed to copy report link"
end)

save.MouseButton1Click:Connect(function()
    if not last or not pendingManifest or not pendingParts or #pendingParts==0 then
        status.Text = "Scan not finished"
        return
    end
    if type(writefile) ~= "function" then
        pendingManifest.localExport={attempted=true,status="failed",exportedParts=0,
            expectedParts=#pendingParts,manifestSaved=false,manifestWriteAttempts=0,
            localPartContentDigestsComputed=false,lastError="file writing unavailable"}
        refreshLocalManifest("local-export")
        refreshGeneratedHandoff("Local export finished")
        status.Text = "File saving unavailable"
        return
    end

    local safeScanId=tostring(pendingManifest.scanId or "unknown"):gsub("[^%w%-]","")
    local prefix="Lycoles_"..tostring(game.PlaceId).."_"..safeScanId
    local exported=0
    local firstError=nil
    for i,body in ipairs(pendingParts) do
        local ok,err=pcall(writefile,prefix.."_part-"..string.format("%04d",i)..".json",body)
        if ok then exported=exported+1 elseif not firstError then firstError=tostring(err) end
    end
    pendingManifest.localExport={
        attempted=true,status=exported==#pendingParts and "incomplete" or "failed",
        exportedParts=exported,expectedParts=#pendingParts,
        filenamePrefix=prefix,manifestSaved=false,manifestWriteAttempts=1,
        localPartContentDigestsComputed=false,
        lastError=exported==#pendingParts and "manifest finalization pending" or "one or more part writes failed",
        note="Raw numbered part bytes are preserved; compare offline SHA-256 with receiver acknowledgement digests when available"
    }
    refreshLocalManifest("local-export")
    local manifestOk,manifestError=pcall(writefile,prefix.."_manifest.json",last)
    if manifestOk and exported==#pendingParts then
        pendingManifest.localExport.status="complete"
        pendingManifest.localExport.manifestSaved=true
        pendingManifest.localExport.manifestWriteAttempts=2
        pendingManifest.localExport.lastError=nil
        refreshLocalManifest("local-export")
        local finalOk,finalError=pcall(writefile,prefix.."_manifest.json",last)
        if finalOk then
            status.Text="Saved complete report: "..exported.." part(s) + manifest"
        else
            manifestOk=false;manifestError=finalError
            pendingManifest.localExport.status="failed"
            pendingManifest.localExport.manifestSaved=false
            pendingManifest.localExport.lastError="final manifest write failed"
            refreshLocalManifest("local-export")
        end
    end
    if not manifestOk or exported~=#pendingParts then
        if manifestOk then
            pendingManifest.localExport.status="incomplete"
            pendingManifest.localExport.manifestSaved=true
            pendingManifest.localExport.manifestWriteAttempts=2
            pendingManifest.localExport.lastError="one or more numbered parts were not saved"
            refreshLocalManifest("local-export")
            local partialOk,partialError=pcall(writefile,prefix.."_manifest.json",last)
            if not partialOk then
                manifestOk=false;manifestError=partialError
                pendingManifest.localExport.status="failed"
                pendingManifest.localExport.manifestSaved=false
                pendingManifest.localExport.lastError="final manifest write failed"
                refreshLocalManifest("local-export")
            end
        else
            pendingManifest.localExport.status="failed"
            pendingManifest.localExport.lastError="manifest write failed"
            refreshLocalManifest("local-export")
        end
        status.Text="Report save incomplete: "..exported.."/"..#pendingParts
        if firstError then warn("Lycoles local report export failed",firstError) end
        if manifestError then warn("Lycoles local manifest export failed",tostring(manifestError)) end
    end
    refreshGeneratedHandoff("Local export finished")
end)

close.MouseButton1Click:Connect(_G.LycolesInspectorClose)

url.FocusLost:Connect(function()
    endpoint = trim(url.Text)

    if endpoint == "" then
        status.Text = "Enter receiver URL"
        return
    end

    if not validEndpoint(endpoint) then
        status.Text = "Invalid receiver URL"
        return
    end

    local saved = saveEndpoint()

    status.Text = saved
        and "Receiver URL saved locally"
        or "Receiver ready (local save unavailable)"

    if autoSend and last then
        transmit()
    end
end)

send.MouseButton1Click:Connect(function()
    if generationUi.ready and generationUi.startGenerationHandoff then
        generationUi.startGenerationHandoff()
    else
        status.Text = "Generation handoff UI not initialized"
    end
end)

automatic.MouseButton1Click:Connect(function()
    if generationUi.ready and generationUi.openGeneratorIfReady then
        generationUi.openGeneratorIfReady()
    else
        status.Text = "Generator session controls unavailable"
    end
end)

pushRuntimeStage("callbacks-registered", "ui-controls")

if endpoint ~= "" then
    status.Text = "Saved receiver loaded"
else
    status.Text = "Enter receiver URL once"
end
refreshAiReportControls("startup-idle")
refreshInspectionLifecycleUi("Inspection inactive - press START SCAN")
refreshInteractionToggleUi("Observer inactive until START SCAN")
pushRuntimeStage("startup-idle", "awaiting-explicit-start")
