import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from controlled_egg_autofarm import discovery as wrapper_discovery  # noqa: E402
from harness_packs import list_packs, load_pack  # noqa: E402


class HarnessPackTests(unittest.TestCase):
    def test_pack_registry_lists_optional_domain_pack(self):
        packs = list_packs()
        self.assertIn("egg_autofarm", packs)
        self.assertTrue(packs["egg_autofarm"].get("optional"))

    def test_egg_autofarm_pack_loads_and_exports_expected_entrypoints(self):
        pack = load_pack("egg_autofarm")
        self.assertTrue(callable(getattr(pack, "discovery", None)))
        self.assertTrue(callable(getattr(pack, "execute", None)))
        self.assertTrue(callable(getattr(pack, "canonical", None)))

    def test_wrapper_discovery_delegates_to_optional_pack(self):
        payload = wrapper_discovery(292439477)
        self.assertEqual(payload["schemaVersion"], "111.action-capabilities.1")
        self.assertIn("eggHatching", payload)
        self.assertTrue(payload["eggHatching"]["automaticSingleTrialReady"])


if __name__ == "__main__":
    unittest.main()
