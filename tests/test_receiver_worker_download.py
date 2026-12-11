import pathlib
import re
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKER_PATH = ROOT / "receiver" / "cloudflare-worker.js"
BASELINE_PATH = ROOT / "receiver" / "cloudflare-worker-v2.16.0.js"
WORKER = WORKER_PATH.read_text(encoding="utf-8")
BASELINE = BASELINE_PATH.read_text(encoding="utf-8")


class ReceiverWorkerDownloadTests(unittest.TestCase):
    def test_baseline_copy_exists_and_matches_v2_16_identity(self):
        self.assertTrue(BASELINE_PATH.exists())
        self.assertIn('const VERSION = "2.16.0";', BASELINE)
        self.assertIn('const MCP_VERSION = "2025-03-26";', BASELINE)

    def test_kv_storage_architecture_preserved(self):
        self.assertIn('function reportKey(id)', WORKER)
        self.assertIn('return "report:" + id;', WORKER)
        self.assertIn('function scanMetaKey(scanId)', WORKER)
        self.assertIn('return "scanmeta:" + scanId;', WORKER)
        self.assertIn('function scanPartKey(scanId, index)', WORKER)
        self.assertIn('return "scanpart:" + scanId + ":" + index;', WORKER)

    def test_mcp_version_and_tool_count_preserved(self):
        self.assertIn('const VERSION = "2.16.0";', WORKER)
        self.assertIn('const MCP_VERSION = "2025-03-26";', WORKER)

        names = re.findall(r'name:\s+"([a-z_]+)"', WORKER)
        expected = {
            "get_game_mechanics",
            "get_configuration_summary",
            "get_remote_summary",
            "get_system_analysis",
            "get_scan_diagnostics",
            "get_inspector_capabilities",
            "get_gameplay_summary",
            "search_full_scan",
            "list_reports",
            "get_report",
            "list_scans",
            "find_objects",
            "get_scan_parts",
            "get_scan",
        }
        self.assertTrue(expected.issubset(set(names)))
        self.assertIn('toolCount: tools.length', WORKER)

    def test_additive_scan_download_routes_present(self):
        self.assertIn('action === "metadata"', WORKER)
        self.assertIn('action === "integrity"', WORKER)
        self.assertIn('action === "manifest"', WORKER)
        self.assertIn('action === "download"', WORKER)
        self.assertIn('action.match(/^part-(\\d+)$/)', WORKER)
        self.assertIn('buildDownloadArtifact(', WORKER)
        self.assertIn('createDownloadLauncher(', WORKER)
        self.assertIn('"attachment; filename=\\"Lycoles_AI_Report_" +', WORKER)

    def test_download_payload_contract_fields_present(self):
        self.assertIn('const MAX_DOWNLOAD_ARTIFACT_BYTES = 32 * 1024 * 1024;', WORKER)
        self.assertIn('schemaVersion: "30.6.ai-report-browser-download.1"', WORKER)
        self.assertIn('schemaVersion: "30.6.ai-report-package.1"', WORKER)
        self.assertIn('"AI_Instructions.md"', WORKER)
        self.assertIn('"GameOverview.md"', WORKER)
        self.assertIn('"GameplaySystems.json"', WORKER)
        self.assertIn('"ObjectInventory.json"', WORKER)
        self.assertIn('"RuntimeObservations.json"', WORKER)
        self.assertIn('"CapabilityAssessment.json"', WORKER)
        self.assertIn('"InspectionLimitations.md"', WORKER)
        self.assertIn('"ReportManifest.json"', WORKER)
        self.assertIn('"RawEvidence/manifest.json"', WORKER)
        self.assertIn('"Download artifact exceeds receiver response size budget"', WORKER)



    def test_tokenized_launcher_security_routes_present(self):
        self.assertIn('const DOWNLOAD_TICKET_TTL = 60 * 30;', WORKER)
        self.assertIn('const DOWNLOAD_CHUNK_PARTS = 25;', WORKER)
        self.assertIn('function downloadTicketKey(token)', WORKER)
        self.assertIn('return "downloadticket:" + token;', WORKER)
        self.assertIn('/public/ai-report-download/', WORKER)
        self.assertIn('"30.6.ai-report-browser-download-launcher.1"', WORKER)
        self.assertIn('"30.6.ai-report-browser-download-chunk.1"', WORKER)
        self.assertIn('"30.6.ai-report-browser-download-launcher-manifest.1"', WORKER)

if __name__ == "__main__":
    unittest.main()
