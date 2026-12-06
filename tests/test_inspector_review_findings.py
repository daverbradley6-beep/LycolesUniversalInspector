import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "LycolesUniversalInspector.lua").read_text(encoding="utf-8")


class InspectorReviewFindingTests(unittest.TestCase):
    def test_dynamic_queues_are_bounded_and_report_loss(self):
        self.assertIn("maxPendingChangeQueue = 3000", SOURCE)
        self.assertIn("maxPendingWatchQueue = 3000", SOURCE)
        self.assertIn("enforceEvidenceQueueBounds = function(reason)", SOURCE)
        self.assertIn("changeQueueDropped=0", SOURCE)
        self.assertIn("watchQueueDropped=0", SOURCE)
        self.assertIn("evidenceLossPossible=true", SOURCE)
        self.assertIn("Bounded dynamic observation queues evicted records", SOURCE)
        self.assertIn('enforceEvidenceQueueBounds("heartbeat")', SOURCE)

    def test_auto_send_remains_disabled_by_default(self):
        self.assertIn("local autoSend = false", SOURCE)

    def test_dynamic_scan_ordinal_is_defined_and_old_reference_removed(self):
        self.assertIn("dynamicInstanceOrdinal=0", SOURCE)
        self.assertIn("scanOrdinal = uploadState.dynamicInstanceOrdinal", SOURCE)
        self.assertNotIn("scanOrdinal = nextInstanceId", SOURCE)

    def test_scan_summary_uses_real_lua_newline_escapes(self):
        start = SOURCE.index('            setOutputText(\n                "Game: "')
        end = SOURCE.index('            refreshGeneratedHandoff("Scan complete")', start)
        block = SOURCE[start:end]
        self.assertIn(r'"\nPlaceId:', block)
        self.assertNotIn(r'"\\nPlaceId:', block)

    def test_player_gui_signal_cache_has_event_invalidation_and_diagnostics(self):
        self.assertIn("spatialZoneContextCache.guiSignalCache", SOURCE)
        self.assertIn("guiSignalCacheBuilds", SOURCE)
        self.assertIn("guiSignalCacheHits", SOURCE)
        self.assertIn("guiSignalCacheInvalidations", SOURCE)
        self.assertIn("playerGui.DescendantAdded:Connect(invalidateGuiSignalCache)", SOURCE)
        self.assertIn("playerGui.DescendantRemoving:Connect(invalidateGuiSignalCache)", SOURCE)

    def test_supported_gui_hit_testing_uses_player_gui_not_user_input_service(self):
        self.assertIn("return playerGui:GetGuiObjectsAtPosition(variant.x,variant.y)", SOURCE)
        self.assertNotIn("UserInputService:GetGuiObjectsAtPosition", SOURCE)


    def test_targeted_entities_use_report_local_pseudonyms(self):
        self.assertIn("entityPseudonyms = {}", SOURCE)
        self.assertIn('pseudonym = "local-player"', SOURCE)
        self.assertIn('pseudonym = "entity-" .. tostring(session.stats.nextEntityPseudonym)', SOURCE)
        self.assertNotIn("player = other.Name", SOURCE)
        self.assertNotIn("userId = other.UserId", SOURCE)


if __name__ == "__main__":
    unittest.main()

