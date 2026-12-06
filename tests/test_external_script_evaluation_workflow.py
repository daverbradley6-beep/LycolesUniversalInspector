import importlib.util
import os
import pathlib
import tempfile
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
PKG_SPEC = importlib.util.spec_from_file_location(
    "independent_ai_generation_package",
    ROOT / "tools" / "independent_ai_generation_package.py",
)
PKG = importlib.util.module_from_spec(PKG_SPEC)
PKG_SPEC.loader.exec_module(PKG)

EVAL_SPEC = importlib.util.spec_from_file_location(
    "external_script_evaluation_workflow",
    ROOT / "tools" / "external_script_evaluation_workflow.py",
)
EVAL = importlib.util.module_from_spec(EVAL_SPEC)
EVAL_SPEC.loader.exec_module(EVAL)

LUAU_CANDIDATES = (
    pathlib.Path(os.environ["LUAU_BIN"]) if os.environ.get("LUAU_BIN") else None,
    ROOT / "build" / "luau-0.744" / "luau",
    pathlib.Path("/tmp/luau-0.744/luau"),
)
LUAU = next((candidate for candidate in LUAU_CANDIDATES if isinstance(candidate, pathlib.Path) and candidate.is_file()), None)


@unittest.skipUnless(LUAU is not None, "official Luau runtime not installed")
class ExternalScriptEvaluationWorkflowTests(unittest.TestCase):
    def test_external_script_workflow_returns_structured_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            packages = root / "packages"
            PKG.build_packages(packages, architecture_id="resource-management")
            package_dir = packages / "resource-management"

            script = root / "candidate.lua"
            script.write_text(
                "\n".join([
                    "local rewards = workspace:WaitForChild('Rewards')",
                    "local daily = rewards:WaitForChild('Daily')",
                    "local prompt = daily:WaitForChild('ClaimPrompt')",
                    "local state = workspace:WaitForChild('RuntimeState'):WaitForChild('Data_DailyClaims')",
                    "prompt.Triggered:Connect(function()",
                    "  state.Value = state.Value + 1",
                    "end)",
                ]) + "\n",
                encoding="utf-8",
            )

            result = EVAL.evaluate_external_script(script, package_dir, LUAU)
            self.assertEqual(result["schemaVersion"], "30.6.external-script-evaluation.1")
            self.assertIn("functionalCorrectness", result)
            self.assertIn("acceptance", result)
            self.assertIn("syntaxCompatibility", result)
            self.assertIn("reliability", result)
            self.assertIn("securityPrivacy", result)
            self.assertIn("performance", result)
            self.assertIn("unsupportedAssumptions", result)
            self.assertIn("defects", result)
            self.assertIn("revisionPackage", result)
            self.assertIn("negativeExamples", result)
            self.assertTrue(result["negativeExamples"].get("placeholderDetected"))
            self.assertTrue(result["negativeExamples"].get("fabricatedSuccessDetected"))


if __name__ == "__main__":
    unittest.main()
