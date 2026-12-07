import unittest
from unittest.mock import patch, MagicMock
from portal_lab import context_graph


class ContextTests(unittest.TestCase):
    def test_real_graph_provenance(self):
        c = MagicMock()
        c.search_agent_context.return_value = {
            "ResponseMetadata": {"RequestId": "search-id"},
            "items": [
                {
                    "nodeId": "table-1",
                    "properties": {"name": {"stringValue": "metric_definitions"}},
                }
            ],
        }
        c.traverse_agent_context.return_value = {
            "ResponseMetadata": {"RequestId": "traverse-id"},
            "items": [
                {
                    "nodeId": "column-1",
                    "properties": {
                        "name": {"stringValue": "assists_per40"},
                        "description": {
                            "stringValue": "40 * assists / minutes; not APG"
                        },
                    },
                    "pathEdges": [
                        {
                            "edgeId": {"from": "table-1", "to": "column-1"},
                            "properties": {"type": {"stringValue": "HAS_COLUMN"}},
                        }
                    ],
                }
            ],
        }
        with patch.dict("os.environ", {"AWS_AGENT_CONTEXT_ID": "test-context"}), patch(
            "portal_lab.context_graph.boto3.client", return_value=c
        ):
            g = context_graph.retrieve("assists")
        self.assertEqual(g["status"], "ready")
        self.assertEqual(len(g["nodes"]), 2)
        self.assertEqual(g["edges"][0]["origin"], "aws_context")
        self.assertIn("not APG", context_graph.prompt_context(g))
        self.assertTrue(all(n["origin"] == "aws_context" for n in g["nodes"]))

    def test_multiple_routes_keep_scores_queries_and_reverse_edges(self):
        c = MagicMock()

        def search(**args):
            return {
                "ResponseMetadata": {"RequestId": args["query"]},
                "nextToken": "more",
                "items": [
                    {
                        "nodeId": "rule-1",
                        "score": 0 if args["searchType"] == "SEMANTIC" else 0.9,
                        "properties": {"definition": {"stringValue": "Strict cutoff"}},
                    }
                ],
            }

        c.search_agent_context.side_effect = search
        c.traverse_agent_context.return_value = {
            "ResponseMetadata": {"RequestId": "traverse"},
            "items": [
                {
                    "nodeId": "rule-2",
                    "depth": 1,
                    "properties": {},
                    "pathEdges": [
                        {
                            "edgeId": {"from": "rule-2", "to": "rule-1"},
                            "properties": {"edgeType": {"stringValue": "RELATED_TO"}},
                        }
                    ],
                },
                {"nodeId": "rule-1", "depth": 0, "properties": {}, "pathEdges": []},
            ],
        }
        with patch.dict("os.environ", {"AWS_AGENT_CONTEXT_ID": "test"}), patch(
            "portal_lab.context_graph.boto3.client", return_value=c
        ):
            graph = context_graph.retrieve("Which games count?")
        first, second = graph["nodes"]
        searches = [r for r in first["retrievals"] if r["kind"] == "search"]
        self.assertEqual(len(searches), 4)
        self.assertEqual(searches[0]["score"], 0)
        self.assertEqual(
            {r["purpose"] for r in searches},
            {"question", "question_rules", "rules_lookup", "definitions_lookup"},
        )
        self.assertEqual(second["retrievals"][0]["seed_id"], "rule-1")
        self.assertNotIn("score", second["retrievals"][0])
        self.assertEqual(second["retrievals"][0]["path"][0]["from"], "rule-2")
        self.assertEqual(second["retrievals"][0]["depth"], 1)
        c.traverse_agent_context.assert_called_once()
        self.assertTrue(graph["requests"][0]["has_more"])
        self.assertEqual(graph["provenance_version"], 2)
        # Prompt receives rule meaning, not the UI's audit trail.
        self.assertNotIn("retrievals", context_graph.prompt_context(graph))

    def test_failure_is_visible_without_fabricated_nodes(self):
        with patch.dict("os.environ", {"AWS_AGENT_CONTEXT_ID": "test"}), patch(
            "portal_lab.context_graph.boto3.client"
        ) as client:
            client.return_value.search_agent_context.side_effect = RuntimeError(
                "unavailable"
            )
            g = context_graph.retrieve("minutes")
        self.assertEqual(g["status"], "unavailable")
        self.assertEqual(g["nodes"], [])
        self.assertEqual(g["edges"], [])

    def test_calculations_are_not_aws_edges(self):
        g = {"nodes": [], "edges": []}
        context_graph.attach_evidence(
            g,
            "snapshot",
            {"player_id": "p", "date": "2024-04-10"},
            {
                "player": {"name": "Player"},
                "stats": {"games": 32},
                "ranking": {"rank": 49},
            },
        )
        self.assertEqual(g["edges"], [])
        self.assertEqual(g["calculations"][0]["origin"], "application_tool")


if __name__ == "__main__":
    unittest.main()
