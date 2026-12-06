import pathlib
import subprocess
import tempfile
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SOURCE_PATH = ROOT / "LycolesUniversalInspector.lua"
SOURCE_TEXT = SOURCE_PATH.read_text(encoding="utf-8")
LUAU_BIN = ROOT / "build" / "luau-0.744" / "luau"


def extract_block(start_token: str, end_token: str) -> str:
    start = SOURCE_TEXT.find(start_token)
    end = SOURCE_TEXT.find(end_token)
    if start < 0 or end < 0 or end <= start:
        raise AssertionError(f"missing marker block: {start_token}..{end_token}")
    return SOURCE_TEXT[start:end + len(end_token)]


def run_luau(script: str) -> str:
    with tempfile.NamedTemporaryFile("w", suffix=".luau", delete=False) as tmp:
        tmp.write(script)
        path = pathlib.Path(tmp.name)
    try:
        proc = subprocess.run(
            [str(LUAU_BIN), str(path)],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        if proc.returncode != 0:
            raise AssertionError(
                f"luau runtime failed\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
            )
        return proc.stdout.strip()
    finally:
        path.unlink(missing_ok=True)

def extract_between(start_token: str, end_token: str) -> str:
    start = SOURCE_TEXT.find(start_token)
    end = SOURCE_TEXT.find(end_token, start)
    if start < 0 or end < 0 or end <= start:
        raise AssertionError(f"missing marker region: {start_token}..{end_token}")
    return SOURCE_TEXT[start:end]


@unittest.skipUnless(LUAU_BIN.is_file(), "luau runtime binary unavailable")
class InspectorRuntimeDiagnosticsTests(unittest.TestCase):
    def test_runtime_diagnostics_collect_stage_and_failure_entries(self):
        diagnostics_block = extract_block("-- RUNTIME_DIAGNOSTICS_BEGIN", "-- RUNTIME_DIAGNOSTICS_END")
        harness = textwrap.dedent(
            f"""
            local __env = {{}}
            function getgenv()
                return __env
            end
            {diagnostics_block}
            pushRuntimeStage("gui-created", "panel")
            pushRuntimeFailure("collecting", "scan exploded")
            local payload = getgenv().LycolesInspectorDiagnostics()
            print(payload.lastStage, payload.lastFailure.stage, tostring(#payload.stages), tostring(#payload.failures))
            """
        )
        out = run_luau(harness)
        parts = out.split()
        self.assertGreaterEqual(len(parts), 4)
        self.assertEqual(parts[0], "gui-created")
        self.assertEqual(parts[1], "collecting")
        self.assertEqual(parts[2], "2")
        self.assertEqual(parts[3], "1")

    def test_runtime_diagnostics_stage_history_is_bounded(self):
        diagnostics_block = extract_block("-- RUNTIME_DIAGNOSTICS_BEGIN", "-- RUNTIME_DIAGNOSTICS_END")
        harness = textwrap.dedent(
            f"""
            local __env = {{}}
            function getgenv()
                return __env
            end
            {diagnostics_block}
            for i=1,140 do
                pushRuntimeStage("s-" .. tostring(i), "")
            end
            local payload = getgenv().LycolesInspectorDiagnostics()
            print(tostring(#payload.stages), payload.stages[1].stage, payload.stages[#payload.stages].stage)
            """
        )
        out = run_luau(harness)
        parts = out.split()
        self.assertEqual(parts[0], "120")
        self.assertEqual(parts[1], "s-21")
        self.assertEqual(parts[2], "s-140")


@unittest.skipUnless(LUAU_BIN.is_file(), "luau runtime binary unavailable")
class InspectorOutputRuntimeTests(unittest.TestCase):
    def _build_harness(self, body: str) -> str:
        diagnostics_block = extract_block("-- RUNTIME_DIAGNOSTICS_BEGIN", "-- RUNTIME_DIAGNOSTICS_END")
        output_apply_block = extract_between(
            "local function estimateOutputLineCount(text, availableWidth)",
            'local config = create("Frame", {',
        )
        output_render_block = extract_between(
            "WORKFLOW_HELPERS.renderInspectorOutput = function()",
            "downloadAiReport.Size = UDim2.fromOffset(236, 38)",
        )
        return textwrap.dedent(
            f"""
            local __env = {{}}
            function getgenv()
                return __env
            end
            local task = {{
                defer = function(fn) fn() end,
                spawn = function(_) end,
                wait = function(_) end,
            }}
            local Vector2 = {{
                new = function(x, y)
                    return {{X = x, Y = y}}
                end,
            }}
            local UDim2 = {{
                new = function(_, xOffset, _, yOffset)
                    return {{X = {{Offset = xOffset or 0}}, Y = {{Offset = yOffset or 0}}}}
                end,
                fromOffset = function(x, y)
                    return {{X = {{Offset = x or 0}}, Y = {{Offset = y or 0}}}}
                end,
            }}
            {diagnostics_block}
            local WORKFLOW_HELPERS = {{}}
            local output = {{
                CanvasPosition = {{X = 0, Y = 500}},
                AbsoluteSize = {{X = 220, Y = 100}},
                CanvasSize = {{Y = {{Offset = 600}}}},
                Parent = true,
            }}
            local outputText = {{Text = "", TextSize = 12, TextBounds = {{Y = 0}}, Size = {{Y = {{Offset = 0}}}}}}
            local status = {{Text = "Ready"}}
            local scan = {{}}
            local Color3 = {{
                fromRGB = function() return {{}} end,
            }}
            local uploadState = {{
                inspectionActive = false,
                dynamicInstanceOrdinal = 42,
                queueDiagnostics = {{
                    changeQueueDropped = 0,
                    watchQueueDropped = 0,
                    evidenceLossPossible = false,
                }},
            }}
            local interactionObserveEnabled = true
            local observerStats = {{
                inputBindingReady = true,
                sweepCompleted = true,
                lastSweepError = nil,
                callbacksFired = 3,
                activationCount = 2,
            }}
            local running = false
            local uploading = false
            local watchCount = 5
            local changeCount = 4
            local watchUploaded = 2
            local changeUploaded = 1
            local watchSkippedCharacters = 0
            local pendingObservationEvents = 1
            local interactionHistory = {{{{id = 1}}, {{id = 2}}}}
            local attributedInteractionCount = 1
            local unattributedInteractionCount = 1
            local aiReportExportState = {{
                inProgress = false,
                lastStage = nil,
                lastDeliveryMode = nil,
                lastArtifactPath = nil,
            }}
            local pendingParts = nil
            local function uploadAttemptStage()
                return "not-attempted"
            end
            WORKFLOW_HELPERS.inputQueueLength = function()
                return 3
            end
            {output_apply_block}
            {output_render_block}
            {body}
            """
        )

    def test_output_text_populates_and_updates_from_runtime_events(self):
        harness = self._build_harness(
            """
            print(outputText.Text:find("Inspector Output", 1, true) and "yes" or "no")
            setOutputText("Line one\\nLine two")
            print(outputText.Text:find("Latest report details:", 1, true) and "yes" or "no")
            print(outputText.Text:find("Line one", 1, true) and outputText.Text:find("Line two", 1, true) and "yes" or "no")
            print((outputText.Size and outputText.Size.Y and (outputText.Size.Y.Offset or 0) > 0) and "yes" or "no")
            print((output.CanvasSize and output.CanvasSize.Y and outputText.Size and outputText.Size.Y and (output.CanvasSize.Y.Offset or 0) >= (outputText.Size.Y.Offset or 0)) and "yes" or "no")
            pushRuntimeStage("scan-started", "manual")
            print(outputText.Text:find("scan-started", 1, true) and "yes" or "no")
            pushRuntimeFailure("collecting", "boom")
            print(outputText.Text:find("Last error: collecting :: boom", 1, true) and "yes" or "no")
            """
        )
        out = run_luau(harness).splitlines()
        self.assertEqual(out, ["yes", "yes", "yes", "yes", "yes", "yes", "yes"])

    def test_output_scroll_follows_only_when_viewport_is_at_bottom(self):
        harness = self._build_harness(
            """
            output.AbsoluteSize = {X = 140, Y = 60}
            output.CanvasPosition = {X = 0, Y = 999}
            local longText = "scroll behavior validation line that wraps repeatedly and should overflow the viewport width"
            WORKFLOW_HELPERS.applyOutputText(longText)
            local bottomY = output.CanvasPosition.Y
            local expectedBottom = math.max(0, (output.CanvasSize.Y.Offset or 0) - (output.AbsoluteSize.Y or 0))
            print((bottomY == expectedBottom) and "yes" or "no")
            output.CanvasPosition = {X = 0, Y = 0}
            WORKFLOW_HELPERS.applyOutputText(longText)
            print((output.CanvasPosition.Y == 0) and "yes" or "no")
            """
        )
        out = run_luau(harness).splitlines()
        self.assertEqual(out, ["yes", "yes"])

    def test_output_layout_reflows_when_viewport_width_changes(self):
        harness = self._build_harness(
            """
            output.AbsoluteSize = {X = 160, Y = 100}
            setOutputText("This is a long inspector output line that should wrap when the viewport is narrow and reflow when expanded.")
            local narrowHeight = (outputText.Size and outputText.Size.Y and outputText.Size.Y.Offset) or 0
            output.AbsoluteSize = {X = 420, Y = 100}
            if runtimeDiagnostics.outputRender then runtimeDiagnostics.outputRender() end
            local wideHeight = (outputText.Size and outputText.Size.Y and outputText.Size.Y.Offset) or 0
            print((narrowHeight > wideHeight) and "yes" or "no")
            """
        )
        out = run_luau(harness).splitlines()
        self.assertEqual(out, ["yes"])


class InspectorBootOrderingTests(unittest.TestCase):
    def test_workflow_helpers_declared_before_scan_context_helpers(self):
        decl = SOURCE_TEXT.find("local WORKFLOW_HELPERS = {}")
        helper = SOURCE_TEXT.find("-- SCAN_CONTEXT_HELPERS_BEGIN")
        self.assertGreaterEqual(decl, 0)
        self.assertGreaterEqual(helper, 0)
        self.assertLess(decl, helper)
        self.assertEqual(SOURCE_TEXT.count("local WORKFLOW_HELPERS = {}"), 1)


if __name__ == "__main__":
    unittest.main()
