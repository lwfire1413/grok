import unittest

from nba.pregame import classify_skeleton
from nba.scenarios import build_scenarios, questionable_skeleton


class ScenarioTests(unittest.TestCase):
    def test_questionable_center_freezes_and_splits_scenarios(self) -> None:
        away = {"avg_possessions": 100, "ortg": 112, "drtg": 110}
        home = {"avg_possessions": 100, "ortg": 114, "drtg": 108}
        away_class = {
            "skeleton": [{"player": "Star Center", "position": "C", "is_questionable": True, "is_skeleton": True, "is_out": False, "starter": True}],
            "rotation": [],
        }
        home_class = {"skeleton": [], "rotation": []}
        self.assertEqual(len(questionable_skeleton(away_class)), 1)
        scenarios = build_scenarios(
            away,
            home,
            {},
            {},
            away_class,
            home_class,
            {"total_close": 220.5, "spread_home_close": -2.5},
            [],
            [],
            {},
            {},
            {},
            {},
        )
        self.assertTrue(scenarios["frozen"])
        self.assertEqual(scenarios["players"], ["Star Center"])
        self.assertIsNotNone(scenarios["if_play"]["model_total"])
        self.assertLess(scenarios["if_out"]["model_total"], scenarios["if_play"]["model_total"])

    def test_doubtful_skeleton_is_treated_as_unconfirmed(self) -> None:
        group = {
            "skeleton": [{"player": "Star Guard", "position": "G", "is_questionable": True, "is_skeleton": True, "starter": True}],
            "rotation": [],
        }
        self.assertEqual(questionable_skeleton(group)[0]["player"], "Star Guard")
        classified = classify_skeleton(
            [{"player": "Star Guard", "position": "G", "status": "Doubtful", "fantasy_status": "Doubtful"}],
            {"leading_playmaker": "Star Guard"},
            {},
        )
        self.assertTrue(classified["skeleton"][0]["is_questionable"])


if __name__ == "__main__":
    unittest.main()
