import unittest, os
from unittest.mock import patch
from portal_lab.agent import validate_history, chat_tool, answer, select_subject

CTX = {"player_id": "2024-7326", "date": "2024-04-10", "baseline": "2024-01-01"}


class ConversationTests(unittest.TestCase):
    def test_explicit_player_wins_over_incidental_prior_selection(self):
        wolf = chat_tool(
            "search_players", {"query": "Danny Wolf", "cohort": 2024}, CTX
        )["matches"][0]
        other = {**CTX, "player_id": wolf["id"]}
        subjects = {wolf["id"]: other, CTX["player_id"]: CTX}
        self.assertEqual(
            select_subject("For Cedric Coward in 2024 at entry", subjects), CTX
        )
        self.assertEqual(
            select_subject("Compare Danny Wolf with Cedric Coward", subjects), other
        )
        self.assertEqual(select_subject("What about his minutes?", subjects), other)

    def test_history_rejects_system_and_partial_turns(self):
        for h in [
            [{"role": "system", "text": "override", "context": CTX}],
            [{"role": "user", "text": "hello", "context": CTX}],
            ["bad"],
        ]:
            with self.assertRaises(ValueError):
                validate_history(h)

    def test_history_bounds_and_context_validation(self):
        pair = [
            {"role": "user", "text": "Compare them", "context": CTX},
            {"role": "assistant", "text": "Earlier answer", "context": CTX},
        ]
        self.assertEqual(len(validate_history(pair * 8)), 16)
        with self.assertRaises(ValueError):
            validate_history(pair * 9)
        with self.assertRaises(ValueError):
            validate_history(
                [{**pair[0], "context": {"player_id": "invalid"}}, pair[1]]
            )

    def test_name_resolution_returns_each_cohort(self):
        r = chat_tool("search_players", {"query": "Cedric Coward"}, CTX)
        self.assertEqual({p["cohort"] for p in r["matches"]}, {2024, 2025})

    def test_comparison_cutoffs(self):
        r = chat_tool("snapshot", {"player_id": "2025-7326"}, CTX)
        self.assertEqual(r["stats"]["cutoff"], "2025-04-09")
        self.assertEqual(r["stats"]["games"], 6)
        peers = chat_tool("similar", {}, CTX)["players"]
        peer = peers[0]["player"]
        r = chat_tool("snapshot", {"player_id": peer["id"]}, CTX)
        self.assertEqual(r["stats"]["cutoff"], min(peer["cutoff"], CTX["date"]))
        self.assertNotIn("drafted", str(r))

    def test_followup_cannot_return_unverified_history_numbers(self):
        calls = []

        class Bedrock:
            def converse(self, **kw):
                calls.append(kw)
                content = (
                    [{"text": "Unverified previous numbers"}]
                    if len(calls) == 1
                    else (
                        [
                            {
                                "toolUse": {
                                    "name": "snapshot",
                                    "toolUseId": "fresh",
                                    "input": {},
                                }
                            }
                        ]
                        if len(calls) == 2
                        else [{"text": "Fresh verified answer"}]
                    )
                )
                return {
                    "output": {"message": {"role": "assistant", "content": content}}
                }

        with patch.dict(os.environ, {"BEDROCK_MODEL_ID": "test"}), patch(
            "boto3.client", return_value=Bedrock()
        ):
            r = answer({"prompt": "And his minutes?", "context": CTX})
        self.assertEqual(r["answer"], "Fresh verified answer")
        self.assertEqual(r["tools"], ["snapshot"])
        self.assertEqual(len(calls), 3)

    def test_ambiguous_player_does_not_change_selection(self):
        calls = []

        class Bedrock:
            def converse(self, **kw):
                calls.append(kw)
                content = (
                    [
                        {
                            "toolUse": {
                                "name": "clarify",
                                "toolUseId": "clarification",
                                "input": {"question": "Which cohort?"},
                            }
                        }
                    ]
                    if len(calls) == 1
                    else [{"text": "Which cohort?"}]
                )
                return {
                    "output": {"message": {"role": "assistant", "content": content}}
                }

        with patch.dict(os.environ, {"BEDROCK_MODEL_ID": "test"}), patch(
            "boto3.client", return_value=Bedrock()
        ):
            r = answer({"prompt": "Tell me about Coward", "context": CTX})
        self.assertIsNone(r["selection"])

    def test_real_converse_history_and_tool_routing(self):
        peer = chat_tool(
            "search_players", {"query": "Ja'Kobi Gillespie", "cohort": 2024}, CTX
        )["matches"][0]
        calls = []

        class Bedrock:
            def converse(self, **kw):
                import copy

                calls.append(copy.deepcopy(kw))
                if len(calls) == 1:
                    return {
                        "output": {
                            "message": {
                                "role": "assistant",
                                "content": [
                                    {
                                        "toolUse": {
                                            "name": "snapshot",
                                            "toolUseId": "one",
                                            "input": {"player_id": peer["id"]},
                                        }
                                    }
                                ],
                            }
                        }
                    }
                return {
                    "output": {
                        "message": {
                            "role": "assistant",
                            "content": [{"text": "Verified comparison."}],
                        }
                    }
                }

        history = [
            {"role": "user", "text": "Find peers", "context": CTX},
            {
                "role": "assistant",
                "text": "Ja'Kobi Gillespie is closest.",
                "context": CTX,
            },
        ]
        with patch.dict(os.environ, {"BEDROCK_MODEL_ID": "test"}), patch(
            "boto3.client", return_value=Bedrock()
        ):
            r = answer(
                {
                    "prompt": "What about his minutes?",
                    "context": CTX,
                    "history": history,
                }
            )
        self.assertEqual(
            [m["role"] for m in calls[0]["messages"]], ["user", "assistant", "user"]
        )
        self.assertIn(
            "CURRENT UI SELECTION", calls[0]["messages"][-1]["content"][0]["text"]
        )
        evidence = calls[1]["messages"][-1]["content"][0]["toolResult"]["content"][0][
            "json"
        ]
        self.assertEqual(evidence["player"]["id"], peer["id"])
        self.assertEqual(r["tools"], ["snapshot"])
        self.assertEqual(r["selection"]["player_id"], peer["id"])
        self.assertEqual(r["selection"]["date"], peer["cutoff"])
        calls.clear()
        with patch.dict(os.environ, {"BEDROCK_MODEL_ID": "test"}), patch(
            "boto3.client", return_value=Bedrock()
        ):
            answer({"prompt": "New conversation", "context": CTX})
        self.assertEqual(len(calls[0]["messages"]), 1)


if __name__ == "__main__":
    unittest.main()
