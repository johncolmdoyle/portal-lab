"""Gateway dispatch tests use the real engine and synthetic invocation metadata."""

from types import SimpleNamespace
import unittest
from portal_lab.tools import handler


class GatewayToolTests(unittest.TestCase):
    def context(self, name):
        return SimpleNamespace(
            client_context=SimpleNamespace(
                custom={"bedrockAgentCoreToolName": "analysis___" + name}
            )
        )

    def test_search_is_case_insensitive_cohort_scoped_and_excludes_outcomes(self):
        result = handler(
            {"query": "  cedric coward ", "cohort": 2024},
            self.context("search_players"),
        )
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["matches"][0]["id"], "2024-7326")
        self.assertNotIn("drafted", result["matches"][0])

    def test_unknown_tool_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unknown tool"):
            handler({}, self.context("delete_player"))

    def test_gateway_metadata_selects_tool_not_payload(self):
        result = handler(
            {"action": "delete_player", "player_id": "2024-7326", "date": "2024-04-10"},
            self.context("snapshot"),
        )
        self.assertEqual(result["stats"]["minutes"], 975)

    def test_empty_search_is_rejected(self):
        with self.assertRaises(ValueError):
            handler({"query": "   "}, self.context("search_players"))
