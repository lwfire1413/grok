import unittest

from nba.recommendation import (
    build_recommendation,
    compute_red_lights,
    player_point_adjustment,
)
from nba.review import market_clv, odds_market_snapshot


class RecommendationTests(unittest.TestCase):
    def test_player_adjustment_from_missing_strength(self):
        view = {
            "away": {"missing_strength": 40.0, "team": "Away"},
            "home": {"missing_strength": 0.0, "team": "Home"},
            "strength_gap_away": 30.0,
        }
        away_d, home_d, _, notes = player_point_adjustment(view)
        self.assertLess(away_d, 0)
        self.assertLess(home_d, 0)
        self.assertTrue(notes)

    def test_red_light_sync_movement(self):
        lights = compute_red_lights(
            player_view=None,
            odds={
                "spread_home_open": 3.0,
                "spread_home_close": -1.0,
                "total_open": 218.0,
                "total_close": 225.0,
            },
            away_rest={"b2b": True},
            home_rest={"b2b": False},
            away_class={"skeleton": [], "rotation": []},
            home_class={"skeleton": [], "rotation": []},
        )
        by_id = {item["id"]: item for item in lights}
        self.assertTrue(by_id["line_sync"]["active"])
        self.assertTrue(by_id["away_b2b"]["active"])

    def test_build_recommendation_clear_pick(self):
        model = {
            "ready": True,
            "total_view": "大球",
            "side_view": "主队",
            "total_edge": 4.0,
            "spread_edge": 2.0,
            "market_total": 220.0,
        }
        odds = {
            "total_close": 220.0,
            "over_close_odds": 1.9,
            "under_close_odds": 1.9,
            "spread_home_close": -3.5,
            "spread_home_close_odds": 1.91,
        }
        rec = build_recommendation(
            model=model,
            odds=odds,
            main_direction="大球",
            side_view="主队",
            action="轻仓",
            confidence="中",
            scenarios={"frozen": False},
            player_view=None,
            red_lights=[],
            waiting_official=False,
            home_name="Home",
            away_name="Away",
        )
        self.assertIn(rec["decision_state"], {"明确推荐", "条件单"})
        self.assertEqual(rec["pick_market"], "大小球")
        self.assertGreaterEqual(rec["pick_odds"], 1.5)

    def test_market_clv_note(self):
        locked = {"main_direction": "小球", "odds": {"total_close": 225.0}}
        closing = {"total_close": 222.0}
        review = market_clv(locked, closing)
        self.assertEqual(review["total_move"], -3.0)
        self.assertIn("有利", review["clv_note"])
        snap = odds_market_snapshot({"odds": {"total_close": 221.0}, "recommendation": {"best_pick": "小球 221.0"}})
        self.assertEqual(snap["total_close"], 221.0)
        self.assertEqual(snap["best_pick"], "小球 221.0")


if __name__ == "__main__":
    unittest.main()