import unittest

from football.analyze import analyze_match
from football.odds import american_to_decimal, implied_probs


def sample_match() -> dict:
    return {
        "id": "1",
        "league": "eng.1",
        "league_name": "英超",
        "kickoff": "2026-12-19T12:30Z",
        "state": "pre",
        "status": "Scheduled",
        "venue": "Test Ground",
        "summary_ok": True,
        "source": "https://example.test/scoreboard",
        "home": {"id": "10", "name": "Home FC", "score": "0", "record": "6-7-2"},
        "away": {"id": "20", "name": "Away FC", "score": "0", "record": "6-4-5"},
        "odds_board": {},
        "summary": {
            "odds": [
                {
                    "provider": {"name": "PublicBook"},
                    "overUnder": 2.5,
                    "moneyline": {
                        "home": {"open": {"odds": "-130"}, "close": {"odds": "+100"}},
                        "draw": {"open": {"odds": "+310"}, "close": {"odds": "+275"}},
                        "away": {"open": {"odds": "+295"}, "close": {"odds": "+250"}},
                    },
                    "total": {
                        "over": {"open": {"line": "o3.5"}, "close": {"line": "o2.5"}},
                    },
                    "pointSpread": {
                        "home": {"open": {"line": "-0.5"}, "close": {"line": "-0.5"}},
                    },
                }
            ],
            "lastFiveGames": [
                {
                    "team": {"id": "10"},
                    "events": [
                        {"gameResult": "W", "homeTeamId": "10", "awayTeamId": "99", "homeTeamScore": "2", "awayTeamScore": "0", "score": "2-0", "opponent": {"displayName": "X"}},
                        {"gameResult": "D", "homeTeamId": "88", "awayTeamId": "10", "homeTeamScore": "1", "awayTeamScore": "1", "score": "1-1", "opponent": {"displayName": "Y"}},
                    ],
                },
                {
                    "team": {"id": "20"},
                    "events": [
                        {"gameResult": "L", "homeTeamId": "20", "awayTeamId": "77", "homeTeamScore": "0", "awayTeamScore": "1", "score": "0-1", "opponent": {"displayName": "Z"}},
                        {"gameResult": "W", "homeTeamId": "66", "awayTeamId": "20", "homeTeamScore": "0", "awayTeamScore": "2", "score": "0-2", "opponent": {"displayName": "Q"}},
                    ],
                },
            ],
            "standings": {
                "groups": [
                    {
                        "standings": {
                            "entries": [
                                {"team": "Home FC", "stats": [{"name": "rank", "displayValue": "8"}, {"name": "points", "displayValue": "22"}]},
                                {"team": "Away FC", "stats": [{"name": "rank", "displayValue": "11"}, {"name": "points", "displayValue": "18"}]},
                            ]
                        }
                    }
                ]
            },
            "rosters": [],
            "news": {"articles": [{"headline": "Home FC name squad"}]},
        },
    }


class OddsTests(unittest.TestCase):
    def test_american_conversion(self):
        self.assertAlmostEqual(american_to_decimal("+100"), 2.0)
        self.assertAlmostEqual(american_to_decimal("-200"), 1.5)

    def test_implied_probs_sum_to_one(self):
        probs = implied_probs(2.0, 3.5, 3.8)
        self.assertIsNotNone(probs)
        self.assertAlmostEqual(sum(probs.values()), 1.0, places=6)


class AnalyzeTests(unittest.TestCase):
    def test_analysis_has_steps_and_missing_xg(self):
        result = analyze_match(sample_match())
        self.assertEqual(len(result["steps"]), 15)
        self.assertTrue(any("xG" in item for item in result["missing"]))
        self.assertIn("主", result["steps"][6]["text"])
        self.assertEqual(result["market"]["provider"], "PublicBook")
        self.assertIsNotNone(result["market"]["probs"])
        self.assertNotEqual(result["steps"][12]["text"], result["steps"][13]["text"])

    def test_finished_match_leads_with_score(self):
        match = sample_match()
        match["state"] = "post"
        match["completed"] = True
        match["home"]["score"] = "2"
        match["away"]["score"] = "0"
        result = analyze_match(match)
        self.assertIn("比赛已结束", result["conclusion"]["text"])
        self.assertIn("2 : 0", result["conclusion"]["text"])

    def test_live_match_keeps_current_score(self):
        from football.analyze import facts_text

        text = facts_text(
            {
                "league_name": "英超",
                "kickoff": "2026-12-19T15:00Z",
                "status": "In Progress",
                "state": "in",
                "completed": False,
                "home": {"name": "Home FC", "score": "1", "record": "1-0-0"},
                "away": {"name": "Away FC", "score": "0", "record": "0-0-1"},
            },
            None,
            None,
        )
        self.assertIn("比分 1 : 0", text)

    def test_draw_favorite_is_not_labeled_away(self):
        from football.analyze import alignment_text

        text = alignment_text(
            {"probs": {"home": 0.28, "draw": 0.40, "away": 0.32}},
            {"ppg": 1.2},
            {"ppg": 1.1},
        )
        self.assertIn("价格偏向平局", text)
        self.assertNotIn("价格偏向客队", text)

    def test_null_first_odds_uses_later_provider(self):
        match = sample_match()
        usable = match["summary"]["odds"][0]
        match["summary"]["odds"] = [None, usable]
        result = analyze_match(match)
        self.assertEqual(result["market"]["provider"], "PublicBook")
        self.assertIsNotNone(result["market"]["probs"])

    def test_form_warning_reason_matches_trigger(self):
        result = analyze_match(sample_match())
        form = next(item for item in result["traps"] if item["id"] == "FORM")
        self.assertEqual(form["hit"], "未触发")
        self.assertNotIn("主胜价格仍偏低", form["reason"])

    def test_our_lean_does_not_copy_the_price(self):
        match = sample_match()
        # Make the away side clearly stronger on recent results, while the price still favors home.
        match["summary"]["lastFiveGames"][0]["events"] = [
            {"gameResult": "L", "homeTeamId": "10", "awayTeamId": "99", "homeTeamScore": "0", "awayTeamScore": "2", "score": "0-2", "opponent": {"displayName": "X"}},
            {"gameResult": "L", "homeTeamId": "88", "awayTeamId": "10", "homeTeamScore": "3", "awayTeamScore": "0", "score": "3-0", "opponent": {"displayName": "Y"}},
        ]
        match["summary"]["lastFiveGames"][1]["events"] = [
            {"gameResult": "W", "homeTeamId": "20", "awayTeamId": "77", "homeTeamScore": "2", "awayTeamScore": "0", "score": "2-0", "opponent": {"displayName": "Z"}},
            {"gameResult": "W", "homeTeamId": "66", "awayTeamId": "20", "homeTeamScore": "0", "awayTeamScore": "3", "score": "0-3", "opponent": {"displayName": "Q"}},
        ]
        result = analyze_match(match)
        self.assertEqual(result["conclusion"]["lean"], "客队方向")
        self.assertEqual(result["conclusion"]["market_lean"], "主队方向")

    def test_cheap_home_drift_is_flagged(self):
        match = sample_match()
        # close +100 is decimal 2.00, outside 1.80-1.95, so force a cheap price that drifted up
        match["summary"]["odds"][0]["moneyline"]["home"]["open"] = {"odds": "-120"}
        match["summary"]["odds"][0]["moneyline"]["home"]["close"] = {"odds": "-110"}
        result = analyze_match(match)
        r5 = next(item for item in result["traps"] if item["id"] == "R5")
        self.assertEqual(r5["hit"], "触发")


if __name__ == "__main__":
    unittest.main()
