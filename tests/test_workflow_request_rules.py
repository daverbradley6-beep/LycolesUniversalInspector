import json
import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from workflow_request_rules import (  # noqa: E402
    RULES_SCHEMA_VERSION,
    load_request_rules,
)


class WorkflowRequestRulesTests(unittest.TestCase):
    def test_default_rules_load_expected_fields(self):
        rules = load_request_rules()
        self.assertEqual(rules["schemaVersion"], RULES_SCHEMA_VERSION)
        self.assertTrue(rules["stopWords"])
        self.assertTrue(rules["tokenAliases"])
        self.assertIn("claim", rules["claimTerms"])
        self.assertIn("combat", rules["combatRequestTokens"])

    def test_custom_rules_override_selected_fields(self):
        payload = {
            "schemaVersion": RULES_SCHEMA_VERSION,
            "version": "test-rules.1",
            "stopWords": ["alpha", "beta"],
            "tokenAliases": {"hatching": "spawn"},
            "automaticRequestTokens": ["loop"],
            "claimTerms": ["redeem"],
            "gameplayTerms": ["craft"],
        }
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "rules.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            rules = load_request_rules(path)
        self.assertEqual(rules["version"], "test-rules.1")
        self.assertEqual(rules["stopWords"], {"alpha", "beta"})
        self.assertEqual(rules["tokenAliases"], {"hatching": "spawn"})
        self.assertEqual(rules["automaticRequestTokens"], {"loop"})
        self.assertEqual(rules["claimTerms"], {"redeem"})
        self.assertEqual(rules["gameplayTerms"], {"craft"})

    def test_invalid_schema_falls_back_to_defaults(self):
        payload = {
            "schemaVersion": "invalid",
            "stopWords": ["x"],
            "tokenAliases": {"a": "b"},
        }
        with tempfile.TemporaryDirectory() as temp:
            path = pathlib.Path(temp) / "rules.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            rules = load_request_rules(path)
        self.assertEqual(rules["version"], "builtin-default")
        self.assertNotEqual(rules["stopWords"], {"x"})


if __name__ == "__main__":
    unittest.main()
