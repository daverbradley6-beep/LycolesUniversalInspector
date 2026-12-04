import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKER = (ROOT / "receiver" / "cloudflare-worker.js").read_text(encoding="utf-8")


class ReceiverWorkerDownloadTests(unittest.TestCase):
    def test_download_route_exists(self):
        self.assertIn('if(p.length===4 && p[3]==="download")', WORKER)
        self.assertIn('buildDownloadArtifact(env,p[2],meta)', WORKER)
        self.assertIn('"content-disposition":"attachment; filename=\\"Lycoles_AI_Report_"+p[2]+".json\\""', WORKER)

    def test_download_payload_includes_complete_artifact_fields(self):
        self.assertIn('schemaVersion: "30.6.ai-report-browser-download.1"', WORKER)
        self.assertIn('"AI_Instructions.md": instructions', WORKER)
        self.assertIn('"ReportManifest.json"] = JSON.stringify(reportManifest)', WORKER)
        self.assertIn('files["RawEvidence/part-" + padPart(i) + ".json"] = partBodies[i - 1];', WORKER)


if __name__ == "__main__":
    unittest.main()
