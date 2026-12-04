import pathlib
import subprocess
import tempfile
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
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
            print(package.summaryObjectCount, package.summaryPartCount, package.summarySystemCount)
            """
        )
        parts = out.split()
        self.assertEqual(parts[0], "4")
        self.assertEqual(parts[1], "2")
        self.assertEqual(parts[2], "1")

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
        self.assertIn("\t1216", out)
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

if __name__ == "__main__":
    unittest.main()
