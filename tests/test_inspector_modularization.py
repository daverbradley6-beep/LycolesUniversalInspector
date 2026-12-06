import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
MODULE_WORKSPACE = ROOT / "inspector_modules" / "current"

from inspector_modularization import (  # noqa: E402
    DEFAULT_LAYOUT,
    DEFAULT_SOURCE,
    _load_layout,
    bundle_modules,
    compute_slices,
    export_modules,
)


class InspectorModularizationTests(unittest.TestCase):
    def test_layout_declares_expected_module_categories(self):
        layout = _load_layout(DEFAULT_LAYOUT)
        categories = {entry["category"] for entry in layout["modules"]}
        self.assertIn("gui-rendering-lifecycle", categories)
        self.assertIn("static-inspection", categories)
        self.assertIn("runtime-observation", categories)
        self.assertIn("evidence-processing", categories)
        self.assertIn("report-construction", categories)
        self.assertIn("report-export", categories)
        self.assertIn("diagnostics", categories)
        self.assertIn("shared-utilities", categories)

    def test_slice_plan_covers_entire_file_without_gaps(self):
        source_text = DEFAULT_SOURCE.read_text(encoding="utf-8")
        layout = _load_layout(DEFAULT_LAYOUT)
        slices = compute_slices(source_text, layout)
        self.assertGreater(len(slices), 5)
        self.assertEqual(slices[0].start, 0)
        self.assertEqual(slices[-1].end, len(source_text))
        for left, right in zip(slices, slices[1:]):
            self.assertEqual(left.end, right.start)

    def test_export_and_bundle_roundtrip_is_byte_exact(self):
        source_text = DEFAULT_SOURCE.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as temp:
            root = pathlib.Path(temp)
            modules_dir = root / "modules"
            output_path = root / "LycolesUniversalInspector.lua"
            manifest = export_modules(DEFAULT_SOURCE, DEFAULT_LAYOUT, modules_dir)
            self.assertEqual(manifest["moduleCount"], len(manifest["modules"]))
            self.assertTrue((modules_dir / "manifest.json").is_file())
            result = bundle_modules(modules_dir, output_path, DEFAULT_SOURCE)
            rebuilt = output_path.read_text(encoding="utf-8")
        self.assertEqual(rebuilt, source_text)
        self.assertTrue(result["sourceMatch"])

    def test_export_manifest_is_machine_readable(self):
        with tempfile.TemporaryDirectory() as temp:
            modules_dir = pathlib.Path(temp) / "modules"
            export_modules(DEFAULT_SOURCE, DEFAULT_LAYOUT, modules_dir)
            payload = json.loads((modules_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(payload["schemaVersion"], "30.6.inspector-modularization-manifest.1")
        self.assertEqual(payload["source"], "LycolesUniversalInspector.lua")
        self.assertEqual(payload["layout"], "tools/inspector_modularization_layout.json")

    def test_committed_module_workspace_rebundles_exactly(self):
        self.assertTrue((MODULE_WORKSPACE / "manifest.json").is_file())
        with tempfile.TemporaryDirectory() as temp:
            output = pathlib.Path(temp) / "LycolesUniversalInspector.lua"
            result = bundle_modules(MODULE_WORKSPACE, output, DEFAULT_SOURCE)
            rebuilt = output.read_text(encoding="utf-8")
        self.assertTrue(result["sourceMatch"])
        self.assertEqual(rebuilt, DEFAULT_SOURCE.read_text(encoding="utf-8"))



if __name__ == "__main__":
    unittest.main()
