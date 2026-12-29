import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from nba import pregame
from nba.model import decide_total, project_matchup
from nba.pregame import (
    american_to_decimal,
    cached_metrics_ready,
    classify_skeleton,
    estimate_possessions,
    evaluate_game,
    in_bottom,
    interior_core_out,
    is_unavailable,
    league_metrics,
    metrics_incomplete,
    over_rate,
    parse_line,
    parse_made_attempted,
    parse_odds,
    rest_info,
)


class PregameTests(unittest.TestCase):
    def test_parse_helpers(self):
        self.assertEqual(parse_made_attempted("34-76"), (34.0, 76.0))
        self.assertEqual(parse_line("o221.5"), 221.5)
        self.assertEqual(parse_line("+1.5"), 1.5)
        self.assertAlmostEqual(american_to_decimal("-110"), 1.9090909, places=6)
        self.assertEqual(american_to_decimal("+120"), 2.2)

    def test_possession_formula(self):
        self.assertAlmostEqual(estimate_possessions(80, 10, 12, 20), 90.8)

    def test_rest_info_uses_eastern_slate_day(self):
        recent = {
            "last_game_date": "2026-12-22T03:00:00+00:00",
            "games": [{"date": "2026-12-22T03:00:00+00:00"}],
        }
        tipoff = datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc)
        info = rest_info(recent, tipoff)
        self.assertEqual(info["rest_days"], 0)
        self.assertTrue(info["b2b"])

    def test_over_rate(self):
        games = [{"total": 230}, {"total": 210}, {"total": 225}]
        self.assertAlmostEqual(over_rate(games, 220.5), 2 / 3)

    def test_classify_skeleton(self):
        injuries = [
            {"player": "Star Guard", "position": "G", "status": "Out", "fantasy_status": "OUT"},
            {"player": "Bench Wing", "position": "F", "status": "Day-To-Day", "fantasy_status": "GTD"},
        ]
        leaders = {"leading_scorer": "Star Guard", "leading_playmaker": "Star Guard"}
        players = {"Star Guard": {"starter": True}}
        result = classify_skeleton(injuries, leaders, players)
        self.assertEqual(result["skeleton"][0]["player"], "Star Guard")
        self.assertEqual(result["rotation"][0]["player"], "Bench Wing")

    def test_parse_odds_reads_open_and_close(self):
        summary = {
            "pickcenter": [{
                "provider": {"name": "DraftKings"},
                "spread": -1.5,
                "overUnder": 221.5,
                "pointSpread": {"home": {"open": {"line": "+1.5", "odds": "-117"}, "close": {"line": "-1.5", "odds": "-103"}}},
                "total": {
                    "over": {"open": {"line": "o218.5", "odds": "-111"}, "close": {"line": "o221.5", "odds": "-108"}},
                    "under": {"open": {"line": "u218.5", "odds": "-109"}, "close": {"line": "u221.5", "odds": "-112"}},
                },
                "moneyline": {"home": {"open": {"odds": "-104"}, "close": {"odds": "-112"}}},
            }]
        }
        odds = parse_odds(summary)
        self.assertEqual(odds["provider"], "DraftKings")
        self.assertEqual(odds["spread_home_open"], 1.5)
        self.assertEqual(odds["spread_home_close"], -1.5)
        self.assertEqual(odds["total_open"], 218.5)
        self.assertEqual(odds["total_close"], 221.5)

    def test_pickem_zero_is_kept(self):
        odds = parse_odds({"pickcenter": [{"pointSpread": {"home": {"close": {"line": "0"}}}}]})
        self.assertEqual(odds["spread_home_close"], 0.0)

    def test_missing_rank_does_not_count_as_worst(self):
        self.assertFalse(in_bottom({}, "drtg", 5))
        self.assertFalse(in_bottom({"drtg_rank": 28, "drtg_rank_pool": 20}, "drtg", 5))
        self.assertTrue(in_bottom({"drtg_rank": 28, "drtg_rank_pool": 30}, "drtg", 5))

    def test_injured_reserve_counts_as_out(self):
        self.assertTrue(is_unavailable("injured reserve", ""))
        self.assertTrue(is_unavailable("suspension", ""))

    def test_three_in_four_uses_three_day_lookback(self):
        recent = {
            "last_game_date": "2026-12-21T00:00:00+00:00",
            "games": [
                {"date": "2026-12-18T00:00:00+00:00"},
                {"date": "2026-12-21T00:00:00+00:00"},
            ],
        }
        tipoff = datetime(2026, 12, 22, 0, 0, tzinfo=timezone.utc)
        self.assertFalse(rest_info(recent, tipoff)["three_in_four"])

    def test_missing_total_keeps_watch(self):
        game = {
            "tipoff": "2026-12-23T00:00Z",
            "away": {"name": "Away"},
            "home": {"name": "Home"},
        }
        away = {"team": "Away", "games": [{"total": 240}] * 10, "ortg": 110, "drtg": 110, "drtg_rank": 28, "ortg_rank": 20, "avg_possessions_rank": 5}
        home = {"team": "Home", "games": [{"total": 240}] * 10, "ortg": 110, "drtg": 110, "drtg_rank": 10, "ortg_rank": 10, "avg_possessions_rank": 5}
        result = evaluate_game(game, away, home, {"pickcenter": [], "injuries": [], "leaders": [], "boxscore": {}})
        self.assertEqual(result["main_direction"], "观望")
        self.assertEqual(result["action"], "观望")
        self.assertTrue(any("盘口缺失" in item for item in result["risks"]))

    def test_failed_metrics_are_incomplete(self):
        self.assertTrue(metrics_incomplete({"error": "timeout"}))
        self.assertTrue(metrics_incomplete({"games_played": 10, "box_games": 0}))
        self.assertFalse(metrics_incomplete({"games_played": 10, "box_games": 8, "ortg": 110}))

    def test_fresh_metrics_cache_survives_team_list_failure(self):
        now = datetime(2026, 12, 22, 13, 0, tzinfo=timezone.utc)
        cached = {
            str(index): {"team_id": str(index), "games_played": 10, "box_games": 8, "ortg": 110.0}
            for index in range(30)
        }
        original = dict(pregame._METRICS_CACHE)
        pregame._METRICS_CACHE["at"] = now - timedelta(seconds=30)
        pregame._METRICS_CACHE["teams"] = cached
        try:
            self.assertEqual(len(cached_metrics_ready(now) or {}), 30)
            with patch("nba.pregame.league_teams", side_effect=TimeoutError("teams down")):
                self.assertEqual(len(league_metrics(now)), 30)
        finally:
            pregame._METRICS_CACHE.clear()
            pregame._METRICS_CACHE.update(original)

    def test_model_edge_needs_structure_support(self):
        model = project_matchup(
            {"avg_possessions": 100, "ortg": 118, "drtg": 110},
            {"avg_possessions": 100, "ortg": 116, "drtg": 108},
            {},
            {},
            {"skeleton": []},
            {"skeleton": []},
            {"total_close": 220.5, "spread_home_close": -2.5},
        )
        self.assertTrue(model["ready"])
        self.assertAlmostEqual(model["model_total"], 226.0)
        self.assertEqual(model["total_view"], "大球")
        supported = decide_total(model, ["一方防守效率倒数前5"], [])
        self.assertEqual(supported["main_direction"], "大球")
        unsupported = decide_total(model, [], [])
        self.assertEqual(unsupported["main_direction"], "大球")
        self.assertEqual(unsupported["action"], "观察")
        stacked = project_matchup(
            {"avg_possessions": 100, "ortg": 110, "drtg": 110},
            {"avg_possessions": 100, "ortg": 110, "drtg": 110},
            {},
            {},
            {"skeleton": [
                {"player": "Backup Center", "position": "C", "is_out": True, "starter": False},
                {"player": "Starter Center", "position": "C", "is_out": True, "starter": True},
            ]},
            {"skeleton": []},
            {"total_close": 220.5, "spread_home_close": 0},
        )
        self.assertAlmostEqual(stacked["away_pts"], 104.75)
        self.assertAlmostEqual(stacked["model_total"], 216.0)

    def test_interior_core_out_requires_center(self):
        group = {"skeleton": [{"position": "G", "is_out": True}], "rotation": [{"position": "C", "is_out": True}]}
        self.assertTrue(interior_core_out(group))
        self.assertFalse(interior_core_out({"skeleton": [{"position": "G", "is_out": True}], "rotation": []}))


if __name__ == "__main__":
    unittest.main()
