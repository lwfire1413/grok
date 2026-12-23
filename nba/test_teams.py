import unittest

from nba.teams import chinese_name, localize_text, matches_query, present_game, resolve_abbr


class TeamNameTests(unittest.TestCase):
    def test_chinese_from_abbr_and_english(self) -> None:
        self.assertEqual(chinese_name({"abbr": "TOR", "name": "Toronto Raptors"}), "猛龙")
        self.assertEqual(chinese_name("Boston Celtics"), "凯尔特人")
        self.assertEqual(resolve_abbr("GSW"), "GS")
        self.assertEqual(resolve_abbr("勇士"), "GS")

    def test_search_accepts_chinese_english_and_abbr(self) -> None:
        game = {
            "away": {"abbr": "POR", "name": "Portland Trail Blazers"},
            "home": {"abbr": "BOS", "name": "Boston Celtics"},
        }
        self.assertTrue(matches_query(game, "开拓者"))
        self.assertTrue(matches_query(game, "Celtics"))
        self.assertTrue(matches_query(game, "BOS"))
        self.assertFalse(matches_query(game, "湖人"))

    def test_present_game_keeps_english_and_shows_chinese(self) -> None:
        presented = present_game({
            "away": {"abbr": "TOR", "name": "Toronto Raptors"},
            "home": {"abbr": "WSH", "name": "Washington Wizards"},
            "injuries": [{"team": "Toronto Raptors", "player": "Scottie Barnes", "status": "Out"}],
            "pregame": {"reasons": ["Toronto Raptors 近10场估算 ORtg 111.4"], "teams": {"away": {"name": "Toronto Raptors"}, "home": {"name": "Washington Wizards"}}},
        })
        self.assertEqual(presented["away"]["name"], "Toronto Raptors")
        self.assertEqual(presented["away"]["name_zh"], "猛龙")
        self.assertEqual(presented["injuries"][0]["team"], "猛龙")
        self.assertEqual(presented["injuries"][0]["status"], "缺阵")
        self.assertIn("猛龙", presented["pregame"]["reasons"][0])
        self.assertEqual(localize_text("Washington Wizards"), "奇才")


if __name__ == "__main__":
    unittest.main()
