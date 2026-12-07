import unittest, json, math, datetime
from unittest.mock import patch
from portal_lab import engine
from portal_lab.agent import invoke


class AnalysisTests(unittest.TestCase):
    def test_manifest_cutoff_and_duplicates(self):
        count = 0
        for p in engine.PLAYERS.values():
            ids = set()
            for g in p["games"]:
                self.assertLess(g["date"], p["cutoff"])
                self.assertNotIn(g["id"], ids)
                ids.add(g["id"])
                count += 1
        self.assertEqual(count, 60246)

    def test_entry_snapshot_known_player(self):
        r = engine.snapshot("2024-7326", "2024-04-10")
        self.assertEqual(r["stats"]["games"], 32)
        self.assertEqual(r["stats"]["minutes"], 975)
        self.assertAlmostEqual(r["stats"]["mpg"], 975 / 32)

    def test_same_day_game_excluded(self):
        p = engine.player("2024-7326")
        g = p["games"][0]
        s = engine.stats(p, g["date"])
        self.assertEqual(s["games"], 0)
        day = (
            datetime.date.fromisoformat(g["date"]) + datetime.timedelta(days=1)
        ).isoformat()
        self.assertEqual(engine.stats(p, day)["games"], 1)

    def test_future_input_clamped_for_all_metrics(self):
        self.assertEqual(
            engine.snapshot("2024-7326", "2030-01-01"),
            engine.snapshot("2024-7326", "2024-04-10"),
        )

    def test_score_contributions_sum(self):
        for pid in list(engine.PLAYERS)[::101]:
            p = engine.player(pid)
            r = engine.explain(pid, p["cutoff"], f'{p["cohort"]}-01-01')
            m = engine.MODELS[p["fold"]]
            expected = engine.logit(p, r["after"]["stats"], m) - engine.logit(
                p, r["before"]["stats"], m
            )
            self.assertAlmostEqual(
                sum(c["delta_log_odds"] for c in r["contributions"]),
                expected,
                places=10,
            )

    def test_repeat_athlete_same_fold(self):
        folds = {}
        for p in engine.PLAYERS.values():
            if p["athlete_id"] in folds:
                self.assertEqual(folds[p["athlete_id"]], p["fold"])
            folds[p["athlete_id"]] = p["fold"]

    def test_no_outcomes_in_tools(self):
        for action in ["snapshot", "similar", "explain", "overview"]:
            r = engine.dispatch(
                action,
                {
                    "player_id": "2024-7326",
                    "date": "2024-04-10",
                    "baseline": "2024-01-01",
                },
            )
            self.assertNotIn('"drafted"', json.dumps(r))

    def test_comparables_use_same_cutoff(self):
        r = engine.similar("2024-7326", "2024-01-01")
        self.assertEqual(len(r["players"]), 5)
        for q in r["players"]:
            self.assertLess(q["stats"]["last_game"], "2024-01-01")
            self.assertNotEqual(q["player"]["id"], "2024-7326")
            self.assertEqual(q["player"]["cohort"], 2024)

    def test_no_games_or_small_sample(self):
        self.assertEqual(engine.similar("2024-7326", "2023-11-01")["players"], [])
        self.assertEqual(
            engine.snapshot("2025-7326", "2025-04-09")["stats"]["games"], 6
        )

    def test_invalid_args(self):
        self.assertIn(
            "error",
            invoke(
                {
                    "action": "snapshot",
                    "args": {"player_id": "bad", "date": "2024-01-01"},
                }
            ),
        )
        self.assertIn(
            "error",
            invoke(
                {
                    "action": "snapshot",
                    "args": {"player_id": "2024-7326", "date": "not-date"},
                }
            ),
        )

    def test_guided_agent_calls_real_tools(self):
        with patch.dict("os.environ", {"BEDROCK_MODEL_ID": ""}):
            r = invoke(
                {
                    "action": "chat",
                    "prompt": "Why did the ranking change?",
                    "context": {
                        "player_id": "2024-7326",
                        "date": "2024-04-10",
                        "baseline": "2024-01-01",
                    },
                }
            )
            self.assertEqual(r["mode"], "local-tools")
            self.assertEqual(r["tools"], ["explain"])
            self.assertIn("rank 112 to 49", r["answer"])

    def test_prompt_type_rejected(self):
        self.assertIn(
            "error", invoke({"action": "chat", "prompt": ["bad"], "context": {}})
        )


if __name__ == "__main__":
    unittest.main()
