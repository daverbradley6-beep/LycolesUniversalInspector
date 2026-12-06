import json
import pathlib
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from report_format_spec import validate_report_mapping  # noqa: E402

SOURCE_PATH = ROOT / "LycolesUniversalInspector.lua"
SOURCE_TEXT = SOURCE_PATH.read_text(encoding="utf-8")
LUAU_BIN = ROOT / "build" / "luau-0.744" / "luau"


def extract_ai_report_block() -> str:
    start_token = "do\nfunction aiReportSortedKeys(map)"
    end_token = "produceScript.MouseButton1Click:Connect(function()"
    start = SOURCE_TEXT.find(start_token)
    end = SOURCE_TEXT.find(end_token)
    if start < 0 or end < 0 or end <= start:
        raise AssertionError("ai report runtime block not found")
    return SOURCE_TEXT[start:end]


def run_luau_harness(body: str) -> str:
    runtime_block = extract_ai_report_block()
    harness = textwrap.dedent(
        f"""
        local MAX_PART_BYTES = 105000
        local endpoint = ""
        local pendingParts = nil
        local pendingManifest = nil
        local status = {{Text = ""}}
        local output = {{Text = ""}}
        local aiReportExportState = {{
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
        }}
        local uploadState = {{
            expectedParts = 0,
            acknowledgedParts = 0,
        }}
        local interactionObserveEnabled = true
        local interactionEventCount = 0
        local interactionHistory = {{}}
        local observerStats = {{
            callbacksFired = 0,
            inputInteractionCallbacksFired = 0,
            objectInteractionCallbacksFired = 0,
            movementEventsObserved = 0,
            stateSnapshotCalls = 0,
            inputBindingReady = false,
            sweepCompleted = false,
        }}
        local syn = nil
        local http_request = nil
        local request = nil

        local function refreshAiReportControls() end
        local function refreshGeneratedHandoff() end
        local function validEndpoint(value)
            if type(value) ~= "string" then return false end
            local host, path = value:match("^https://([^/]+)(/.*)$")
            return host ~= nil and path ~= nil and path:match("^/ingest/[^/]+/?$") ~= nil
        end

        local function validateInspectionForAiReportExport()
            if type(pendingManifest) ~= "table" then return false, "missing-manifest" end
            if type(pendingManifest.scanId) ~= "string" or pendingManifest.scanId == "" then
                return false, "missing-scan-id"
            end
            if type(pendingParts) ~= "table" or #pendingParts == 0 then
                return false, "missing-parts"
            end
            return true, nil
        end

        local function _json_escape(value)
            local slash = string.char(92)
            value = value:gsub(slash, slash .. slash)
            value = value:gsub(string.char(34), slash .. string.char(34))
            value = value:gsub(string.char(10), slash .. "n")
            value = value:gsub(string.char(13), slash .. "r")
            value = value:gsub(string.char(9), slash .. "t")
            return '"' .. value .. '"'
        end

        local function _json_is_array(tbl)
            local count = 0
            local max = 0
            for key, _ in pairs(tbl) do
                if type(key) ~= "number" or key < 1 or key % 1 ~= 0 then
                    return false
                end
                if key > max then max = key end
                count = count + 1
            end
            return count > 0 and max == count
        end

        local function _json_encode_value(value, active)
            local kind = type(value)
            if kind == "nil" then return "null" end
            if kind == "boolean" then return value and "true" or "false" end
            if kind == "number" then return tostring(value) end
            if kind == "string" then return _json_escape(value) end
            if kind ~= "table" then return _json_escape(tostring(value)) end
            if active[value] then return '"[circular]"' end
            active[value] = true
            local out
            if _json_is_array(value) then
                local items = {{}}
                for i = 1, #value do
                    items[#items + 1] = _json_encode_value(value[i], active)
                end
                out = "[" .. table.concat(items, ",") .. "]"
            else
                local keys = {{}}
                for key, _ in pairs(value) do
                    keys[#keys + 1] = key
                end
                table.sort(keys, function(left, right)
                    return tostring(left) < tostring(right)
                end)
                local items = {{}}
                for _, key in ipairs(keys) do
                    local key_text = type(key) == "string" and key or tostring(key)
                    items[#items + 1] = _json_escape(key_text) .. ":" .. _json_encode_value(value[key], active)
                end
                out = "{{" .. table.concat(items, ",") .. "}}"
            end
            active[value] = nil
            return out
        end

        local function _json_encode(value)
            return _json_encode_value(value, {{}})
        end

        local decode_map = {{}}
        local function register_decode(key, value)
            decode_map[key] = value
        end

        local HttpService = {{
            UrlEncode = function(_, value)
                return tostring(value):gsub(" ", "%%20")
            end,
            JSONEncode = function(_, value)
                return _json_encode(value)
            end,
            JSONDecode = function(_, value)
                local payload = decode_map[value]
                if payload == nil then
                    error("decode-miss")
                end
                return payload
            end,
        }}

        local game = {{ PlaceId = 292439477 }}

        local function encodeStage(_, value)
            return _json_encode(value)
        end

        local task = {{
            spawn = function(fn) fn() end,
            wait = function(_) end,
        }}

        {runtime_block}

        {body}
        """
    )

    with tempfile.NamedTemporaryFile("w", suffix=".luau", delete=False) as tmp:
        tmp.write(harness)
        tmp_path = pathlib.Path(tmp.name)
    try:
        proc = subprocess.run(
            [str(LUAU_BIN), str(tmp_path)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise AssertionError(
                f"luau harness failed\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )
        return proc.stdout.strip()
    finally:
        tmp_path.unlink(missing_ok=True)


def run_luau_harness_json(body: str):
    out = run_luau_harness(body)
    lines = [line.strip() for line in out.splitlines() if line.strip()]
    if not lines:
        raise AssertionError("expected JSON output line from Luau harness")
    try:
        return json.loads(lines[-1])
    except json.JSONDecodeError as exc:
        raise AssertionError(f"invalid JSON harness output line: {lines[-1]}") from exc



@unittest.skipUnless(LUAU_BIN.is_file(), "luau runtime binary unavailable")
class AiReportExportRuntimeTests(unittest.TestCase):
    def test_build_package_small_with_unicode_and_required_files(self):
        out = run_luau_harness(
            """
            register_decode("p1", {
                scanId = "scan-small-1",
                placeId = 292439477,
                partIndex = 1,
                partCount = 2,
                scanStats = {complete = true, profile = "full"},
                objects = {
                    {path = "Workspace.Café.Button", class = "TextButton", category = "gui"},
                    {path = "ReplicatedStorage.Items.🌟", class = "Folder", category = "data"},
                },
                interactionDiagnostics = {recentInteractions = {}},
            })
            register_decode("p2", {
                scanId = "scan-small-1",
                placeId = 292439477,
                partIndex = 2,
                partCount = 2,
                objects = {
                    {path = "Workspace.Café.Button", class = "TextButton", category = "gui"},
                    {path = "Workspace.NPC.Guide", class = "Model", category = "world"},
                },
                interactionHistoryChunk = {{event = "click"}},
                interactionHistoryStart = 1,
            })
            pendingParts = {"p1", "p2"}
            pendingManifest = {
                gameName = "Unicode Test",
                placeId = 292439477,
                scanId = "scan-small-1",
                inspectedAt = "2026-11-17T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
                featureEvidence = {shops = {status = "candidate-needs-verification", confidence = "object-name-candidate-only"}},
                featureReadiness = {shops = {discovered = true, observed = true, observedStateChange = false, readiness = "needs-observed-interaction"}},
                interactionDiagnostics = {recentInteractions = {}},
                automationDiagnostics = {limitations = {"Read-only client observation"}},
                diagnostics = {knownLimitations = {"No server-side authority"}},
                reportTransport = {uploadStatus = "not-attempted"},
                localExport = {status = "not-attempted"},
            }
            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local package, err = api.buildPackage()
            if not package then error("build-failed:" .. tostring(err)) end
            local valid, valid_err = api.validatePackage(package)
            if not valid then error("validate-failed:" .. tostring(valid_err)) end
            if type(package.files["AI_Instructions.md"]) ~= "string" then error("missing-instructions") end
            if type(package.files["RawEvidence/part-0002.json"]) ~= "string" then error("missing-raw-part") end
            local navigation = package.files["EvidenceNavigation.json"]
            if type(navigation) ~= "string" then error("missing-evidence-navigation") end
            if navigation:find('"schemaVersion":"30.6.ai-report.evidence-navigation.1"', 1, true) == nil then
                error("invalid-evidence-navigation-schema")
            end
            print(package.summaryObjectCount, package.summaryPartCount, package.summarySystemCount)
            """
        )
        parts = out.split()
        self.assertEqual(parts[0], "4")
        self.assertEqual(parts[1], "2")
        self.assertEqual(parts[2], "1")


    def test_exported_package_files_pass_central_report_validator(self):
        mapping = run_luau_harness_json(
            """
            local partPayload = {
                scanId = "scan-schema-live-1",
                placeId = 292439477,
                partIndex = 1,
                partCount = 1,
                scanStats = {complete = true, profile = "full"},
                objects = {
                    {path = "Workspace.Terminal.Action", class = "TextButton", category = "gui"},
                },
                interactionDiagnostics = {recentInteractions = {}},
            }
            local rawPart = encodeStage("raw-validator-part", partPayload)
            register_decode(rawPart, partPayload)
            pendingParts = {rawPart}
            pendingManifest = {
                gameName = "Schema Validation Fixture",
                placeId = 292439477,
                scanId = "scan-schema-live-1",
                inspectedAt = "2026-12-06T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
                featureEvidence = {shops = {status = "candidate-needs-verification", confidence = "object-name-candidate-only"}},
                featureReadiness = {shops = {discovered = true, observed = true, observedStateChange = false, readiness = "needs-observed-interaction"}},
                interactionDiagnostics = {recentInteractions = {}},
                automationDiagnostics = {limitations = {"Read-only client observation"}},
                diagnostics = {knownLimitations = {"No server-side authority"}},
                reportTransport = {uploadStatus = "not-attempted"},
                localExport = {status = "not-attempted"},
            }
            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local package, err = api.buildPackage()
            if not package then error("build-failed:" .. tostring(err)) end
            print(encodeStage("validator-package", package.files))
            """
        )
        issues = validate_report_mapping(mapping)
        self.assertEqual(issues, [])

    def test_build_package_handles_thousands_of_fragments(self):
        out = run_luau_harness(
            """
            local part_count = 120
            local total_objects = 0
            local systems = {combat = {status = "candidate-needs-verification", confidence = "object-name-candidate-only"}}
            local readiness = {combat = {discovered = true, observed = true, observedStateChange = true, readiness = "needs-observed-interaction"}}
            pendingParts = {}
            for i = 1, part_count do
                local objects = {}
                for j = 1, 20 do
                    total_objects = total_objects + 1
                    objects[#objects + 1] = {
                        path = "Workspace.Objects.Item" .. tostring(total_objects),
                        class = "Part",
                        category = "world",
                    }
                end
                local key = "bulk-" .. tostring(i)
                register_decode(key, {
                    scanId = "scan-bulk-1",
                    placeId = 292439477,
                    partIndex = i,
                    partCount = part_count,
                    scanStats = i == 1 and {complete = true, profile = "full"} or nil,
                    objects = objects,
                })
                pendingParts[#pendingParts + 1] = key
            end
            pendingManifest = {
                gameName = "Bulk Test",
                placeId = 292439477,
                scanId = "scan-bulk-1",
                inspectedAt = "2026-11-17T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
                featureEvidence = systems,
                featureReadiness = readiness,
                interactionDiagnostics = {recentInteractions = {}},
                automationDiagnostics = {},
                diagnostics = {knownLimitations = {"No server-side authority"}},
            }
            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local package, err = api.buildPackage()
            if not package then error("build-failed:" .. tostring(err)) end
            print(package.summaryObjectCount, package.summaryPartCount)
            """
        )
        parts = out.split()
        self.assertEqual(parts[0], "2400")
        self.assertEqual(parts[1], "120")

    def test_build_package_rejects_corrupt_parts(self):
        out = run_luau_harness(
            """
            register_decode("good", {
                scanId = "scan-corrupt-1",
                placeId = 292439477,
                partIndex = 1,
                partCount = 2,
                scanStats = {complete = true, profile = "full"},
                objects = {},
            })
            pendingParts = {"good", "missing-decode"}
            pendingManifest = {
                gameName = "Corrupt Test",
                placeId = 292439477,
                scanId = "scan-corrupt-1",
                inspectedAt = "2026-11-17T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
            }
            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local package, err = api.buildPackage()
            if package ~= nil then error("expected-failure") end
            print(tostring(err or "none"))
            """
        )
        self.assertIn("invalid-part-json-2", out)

    def test_receiver_link_derivation_uses_ingest_key_path(self):
        out = run_luau_harness(
            """
            endpoint = "https://receiver.example/ingest/READ_KEY_123"
            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local links, err = api.deriveReceiverLinks("scan-link-1")
            if not links then error("link-failed:" .. tostring(err)) end
            print(links.metadataUrl)
            print(links.integrityUrl)
            print(links.downloadUrl)
            """
        )
        self.assertIn("https://receiver.example/reports/READ_KEY_123/scan-link-1/metadata", out)
        self.assertIn("https://receiver.example/reports/READ_KEY_123/scan-link-1/integrity", out)
        self.assertIn("https://receiver.example/reports/READ_KEY_123/scan-link-1/download", out)


    def test_create_download_link_rejects_metadata_only_payload(self):
        out = run_luau_harness(
            """
            endpoint = "https://receiver.example/ingest/READ_KEY_123"
            uploadState.expectedParts = 2
            uploadState.acknowledgedParts = 2
            register_decode("metadata-only", {metadata = {scanId = "scan-link-2"}})
            request = function(config)
                if config.Url:find("/metadata", 1, true) then
                    return {StatusCode = 200, Body = "metadata-ok"}
                end
                if config.Url:find("/download", 1, true) then
                    return {StatusCode = 200, Body = "metadata-only"}
                end
                return {StatusCode = 404, Body = "not-found"}
            end
            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local delivery, err = api.createDownloadLink("scan-link-2", 2)
            if delivery ~= nil then error("expected-failure") end
            print(tostring(err or "none"))
            """
        )
        self.assertIn("receiver-download-incomplete:download-artifact-missing-files", out)

    def test_create_download_link_accepts_large_complete_artifact(self):
        out = run_luau_harness(
            """
            endpoint = "https://receiver.example/ingest/READ_KEY_123"
            uploadState.expectedParts = 1207
            uploadState.acknowledgedParts = 1207

            local files = {
                ["AI_Instructions.md"] = "ok",
                ["GameOverview.md"] = "ok",
                ["GameplaySystems.json"] = "{}",
                ["ObjectInventory.json"] = "{}",
                ["RuntimeObservations.json"] = "{}",
                ["RawEvidence/runtime-observations-canonical.json"] = "{}",
                ["CapabilityAssessment.json"] = "{}",
                ["InspectionLimitations.md"] = "ok",
                ["ReportManifest.json"] = "{}",
                ["RawEvidence/manifest.json"] = "{}",
            }
            for index = 1, 1207 do
                files["RawEvidence/part-" .. string.format("%04d", index) .. ".json"] = "{}"
            end
            register_decode("download-artifact-complete", {files = files})

            request = function(config)
                if config.Url:find("/metadata", 1, true) then
                    return {StatusCode = 200, Body = "metadata-ok"}
                end
                if config.Url:find("/download", 1, true) then
                    return {StatusCode = 200, Body = "download-artifact-complete"}
                end
                return {StatusCode = 404, Body = "not-found"}
            end

            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local delivery, err = api.createDownloadLink("scan-large-download", 1207)
            if not delivery then error("link-failed:" .. tostring(err)) end
            print(delivery.mode, delivery.fileCount)
            print(delivery.downloadUrl)
            """
        )
        self.assertIn("secure-browser-download", out)
        self.assertIn("\t1217", out)
        self.assertIn("https://receiver.example/reports/READ_KEY_123/scan-large-download/download", out)



    def test_create_download_link_accepts_tokenized_launcher_payload(self):
        out = run_luau_harness(
            """
            endpoint = "https://receiver.example/ingest/READ_KEY_123"
            uploadState.expectedParts = 3
            uploadState.acknowledgedParts = 3

            local fixedFiles = {
                ["AI_Instructions.md"] = "ok",
                ["GameOverview.md"] = "ok",
                ["GameplaySystems.json"] = "{}",
                ["ObjectInventory.json"] = "{}",
                ["RuntimeObservations.json"] = "{}",
                ["RawEvidence/runtime-observations-canonical.json"] = "{}",
                ["CapabilityAssessment.json"] = "{}",
                ["InspectionLimitations.md"] = "ok",
                ["ReportManifest.json"] = "{}",
                ["RawEvidence/manifest.json"] = "{}",
            }

            register_decode("launcher-doc", {
                schemaVersion = "30.6.ai-report-browser-download-launcher.1",
                launcherUrl = "https://receiver.example/public/ai-report-download/abcd1234",
                manifestUrl = "https://receiver.example/public/ai-report-download/abcd1234/manifest",
            })
            register_decode("launcher-manifest", {
                schemaVersion = "30.6.ai-report-browser-download-launcher-manifest.1",
                partCount = 3,
                fixedFiles = fixedFiles,
                chunks = {
                    {chunkIndex = 1, partStart = 1, partEnd = 3, url = "https://receiver.example/public/ai-report-download/abcd1234/chunk/1"},
                },
            })

            request = function(config)
                if config.Url:find("/metadata", 1, true) then
                    return {StatusCode = 200, Body = "metadata-ok"}
                end
                if config.Url:find("launcher=1", 1, true) then
                    return {StatusCode = 200, Body = "launcher-doc"}
                end
                if config.Url:find("/public/ai-report-download/abcd1234/manifest", 1, true) then
                    return {StatusCode = 200, Body = "launcher-manifest"}
                end
                return {StatusCode = 404, Body = "not-found"}
            end

            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local delivery, err = api.createDownloadLink("scan-launcher-1", 3)
            if not delivery then error("link-failed:" .. tostring(err)) end
            print(delivery.mode)
            print(delivery.downloadUrl)
            """
        )
        self.assertIn("secure-browser-download-launcher", out)
        self.assertIn("https://receiver.example/public/ai-report-download/abcd1234", out)
        self.assertNotIn("READ_KEY_123", out)

    def test_create_download_link_rejects_invalid_launcher_manifest(self):
        out = run_luau_harness(
            """
            endpoint = "https://receiver.example/ingest/READ_KEY_123"
            uploadState.expectedParts = 2
            uploadState.acknowledgedParts = 2

            register_decode("launcher-doc", {
                schemaVersion = "30.6.ai-report-browser-download-launcher.1",
                launcherUrl = "https://receiver.example/public/ai-report-download/invalid1",
                manifestUrl = "https://receiver.example/public/ai-report-download/invalid1/manifest",
            })
            register_decode("launcher-manifest-invalid", {
                schemaVersion = "30.6.ai-report-browser-download-launcher-manifest.1",
                partCount = 2,
                fixedFiles = {
                    ["AI_Instructions.md"] = "ok",
                    ["GameOverview.md"] = "ok",
                    ["GameplaySystems.json"] = "{}",
                    ["ObjectInventory.json"] = "{}",
                    ["RuntimeObservations.json"] = "{}",
                    ["RawEvidence/runtime-observations-canonical.json"] = "{}",
                    ["CapabilityAssessment.json"] = "{}",
                    ["InspectionLimitations.md"] = "ok",
                    ["ReportManifest.json"] = "{}",
                    ["RawEvidence/manifest.json"] = "{}",
                },
                chunks = {},
            })

            request = function(config)
                if config.Url:find("/metadata", 1, true) then
                    return {StatusCode = 200, Body = "metadata-ok"}
                end
                if config.Url:find("launcher=1", 1, true) then
                    return {StatusCode = 200, Body = "launcher-doc"}
                end
                if config.Url:find("/public/ai-report-download/invalid1/manifest", 1, true) then
                    return {StatusCode = 200, Body = "launcher-manifest-invalid"}
                end
                return {StatusCode = 404, Body = "not-found"}
            end

            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local delivery, err = api.createDownloadLink("scan-launcher-2", 2)
            if delivery ~= nil then error("expected-failure") end
            print(tostring(err or "none"))
            """
        )
        self.assertIn("receiver-launcher-manifest-invalid:launcher-manifest-missing-chunks", out)


    def test_export_ai_report_saves_complete_local_directory_without_receiver(self):
        out = run_luau_harness(
            """
            local writes = {}
            local folders = {}
            local requestCount = 0

            makefolder = function(path)
                folders[path] = true
            end
            isfolder = function(path)
                return folders[path] == true
            end
            writefile = function(path, body)
                writes[path] = body
            end
            readfile = function(path)
                return writes[path]
            end
            isfile = function(path)
                return writes[path] ~= nil
            end
            request = function(_)
                requestCount = requestCount + 1
                return {StatusCode = 500, Body = "should-not-be-used"}
            end

            register_decode("d1", {
                scanId = "scan-local-dir-1",
                placeId = 292439477,
                partIndex = 1,
                partCount = 2,
                scanStats = {complete = true, profile = "full"},
                objects = {{path = "Workspace.A", class = "Part"}},
            })
            register_decode("d2", {
                scanId = "scan-local-dir-1",
                placeId = 292439477,
                partIndex = 2,
                partCount = 2,
                objects = {{path = "Workspace.B", class = "Part"}},
            })

            pendingParts = {"d1", "d2"}
            pendingManifest = {
                gameName = "Local Directory Test",
                placeId = 292439477,
                scanId = "scan-local-dir-1",
                inspectedAt = "2026-11-17T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
                featureEvidence = {},
                featureReadiness = {},
                interactionDiagnostics = {recentInteractions = {}},
                diagnostics = {knownLimitations = {}},
                automationDiagnostics = {},
            }
            last = encodeStage("manifest", pendingManifest)

            exportAiReportPackage()

            if aiReportExportState.lastDeliveryMode ~= "direct-local-directory" then
                error("unexpected-delivery-mode:" .. tostring(aiReportExportState.lastDeliveryMode))
            end

            local root = aiReportExportState.lastArtifactPath
            if type(root) ~= "string" or root == "" then
                error("missing-root-path")
            end

            if type(writes[root .. "/ReportManifest.json"]) ~= "string" then
                error("missing-report-manifest")
            end
            if type(writes[root .. "/RawEvidence/manifest.json"]) ~= "string" then
                error("missing-raw-manifest")
            end
            if type(writes[root .. "/RawEvidence/part-0001.json"]) ~= "string" then
                error("missing-raw-part-1")
            end
            if type(writes[root .. "/RawEvidence/part-0002.json"]) ~= "string" then
                error("missing-raw-part-2")
            end

            if requestCount ~= 0 then
                error("receiver-should-not-be-called")
            end

            if status.Text:find("Export completed %[direct%-local%-directory%]", 1, false) == nil then
                error("status-missing-complete-local-mode")
            end
            if output.Text:find("- Local directory: " .. root, 1, true) == nil then
                error("output-missing-local-directory")
            end
            if output.Text:find("- Local manifest: " .. root .. "/ReportManifest.json", 1, true) == nil then
                error("output-missing-local-manifest")
            end
            print("ok")
            """
        )
        self.assertIn("ok", out)

    def test_export_ai_report_falls_back_to_single_file_when_directory_write_fails(self):
        out = run_luau_harness(
            """
            local writes = {}
            local folders = {}
            local requestCount = 0

            makefolder = function(path)
                folders[path] = true
            end
            isfolder = function(path)
                return folders[path] == true
            end
            writefile = function(path, body)
                if path:find("/", 1, true) then
                    error("directory-write-disabled")
                end
                writes[path] = body
            end
            readfile = function(path)
                return writes[path]
            end
            isfile = function(path)
                return writes[path] ~= nil
            end
            request = function(_)
                requestCount = requestCount + 1
                return {StatusCode = 500, Body = "should-not-be-used"}
            end

            register_decode("s1", {
                scanId = "scan-single-fallback-1",
                placeId = 292439477,
                partIndex = 1,
                partCount = 1,
                scanStats = {complete = true, profile = "full"},
                objects = {{path = "Workspace.Single", class = "Part"}},
            })

            pendingParts = {"s1"}
            pendingManifest = {
                gameName = "Single File Fallback Test",
                placeId = 292439477,
                scanId = "scan-single-fallback-1",
                inspectedAt = "2026-11-17T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
                featureEvidence = {},
                featureReadiness = {},
                interactionDiagnostics = {recentInteractions = {}},
                diagnostics = {knownLimitations = {}},
                automationDiagnostics = {},
            }
            last = encodeStage("manifest", pendingManifest)

            exportAiReportPackage()

            if aiReportExportState.lastDeliveryMode ~= "direct-single-file" then
                error("unexpected-delivery-mode:" .. tostring(aiReportExportState.lastDeliveryMode))
            end

            local filename = aiReportExportState.lastArtifactPath
            if type(filename) ~= "string" or filename == "" then
                error("missing-single-file-path")
            end
            if type(writes[filename]) ~= "string" then
                error("single-file-missing")
            end
            if requestCount ~= 0 then
                error("receiver-should-not-be-called")
            end
            if output.Text:find("directory export failed first", 1, true) == nil then
                error("missing-directory-failure-detail")
            end
            print("ok")
            """
        )
        self.assertIn("ok", out)

    def test_export_ai_report_retry_succeeds_without_rescan_after_initial_failure(self):
        out = run_luau_harness(
            """
            local writes = {}
            local folders = {}

            register_decode("r1", {
                scanId = "scan-retry-1",
                placeId = 292439477,
                partIndex = 1,
                partCount = 1,
                scanStats = {complete = true, profile = "full"},
                objects = {{path = "Workspace.Retry", class = "Part"}},
            })

            pendingParts = {"r1"}
            pendingManifest = {
                gameName = "Retry Test",
                placeId = 292439477,
                scanId = "scan-retry-1",
                inspectedAt = "2026-11-17T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
                featureEvidence = {},
                featureReadiness = {},
                interactionDiagnostics = {recentInteractions = {}},
                diagnostics = {knownLimitations = {}},
                automationDiagnostics = {},
            }
            last = encodeStage("manifest", pendingManifest)

            exportAiReportPackage()
            if aiReportExportState.lastStage ~= "delivery" then
                error("expected-initial-delivery-failure")
            end
            if output.Text:find("Snapshot retained: yes", 1, true) == nil then
                error("missing-snapshot-retained-message")
            end

            makefolder = function(path)
                folders[path] = true
            end
            isfolder = function(path)
                return folders[path] == true
            end
            writefile = function(path, body)
                writes[path] = body
            end
            readfile = function(path)
                return writes[path]
            end
            isfile = function(path)
                return writes[path] ~= nil
            end

            exportAiReportPackage()

            if aiReportExportState.lastDeliveryMode ~= "direct-local-directory" then
                error("retry-did-not-succeed-locally:" .. tostring(aiReportExportState.lastDeliveryMode))
            end

            local root = aiReportExportState.lastArtifactPath
            if type(writes[root .. "/ReportManifest.json"]) ~= "string" then
                error("retry-missing-report-manifest")
            end
            if type(writes[root .. "/RawEvidence/part-0001.json"]) ~= "string" then
                error("retry-missing-raw-part")
            end
            print("ok")
            """
        )
        self.assertIn("ok", out)


    def test_build_package_preserves_system_tier_distinctions_for_controlled_fixtures(self):
        out = run_luau_harness(
            """
            register_decode("tier-part", {
                scanId = "scan-tier-1",
                placeId = 292439477,
                partIndex = 1,
                partCount = 1,
                scanStats = {complete = true, profile = "full"},
                objects = {
                    {path = "Workspace.ShopRock", class = "Part", category = "world"},
                    {path = "ReplicatedStorage.Controllers.ShopController", class = "ModuleScript", category = "scripts"},
                    {path = "ReplicatedStorage.Remotes.ShopPurchase", class = "RemoteEvent", category = "remotes"},
                },
            })

            pendingParts = {"tier-part"}
            pendingManifest = {
                gameName = "Tier Fixture",
                placeId = 292439477,
                scanId = "scan-tier-1",
                inspectedAt = "2026-11-17T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
                featureEvidence = {
                    shops = {status = "candidate-weak-static-name-match", confidence = "weak-name-only-static-candidate"},
                    rewards = {status = "candidate-multi-signal-static-match", confidence = "context-multi-signal-static-candidate"},
                },
                featureReadiness = {
                    shops = {discovered = true, observed = false, observedStateChange = false, readiness = "weak-static-candidate-needs-observed-interaction"},
                    rewards = {discovered = true, observed = false, observedStateChange = false, readiness = "needs-observed-interaction"},
                },
                interactionDiagnostics = {historyTotal = 0, totalInteractionEvents = 0},
                diagnostics = {knownLimitations = {}},
                automationDiagnostics = {},
            }
            last = encodeStage("manifest", pendingManifest)

            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local package, err = api.buildPackage()
            if not package then error("build-failed:" .. tostring(err)) end
            local gameplayJson = package.files["GameplaySystems.json"]
            if type(gameplayJson) ~= "string" then error("missing-gameplay-json") end
            if gameplayJson:find("candidate%-weak%-static%-name%-match", 1, false) == nil then
                error("missing-weak-tier")
            end
            if gameplayJson:find("candidate%-multi%-signal%-static%-match", 1, false) == nil then
                error("missing-multi-signal-tier")
            end
            print("ok")
            """
        )
        self.assertIn("ok", out)

    def test_build_package_includes_explicit_transaction_linked_relationships(self):
        out = run_luau_harness(
            """
            register_decode("tx-part", {
                scanId = "scan-relationships-1",
                placeId = 292439477,
                partIndex = 1,
                partCount = 1,
                scanStats = {complete = true, profile = "full"},
                interactionHistoryChunk = {
                    {featureCandidate = "shops", transactionId = "tx-1", observedAt = "2026-11-17T00:00:00Z"},
                    {featureCandidate = "rewards", transactionId = "tx-1", observedAt = "2026-11-17T00:00:01Z"},
                },
                interactionHistoryStart = 1,
                objects = {
                    {path = "Workspace.ShopButton", class = "Part", category = "world"},
                },
            })

            pendingParts = {"tx-part"}
            pendingManifest = {
                gameName = "Relationship Test",
                placeId = 292439477,
                scanId = "scan-relationships-1",
                inspectedAt = "2026-11-17T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
                featureEvidence = {
                    shops = {status = "candidate-needs-verification", confidence = "context-bounded-name-candidate-only"},
                    rewards = {status = "candidate-needs-verification", confidence = "context-bounded-name-candidate-only"},
                },
                featureReadiness = {
                    shops = {discovered = true, observed = true, observedStateChange = false, readiness = "interaction-observed-needs-state-verification"},
                    rewards = {discovered = true, observed = true, observedStateChange = false, readiness = "interaction-observed-needs-state-verification"},
                },
                interactionDiagnostics = {historyTotal = 2, totalInteractionEvents = 2},
                diagnostics = {knownLimitations = {}},
                automationDiagnostics = {},
            }
            last = encodeStage("manifest", pendingManifest)

            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local package, err = api.buildPackage()
            if not package then error("build-failed:" .. tostring(err)) end

            local gameplayJson = package.files["GameplaySystems.json"]
            local runtimeJson = package.files["RuntimeObservations.json"]
            if type(gameplayJson) ~= "string" then error("missing-gameplay-json") end
            if type(runtimeJson) ~= "string" then error("missing-runtime-json") end
            if gameplayJson:find("co%-observed%-in%-shared%-transaction", 1, false) == nil then
                error("missing-explicit-relationship")
            end
            if runtimeJson:find("explicitRelationshipCandidates", 1, true) == nil then
                error("missing-runtime-explicit-candidates")
            end
            print("ok")
            """
        )
        self.assertIn("ok", out)

    def test_build_package_uses_compact_object_inventory_with_raw_references(self):
        out = run_luau_harness(
            """
            register_decode("o1", {
                scanId = "scan-compact-1",
                placeId = 292439477,
                partIndex = 1,
                partCount = 1,
                scanStats = {complete = true, profile = "full"},
                objects = {
                    {path = "Workspace.Shop.Button", class = "Part", category = "world"},
                    {path = "ReplicatedStorage.Remotes.ShopPurchase", class = "RemoteEvent", category = "remotes"},
                },
            })

            pendingParts = {"o1"}
            pendingManifest = {
                gameName = "Compact Inventory Test",
                placeId = 292439477,
                scanId = "scan-compact-1",
                inspectedAt = "2026-11-17T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
                featureEvidence = {},
                featureReadiness = {},
                interactionDiagnostics = {historyTotal = 0, totalInteractionEvents = 0},
                diagnostics = {knownLimitations = {}},
                automationDiagnostics = {},
            }
            last = encodeStage("manifest", pendingManifest)

            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local package, err = api.buildPackage()
            if not package then error("build-failed:" .. tostring(err)) end
            local objectInventoryJson = package.files["ObjectInventory.json"]
            local runtimeJson = package.files["RuntimeObservations.json"]
            if type(objectInventoryJson) ~= "string" then error("missing-object-inventory") end
            if objectInventoryJson:find("ai%-first%-summary%-with%-raw%-evidence%-references", 1, false) == nil then
                error("missing-compact-mode")
            end
            if objectInventoryJson:find("rawEvidenceReference", 1, true) == nil then
                error("missing-raw-reference")
            end
            if objectInventoryJson:find('"objects":', 1, true) ~= nil then
                error("unexpected-full-object-duplication")
            end
            if runtimeJson:find("no%-supported%-runtime%-interactions%-observed", 1, false) == nil then
                error("missing-history-diagnosis")
            end
            print("ok")
            """
        )
        self.assertIn("ok", out)

    def test_controlled_fixture_profile_metrics_improve_with_runtime_assistance(self):
        result = run_luau_harness_json(
            """
            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end

            local expectedSystems = {"shops", "rewards", "combat"}

            local staticSystems = api.buildSystems(
                {
                    shops = {status = "candidate-multi-signal-static-match", confidence = "context-multi-signal-static-candidate"},
                    rewards = {status = "candidate-weak-static-name-match", confidence = "weak-name-only-static-candidate"},
                    combat = {status = "candidate-multi-signal-static-match", confidence = "context-multi-signal-static-candidate"},
                    bosses = {status = "candidate-weak-static-name-match", confidence = "weak-name-only-static-candidate"},
                },
                {
                    shops = {discovered = true, observed = false, observedStateChange = false, readiness = "needs-observed-interaction"},
                    rewards = {discovered = true, observed = false, observedStateChange = false, readiness = "weak-static-candidate-needs-observed-interaction"},
                    combat = {discovered = true, observed = false, observedStateChange = false, readiness = "needs-observed-interaction"},
                    bosses = {discovered = true, observed = false, observedStateChange = false, readiness = "weak-static-candidate-needs-observed-interaction"},
                },
                {}
            )

            local runtimeSystems = api.buildSystems(
                {
                    shops = {status = "candidate-multi-signal-static-match", confidence = "context-multi-signal-static-candidate"},
                    rewards = {status = "candidate-needs-verification", confidence = "context-bounded-name-candidate-only"},
                    combat = {status = "candidate-needs-verification", confidence = "context-bounded-name-candidate-only"},
                    bosses = {status = "not-discovered", confidence = "not-observed"},
                },
                {
                    shops = {discovered = true, observed = true, observedStateChange = false, readiness = "interaction-observed-needs-state-verification"},
                    rewards = {discovered = true, observed = true, observedStateChange = true, readiness = "observable-outcome-candidate-needs-causal-validation"},
                    combat = {discovered = true, observed = true, observedStateChange = true, readiness = "observable-outcome-candidate-needs-causal-validation"},
                    bosses = {discovered = false, observed = false, observedStateChange = false, readiness = "not-discovered"},
                },
                {}
            )

            local staticMetrics = api.computeClassificationMetrics(expectedSystems, staticSystems, {
                observedOnly = false,
                excludeWeakStatic = false,
            })
            local runtimeMetrics = api.computeClassificationMetrics(expectedSystems, runtimeSystems, {
                observedOnly = true,
                excludeWeakStatic = true,
            })

            print(encodeStage("fixture-metrics", {
                static = staticMetrics,
                runtime = runtimeMetrics,
            }))
            """
        )
        static = result["static"]
        runtime = result["runtime"]
        self.assertGreater(static["fp"], 0)
        self.assertEqual(runtime["fp"], 0)
        self.assertGreater(runtime["precision"], static["precision"])
        self.assertGreaterEqual(runtime["recall"], static["recall"])

    def test_runtime_history_is_retained_in_exported_runtime_and_raw_evidence(self):
        payload = run_luau_harness_json(
            """
            local partPayload = {
                scanId = "scan-history-1",
                placeId = 292439477,
                partIndex = 1,
                partCount = 1,
                scanStats = {complete = true, profile = "full"},
                interactionDiagnostics = {totalInteractionEvents = 1, historyTotal = 1},
                interactionHistoryChunk = {
                    {featureCandidate = "shops", transactionId = "tx-history-1", sequence = 1, observedAt = "2026-11-17T00:00:00Z"},
                },
                interactionHistoryStart = 1,
                objects = {
                    {path = "Workspace.ShopButton", class = "TextButton", category = "gui"},
                },
            }
            local rawPart = encodeStage("raw-history-part", partPayload)
            register_decode(rawPart, partPayload)

            pendingParts = {rawPart}
            pendingManifest = {
                gameName = "History Fixture",
                placeId = 292439477,
                scanId = "scan-history-1",
                inspectedAt = "2026-11-17T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
                featureEvidence = {shops = {status = "candidate-needs-verification", confidence = "context-bounded-name-candidate-only"}},
                featureReadiness = {shops = {discovered = true, observed = true, observedStateChange = false, readiness = "interaction-observed-needs-state-verification"}},
                interactionDiagnostics = {historyTotal = 1, totalInteractionEvents = 1},
                diagnostics = {knownLimitations = {}},
                automationDiagnostics = {},
            }
            last = encodeStage("manifest", pendingManifest)

            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local package, err = api.buildPackage()
            if not package then error("build-failed:" .. tostring(err)) end

            print(encodeStage("history-check", {
                runtimeObservations = package.files["RuntimeObservations.json"],
                rawPart = package.files["RawEvidence/part-0001.json"],
                manifest = package.files["ReportManifest.json"],
            }))
            """
        )
        runtime_observations = json.loads(payload["runtimeObservations"])
        raw_part = json.loads(payload["rawPart"])
        manifest = json.loads(payload["manifest"])

        self.assertEqual(runtime_observations["interactionCaptureSummary"]["status"], "history-captured")
        self.assertEqual(runtime_observations["interactionCaptureSummary"]["chunkItemCount"], 1)
        self.assertEqual(len(runtime_observations["interactionHistoryChunkReferences"]), 1)
        self.assertIn("interactionHistoryChunk", raw_part)
        self.assertEqual(len(raw_part["interactionHistoryChunk"]), 1)
        self.assertEqual(manifest["inspection"]["interactionHistoryItems"], 1)

    def test_relationships_are_marked_as_correlation_not_causation(self):
        payload = run_luau_harness_json(
            """
            local partPayload = {
                scanId = "scan-rel-1",
                placeId = 292439477,
                partIndex = 1,
                partCount = 1,
                scanStats = {complete = true, profile = "full"},
                interactionHistoryChunk = {
                    {featureCandidate = "shops", transactionId = "tx-rel-1", sequence = 1},
                    {featureCandidate = "rewards", transactionId = "tx-rel-1", sequence = 2},
                },
                interactionHistoryStart = 1,
                interactionDiagnostics = {totalInteractionEvents = 2, historyTotal = 2},
                objects = {
                    {path = "Workspace.ShopButton", class = "TextButton", category = "gui"},
                    {path = "Workspace.RewardButton", class = "TextButton", category = "gui"},
                },
            }
            local rawPart = encodeStage("raw-rel-part", partPayload)
            register_decode(rawPart, partPayload)
            pendingParts = {rawPart}
            pendingManifest = {
                gameName = "Relationship Fixture",
                placeId = 292439477,
                scanId = "scan-rel-1",
                inspectedAt = "2026-11-17T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
                featureEvidence = {
                    shops = {status = "candidate-needs-verification", confidence = "context-bounded-name-candidate-only"},
                    rewards = {status = "candidate-needs-verification", confidence = "context-bounded-name-candidate-only"},
                },
                featureReadiness = {
                    shops = {discovered = true, observed = true, observedStateChange = false, readiness = "interaction-observed-needs-state-verification"},
                    rewards = {discovered = true, observed = true, observedStateChange = false, readiness = "interaction-observed-needs-state-verification"},
                },
                interactionDiagnostics = {historyTotal = 2, totalInteractionEvents = 2},
                diagnostics = {knownLimitations = {}},
                automationDiagnostics = {},
            }
            last = encodeStage("manifest", pendingManifest)

            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local package, err = api.buildPackage()
            if not package then error("build-failed:" .. tostring(err)) end

            print(encodeStage("relationship-check", {
                gameplaySystems = package.files["GameplaySystems.json"],
                runtimeObservations = package.files["RuntimeObservations.json"],
            }))
            """
        )
        gameplay_systems = json.loads(payload["gameplaySystems"])
        runtime_observations = json.loads(payload["runtimeObservations"])
        relationships = gameplay_systems["relationships"]
        self.assertGreaterEqual(len(relationships), 1)
        first = relationships[0]
        self.assertEqual(first["relationshipType"], "co-observed-in-shared-transaction")
        self.assertFalse(first["causalVerification"])
        self.assertFalse(first["serverAuthorityVerified"])
        self.assertEqual(first["confidenceClass"], "observed-client-transaction-link-non-causal")
        self.assertTrue(runtime_observations["relationshipEvidencePolicy"]["correlationEvidenceOnly"])
        self.assertFalse(runtime_observations["relationshipEvidencePolicy"]["causalityVerified"])

    def test_static_only_vs_runtime_assisted_reports_show_observed_readiness_gain(self):
        payload = run_luau_harness_json(
            """
            local function buildFixturePackage(mode)
                local featureReadiness
                local partPayload
                if mode == "runtime" then
                    partPayload = {
                        scanId = "scan-compare-runtime",
                        placeId = 292439477,
                        partIndex = 1,
                        partCount = 1,
                        scanStats = {complete = true, profile = "full"},
                        interactionDiagnostics = {totalInteractionEvents = 2, historyTotal = 2},
                        interactionHistoryChunk = {
                            {featureCandidate = "shops", transactionId = "tx-cmp-1", sequence = 1},
                            {featureCandidate = "rewards", transactionId = "tx-cmp-1", sequence = 2},
                        },
                        interactionHistoryStart = 1,
                        objects = {
                            {path = "Workspace.ShopButton", class = "TextButton", category = "gui"},
                        },
                    }
                    featureReadiness = {
                        shops = {discovered = true, observed = true, observedStateChange = false, readiness = "interaction-observed-needs-state-verification"},
                        rewards = {discovered = true, observed = true, observedStateChange = true, readiness = "observable-outcome-candidate-needs-causal-validation"},
                    }
                else
                    partPayload = {
                        scanId = "scan-compare-static",
                        placeId = 292439477,
                        partIndex = 1,
                        partCount = 1,
                        scanStats = {complete = true, profile = "full"},
                        interactionDiagnostics = {totalInteractionEvents = 0, historyTotal = 0},
                        objects = {
                            {path = "Workspace.ShopButton", class = "TextButton", category = "gui"},
                        },
                    }
                    featureReadiness = {
                        shops = {discovered = true, observed = false, observedStateChange = false, readiness = "needs-observed-interaction"},
                        rewards = {discovered = true, observed = false, observedStateChange = false, readiness = "needs-observed-interaction"},
                    }
                end

                local rawPart = encodeStage("raw-" .. mode, partPayload)
                register_decode(rawPart, partPayload)
                pendingParts = {rawPart}
                pendingManifest = {
                    gameName = "Compare Fixture",
                    placeId = 292439477,
                    scanId = partPayload.scanId,
                    inspectedAt = "2026-11-17T00:00:00Z",
                    scanStats = {complete = true, profile = "full"},
                    featureEvidence = {
                        shops = {status = "candidate-needs-verification", confidence = "context-bounded-name-candidate-only"},
                        rewards = {status = "candidate-needs-verification", confidence = "context-bounded-name-candidate-only"},
                    },
                    featureReadiness = featureReadiness,
                    interactionDiagnostics = partPayload.interactionDiagnostics,
                    diagnostics = {knownLimitations = {}},
                    automationDiagnostics = {},
                }
                last = encodeStage("manifest-" .. mode, pendingManifest)

                local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
                if type(api) ~= "table" then error("missing-debug-api") end
                local package, err = api.buildPackage()
                if not package then error("build-failed-" .. mode .. ":" .. tostring(err)) end
                return package
            end

            local staticPackage = buildFixturePackage("static")
            local runtimePackage = buildFixturePackage("runtime")

            print(encodeStage("compare", {
                staticCapability = staticPackage.files["CapabilityAssessment.json"],
                runtimeCapability = runtimePackage.files["CapabilityAssessment.json"],
                staticRuntime = staticPackage.files["RuntimeObservations.json"],
                runtimeRuntime = runtimePackage.files["RuntimeObservations.json"],
            }))
            """
        )
        static_capability = json.loads(payload["staticCapability"])
        runtime_capability = json.loads(payload["runtimeCapability"])
        static_runtime = json.loads(payload["staticRuntime"])
        runtime_runtime = json.loads(payload["runtimeRuntime"])

        self.assertEqual(static_capability["readinessSummary"]["observed"], 0)
        self.assertGreater(runtime_capability["readinessSummary"]["observed"], 0)
        self.assertEqual(static_runtime["interactionCaptureSummary"]["status"], "history-not-captured")
        self.assertEqual(runtime_runtime["interactionCaptureSummary"]["status"], "history-captured")

    def test_compact_inventory_links_all_canonical_raw_parts(self):
        payload = run_luau_harness_json(
            """
            local parts = {}
            for index = 1, 3 do
                local partPayload = {
                    scanId = "scan-compact-link-1",
                    placeId = 292439477,
                    partIndex = index,
                    partCount = 3,
                    scanStats = index == 1 and {complete = true, profile = "full"} or nil,
                    objects = {
                        {path = "Workspace.Node" .. tostring(index), class = "Part", category = "world"},
                    },
                }
                local rawPart = encodeStage("raw-compact-" .. tostring(index), partPayload)
                register_decode(rawPart, partPayload)
                parts[#parts + 1] = rawPart
            end

            pendingParts = parts
            pendingManifest = {
                gameName = "Compact Link Fixture",
                placeId = 292439477,
                scanId = "scan-compact-link-1",
                inspectedAt = "2026-11-17T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
                featureEvidence = {},
                featureReadiness = {},
                interactionDiagnostics = {historyTotal = 0, totalInteractionEvents = 0},
                diagnostics = {knownLimitations = {}},
                automationDiagnostics = {},
            }
            last = encodeStage("manifest", pendingManifest)

            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local package, err = api.buildPackage()
            if not package then error("build-failed:" .. tostring(err)) end

            local hasAllParts = type(package.files["RawEvidence/part-0001.json"]) == "string"
                and type(package.files["RawEvidence/part-0002.json"]) == "string"
                and type(package.files["RawEvidence/part-0003.json"]) == "string"

            print(encodeStage("compact-link-check", {
                objectInventory = package.files["ObjectInventory.json"],
                hasAllRawParts = hasAllParts,
            }))
            """
        )
        object_inventory = json.loads(payload["objectInventory"])
        self.assertNotIn("objects", object_inventory)
        self.assertTrue(payload["hasAllRawParts"])
        self.assertEqual(object_inventory["rawEvidenceReference"]["expectedPartCount"], 3)
        self.assertTrue(object_inventory["rawEvidenceReference"]["completeObjectRecordsPreserved"])

    def test_manifest_size_diagnostics_quantify_compaction_and_bloxstrike_projection(self):
        payload = run_luau_harness_json(
            """
            local partCount = 6
            local objectsPerPart = 320
            local pending = {}
            for index = 1, partCount do
                local objects = {}
                for j = 1, objectsPerPart do
                    objects[#objects + 1] = {
                        path = "Workspace.SizeFixture.Node" .. tostring(index) .. ".Leaf" .. tostring(j),
                        class = "Part",
                        category = "world",
                    }
                end
                local partPayload = {
                    scanId = "scan-size-1",
                    placeId = 292439477,
                    partIndex = index,
                    partCount = partCount,
                    scanStats = index == 1 and {complete = true, profile = "full"} or nil,
                    objects = objects,
                }
                local rawPart = encodeStage("raw-size-" .. tostring(index), partPayload)
                register_decode(rawPart, partPayload)
                pending[#pending + 1] = rawPart
            end

            pendingParts = pending
            pendingManifest = {
                gameName = "Size Fixture",
                placeId = 292439477,
                scanId = "scan-size-1",
                inspectedAt = "2026-11-17T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
                featureEvidence = {},
                featureReadiness = {},
                interactionDiagnostics = {historyTotal = 0, totalInteractionEvents = 0},
                diagnostics = {knownLimitations = {}},
                automationDiagnostics = {},
            }
            last = encodeStage("manifest", pendingManifest)

            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local package, err = api.buildPackage()
            if not package then error("build-failed:" .. tostring(err)) end

            print(encodeStage("size-check", {
                reportManifest = package.files["ReportManifest.json"],
                objectInventory = package.files["ObjectInventory.json"],
            }))
            """
        )
        manifest = json.loads(payload["reportManifest"])
        object_inventory = json.loads(payload["objectInventory"])
        diagnostics = manifest["sizeDiagnostics"]
        self.assertGreater(diagnostics["estimatedLegacyObjectInventoryBytes"], diagnostics["objectInventoryBytes"])
        self.assertGreater(diagnostics["objectInventoryByteReduction"], 0)
        self.assertGreater(diagnostics["objectInventoryReductionRatio"], 0)
        self.assertEqual(object_inventory["inventoryMode"], "ai-first-summary-with-raw-evidence-references")

        baseline_total_bytes = int(249 * 1024 * 1024)
        baseline_inventory_bytes = int(124 * 1024 * 1024)
        projected_total_bytes = baseline_total_bytes - baseline_inventory_bytes + diagnostics["objectInventoryBytes"]
        projected_reduction_bytes = baseline_total_bytes - projected_total_bytes

        self.assertLess(projected_total_bytes, baseline_total_bytes)
        self.assertGreater(projected_reduction_bytes, 50 * 1024 * 1024)


    def test_export_attaches_live_history_supplement_when_runtime_advances_post_scan(self):
        payload = run_luau_harness_json(
            """
            register_decode("base", {
                scanId = "scan-live-supplement-1",
                placeId = 292439477,
                partIndex = 1,
                partCount = 1,
                scanStats = {complete = true, profile = "full"},
                objects = {
                    {path = "Workspace.Node", class = "Part", category = "world"},
                },
            })
            pendingParts = {"base"}
            pendingManifest = {
                gameName = "Live Supplement Fixture",
                placeId = 292439477,
                scanId = "scan-live-supplement-1",
                inspectedAt = "2026-11-17T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
                featureEvidence = {},
                featureReadiness = {},
                interactionDiagnostics = {historyTotal = 0, totalInteractionEvents = 0, callbacksFired = 0},
                diagnostics = {knownLimitations = {}},
                automationDiagnostics = {},
            }
            last = encodeStage("manifest", pendingManifest)

            interactionEventCount = 2
            interactionHistory = {
                {
                    path = "LocalPlayer.Input.MouseButton1.Unknown",
                    actionKind = "pointer-activate",
                    featureCandidate = "training",
                    transactionId = "tx-live-1",
                    observedAt = "2026-11-17T00:00:01Z",
                    sequence = 1,
                },
                {
                    path = "Character.Humanoid.Jumping",
                    actionKind = "jump",
                    featureCandidate = "movement",
                    transactionId = "tx-live-2",
                    observedAt = "2026-11-17T00:00:02Z",
                    sequence = 2,
                },
            }
            observerStats.callbacksFired = 2
            observerStats.inputInteractionCallbacksFired = 2
            observerStats.objectInteractionCallbacksFired = 0
            observerStats.movementEventsObserved = 1
            observerStats.stateSnapshotCalls = 2
            observerStats.inputBindingReady = true
            observerStats.sweepCompleted = true

            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local package, err = api.buildPackage()
            if not package then error("build-failed:" .. tostring(err)) end

            print(encodeStage("live-supplement", {
                runtimeObservations = package.files["RuntimeObservations.json"],
                reportManifest = package.files["ReportManifest.json"],
            }))
            """
        )
        runtime_observations = json.loads(payload["runtimeObservations"])
        manifest = json.loads(payload["reportManifest"])

        self.assertEqual(runtime_observations["interactionCaptureSummary"]["status"], "history-captured-live-supplement")
        self.assertTrue(runtime_observations["observationFreshness"]["snapshotStaleAtExport"])
        self.assertEqual(runtime_observations["interactionHistoryLiveSupplement"]["supplementItemCount"], 2)
        self.assertEqual(runtime_observations["observerLifecycleState"], "active")
        self.assertTrue(manifest["observationFreshness"]["snapshotStaleAtExport"])
        self.assertTrue(manifest["observationFreshness"]["liveHistorySupplementApplied"])

    def test_export_classifies_passive_targeted_capture_without_supported_callbacks(self):
        payload = run_luau_harness_json(
            """
            register_decode("passive", {
                scanId = "scan-passive-targeted-1",
                placeId = 292439477,
                partIndex = 1,
                partCount = 1,
                scanStats = {complete = true, profile = "full"},
                objects = {
                    {path = "Workspace.Node", class = "Part", category = "world"},
                },
            })
            pendingParts = {"passive"}
            pendingManifest = {
                gameName = "Passive Targeted Fixture",
                placeId = 292439477,
                scanId = "scan-passive-targeted-1",
                inspectedAt = "2026-11-17T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
                featureEvidence = {},
                featureReadiness = {},
                interactionDiagnostics = {
                    historyTotal = 0,
                    totalInteractionEvents = 0,
                    callbacksFired = 0,
                    targetedCaptureTimelineEvents = {
                        {category = "match-state", observedAt = "2026-11-17T00:00:01Z"},
                        {category = "loadout-snapshot", observedAt = "2026-11-17T00:00:02Z"},
                        {category = "camera-sample", observedAt = "2026-11-17T00:00:03Z"},
                    },
                },
                diagnostics = {knownLimitations = {}},
                automationDiagnostics = {},
            }
            last = encodeStage("manifest", pendingManifest)

            observerStats.callbacksFired = 0
            observerStats.inputBindingReady = true
            observerStats.sweepCompleted = true

            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local package, err = api.buildPackage()
            if not package then error("build-failed:" .. tostring(err)) end

            print(encodeStage("passive-diagnosis", {
                runtimeObservations = package.files["RuntimeObservations.json"],
            }))
            """
        )
        runtime_observations = json.loads(payload["runtimeObservations"])
        diagnosis = runtime_observations["interactionCaptureSummary"]
        self.assertEqual(diagnosis["status"], "history-not-captured")
        self.assertEqual(
            diagnosis["likelyCause"],
            "passive-targeted-capture-without-supported-interaction-callbacks",
        )
        self.assertEqual(runtime_observations["observerLifecycleState"], "active")


    def test_runtime_canonical_records_merge_before_during_after_observations(self):
        payload = run_luau_harness_json(
            """
            register_decode("scan-part", {
                scanId = "scan-runtime-merge-1",
                placeId = 292439477,
                partIndex = 1,
                partCount = 1,
                scanStats = {complete = true, profile = "full"},
                interactionDiagnostics = {
                    totalInteractionEvents = 1,
                    historyTotal = 1,
                    callbacksFired = 1,
                    chunkedInteractionDiagnosticCollections = {"targetedCaptureTimelineEvents"},
                    targetedCaptureTimelineEventsTotal = 2,
                },
                interactionHistoryChunk = {
                    {
                        path = "Players.LocalPlayer.PlayerGui.Inventory.OpenButton",
                        actionKind = "interact",
                        featureCandidate = "inventory",
                        observedAt = "2026-11-17T00:00:02Z",
                        sequence = 2,
                        transactionId = "tx-during",
                        controlType = "GuiButton.Activated",
                    },
                },
                objects = {
                    {path = "Workspace.Node", class = "Part", category = "world"},
                },
            })
            pendingParts = {"scan-part"}
            pendingManifest = {
                gameName = "Runtime Merge Fixture",
                placeId = 292439477,
                scanId = "scan-runtime-merge-1",
                inspectedAt = "2026-11-17T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
                featureEvidence = {},
                featureReadiness = {},
                interactionDiagnostics = {historyTotal = 1, totalInteractionEvents = 1, callbacksFired = 1},
                diagnostics = {knownLimitations = {}},
                automationDiagnostics = {},
            }
            last = encodeStage("manifest", pendingManifest)

            interactionEventCount = 3
            observerStats.callbacksFired = 3
            observerStats.inputInteractionCallbacksFired = 2
            observerStats.objectInteractionCallbacksFired = 1
            observerStats.inputBindingReady = true
            observerStats.sweepCompleted = true

            interactionHistory = {
                {
                    path = "Players.LocalPlayer.PlayerGui.Training.Start",
                    actionKind = "pointer-activate",
                    featureCandidate = "training",
                    observedAt = "2026-11-17T00:00:01Z",
                    sequence = 1,
                    transactionId = "tx-before",
                    controlType = "InputBegan",
                },
                {
                    path = "Players.LocalPlayer.PlayerGui.Inventory.OpenButton",
                    actionKind = "interact",
                    featureCandidate = "inventory",
                    observedAt = "2026-11-17T00:00:02Z",
                    sequence = 2,
                    transactionId = "tx-during",
                    controlType = "GuiButton.Activated",
                },
                {
                    path = "Players.LocalPlayer.PlayerGui.Shop.BuyButton",
                    actionKind = "interact",
                    featureCandidate = "shop",
                    observedAt = "2026-11-17T00:00:03Z",
                    sequence = 3,
                    transactionId = "tx-after",
                    controlType = "GuiButton.Activated",
                },
            }

            cursorObservationHistory = {
                {cursorState = "hover", observedAt = "2026-11-17T00:00:01Z"},
            }
            playerPositionHistory = {
                {x = 0, y = 1, z = 2, observedAt = "2026-11-17T00:00:02Z"},
            }
            spatialLocationHistory = {
                {location = "spawn", observedAt = "2026-11-17T00:00:03Z"},
            }

            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local package, err = api.buildPackage()
            if not package then error("build-failed:" .. tostring(err)) end

            print(encodeStage("runtime-canonical", {
                runtimeCanonical = package.files["RawEvidence/runtime-observations-canonical.json"],
                runtimeObservations = package.files["RuntimeObservations.json"],
                reportManifest = package.files["ReportManifest.json"],
            }))
            """
        )
        runtime_canonical = json.loads(payload["runtimeCanonical"])
        runtime_observations = json.loads(payload["runtimeObservations"])
        manifest = json.loads(payload["reportManifest"])

        summary = runtime_canonical["interactionRecords"]["summary"]
        self.assertEqual(summary["mergedCount"], 3)
        self.assertEqual(summary["sharedCount"], 1)
        self.assertEqual(summary["scanSnapshotOnlyCount"], 0)
        self.assertEqual(summary["liveRetainedOnlyCount"], 2)

        passive_status = runtime_canonical["passiveRuntimeSamples"]["collectionStatus"]
        self.assertTrue(passive_status["cursorObservationHistory"]["available"])
        self.assertGreaterEqual(runtime_observations["passiveRuntimeSampleSummary"]["exportedTotal"], 1)

        self.assertEqual(manifest["inspection"]["canonicalRuntimeInteractionRecords"], 3)
        self.assertEqual(manifest["inspection"]["sharedRuntimeInteractionRecords"], 1)

    def test_repeated_build_reflects_new_runtime_observations_without_duplicate_records(self):
        payload = run_luau_harness_json(
            """
            register_decode("scan-part", {
                scanId = "scan-repeat-1",
                placeId = 292439477,
                partIndex = 1,
                partCount = 1,
                scanStats = {complete = true, profile = "full"},
                interactionDiagnostics = {totalInteractionEvents = 0, historyTotal = 0, callbacksFired = 0},
                objects = {
                    {path = "Workspace.Node", class = "Part", category = "world"},
                },
            })
            pendingParts = {"scan-part"}
            pendingManifest = {
                gameName = "Repeat Export Fixture",
                placeId = 292439477,
                scanId = "scan-repeat-1",
                inspectedAt = "2026-11-17T00:00:00Z",
                scanStats = {complete = true, profile = "full"},
                featureEvidence = {},
                featureReadiness = {},
                interactionDiagnostics = {historyTotal = 0, totalInteractionEvents = 0, callbacksFired = 0},
                diagnostics = {knownLimitations = {}},
                automationDiagnostics = {},
            }
            last = encodeStage("manifest", pendingManifest)

            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end

            interactionEventCount = 1
            observerStats.callbacksFired = 1
            observerStats.inputBindingReady = true
            observerStats.sweepCompleted = true
            interactionHistory = {
                {
                    path = "Players.LocalPlayer.PlayerGui.Shop.BuyButton",
                    actionKind = "interact",
                    featureCandidate = "shop",
                    observedAt = "2026-11-17T00:00:01Z",
                    sequence = 1,
                    transactionId = "tx-1",
                    controlType = "GuiButton.Activated",
                },
            }

            local signatureOne = api.runtimeFreshnessSignature()
            local packageOne, errOne = api.buildPackage()
            if not packageOne then error("build-one-failed:" .. tostring(errOne)) end

            interactionEventCount = 3
            observerStats.callbacksFired = 3
            interactionHistory = {
                {
                    path = "Players.LocalPlayer.PlayerGui.Shop.BuyButton",
                    actionKind = "interact",
                    featureCandidate = "shop",
                    observedAt = "2026-11-17T00:00:01Z",
                    sequence = 1,
                    transactionId = "tx-1",
                    controlType = "GuiButton.Activated",
                },
                {
                    path = "Players.LocalPlayer.PlayerGui.Shop.BuyButton",
                    actionKind = "interact",
                    featureCandidate = "shop",
                    observedAt = "2026-11-17T00:00:01Z",
                    sequence = 1,
                    transactionId = "tx-1",
                    controlType = "GuiButton.Activated",
                },
                {
                    path = "Players.LocalPlayer.PlayerGui.Inventory.OpenButton",
                    actionKind = "interact",
                    featureCandidate = "inventory",
                    observedAt = "2026-11-17T00:00:02Z",
                    sequence = 2,
                    transactionId = "tx-2",
                    controlType = "GuiButton.Activated",
                },
            }

            local signatureTwo = api.runtimeFreshnessSignature()
            local packageTwo, errTwo = api.buildPackage()
            if not packageTwo then error("build-two-failed:" .. tostring(errTwo)) end

            print(encodeStage("repeat-build", {
                signatureOne = signatureOne,
                signatureTwo = signatureTwo,
                canonicalOne = packageOne.files["RawEvidence/runtime-observations-canonical.json"],
                canonicalTwo = packageTwo.files["RawEvidence/runtime-observations-canonical.json"],
                manifestTwo = packageTwo.files["ReportManifest.json"],
            }))
            """
        )
        self.assertNotEqual(payload["signatureOne"], payload["signatureTwo"])

        canonical_one = json.loads(payload["canonicalOne"])
        canonical_two = json.loads(payload["canonicalTwo"])
        manifest_two = json.loads(payload["manifestTwo"])

        self.assertEqual(canonical_one["interactionRecords"]["summary"]["mergedCount"], 1)
        self.assertEqual(canonical_two["interactionRecords"]["summary"]["mergedCount"], 2)
        self.assertGreaterEqual(
            canonical_two["interactionRecords"]["summary"]["duplicateInputsSuppressed"],
            1,
        )
        self.assertEqual(
            manifest_two["observationFreshness"]["canonicalRuntimeMergedInteractionRecords"],
            2,
        )

    def test_target_context_attribution_requires_confirmed_gui_and_existing_feature_evidence(self):
        payload = run_luau_harness_json(
            """
            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end

            local shopsFeature, shopsSource, shopsEvidence = api.inferInputFeatureFromTargetMetadata({
                clickTargetSummary = {
                    classification = "confirmed-gui-target",
                    topmostGuiPath = "PlayerGui.ShopNewMenu.BuyButton",
                },
            })
            local ambiguousFeature, ambiguousSource = api.inferInputFeatureFromTargetMetadata({
                clickTargetSummary = {
                    classification = "ambiguous-target",
                    topmostGuiPath = "PlayerGui.ShopNewMenu.BuyButton",
                },
            })
            local unknownFeature, unknownSource = api.inferInputFeatureFromTargetMetadata({
                clickTargetSummary = {
                    classification = "confirmed-gui-target",
                    topmostGuiPath = "PlayerGui.Main.Button",
                },
            })

            print(encodeStage("attribution-fixture", {
                shopsFeature = shopsFeature,
                shopsSource = shopsSource,
                shopsEvidence = shopsEvidence,
                ambiguousFeature = ambiguousFeature,
                ambiguousSource = ambiguousSource,
                unknownFeature = unknownFeature,
                unknownSource = unknownSource,
            }))
            """
        )
        self.assertEqual(payload["shopsFeature"], "shops")
        self.assertEqual(payload["shopsSource"], "confirmed-gui-target-path")
        self.assertEqual(payload["shopsEvidence"]["targetPath"], "PlayerGui.ShopNewMenu.BuyButton")
        self.assertIsNone(payload.get("ambiguousFeature"))
        self.assertIsNone(payload.get("ambiguousSource"))
        self.assertIsNone(payload.get("unknownFeature"))
        self.assertIsNone(payload.get("unknownSource"))

    def test_privacy_filtered_ai_first_diagnostics_exclude_raw_runtime_records(self):
        payload = run_luau_harness_json(
            """
            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local summary = api.buildPrivacySafeInteractionDiagnostics({
                callbacksFired = 2,
                recentInteractions = {
                    {path = "Workspace.PlayerName.PrivateControl", featureCandidate = "shops"},
                },
                clickTargetObservations = {
                    {topmostGuiTarget = {path = "PlayerGui.PlayerName.Secret"}},
                },
                callbackAttributionBreakdown = {
                    inputCallbacksAttributed = 2,
                },
            })
            print(encodeStage("privacy-summary", summary))
            """
        )
        self.assertTrue(payload["privacyFiltered"])
        self.assertEqual(payload["callbacksFired"], 2)
        self.assertNotIn("recentInteractions", payload)
        self.assertNotIn("clickTargetObservations", payload)
        self.assertIn("recentInteractions", payload["excludedFields"])
        self.assertNotIn("PrivateControl", json.dumps(payload))

    def test_canonical_relationship_ground_truth_requires_two_known_features_in_one_transaction(self):
        payload = run_luau_harness_json(
            """
            local api = (type(_G) == "table" and _G.LycolesAiReportDebug) or LycolesAiReportDebug
            if type(api) ~= "table" then error("missing-debug-api") end
            local relationships, diagnostics = api.buildCanonicalRelationshipCandidates({
                {transactionId = "tx-1", featureCandidate = "shops"},
                {transactionId = "tx-1", featureCandidate = "inventory"},
                {transactionId = "tx-2", featureCandidate = "shops"},
                {transactionId = "tx-3", featureCandidate = "not-a-known-system"},
            }, {
                {systemId = "shops"},
                {systemId = "inventory"},
            })
            local noPairRelationships, noPairDiagnostics = api.buildCanonicalRelationshipCandidates({
                {transactionId = "tx-only", featureCandidate = "shops"},
            }, {
                {systemId = "shops"},
                {systemId = "inventory"},
            })
            print(encodeStage("relationship-fixture", {
                relationships = relationships,
                diagnostics = diagnostics,
                noPairRelationships = noPairRelationships,
                noPairDiagnostics = noPairDiagnostics,
            }))
            """
        )
        self.assertEqual(len(payload["relationships"]), 1)
        self.assertEqual(payload["relationships"][0]["fromSystem"], "inventory")
        self.assertEqual(payload["relationships"][0]["toSystem"], "shops")
        self.assertEqual(payload["relationships"][0]["sharedTransactions"], 1)
        self.assertFalse(payload["relationships"][0]["causalVerification"])
        self.assertEqual(payload["diagnostics"]["multiFeatureTransactions"], 1)
        self.assertEqual(payload["noPairDiagnostics"]["zeroRelationshipReason"], "no-shared-transaction-feature-pairs")
        self.assertIn(payload["noPairRelationships"], ({}, []))


if __name__ == "__main__":
    unittest.main()
