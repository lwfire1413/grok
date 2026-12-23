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

    def test_short_abbr_does_not_match_unrelated_city(self) -> None:
        kings = {"away": {"abbr": "SAC", "name": "Sacramento Kings"}, "home": {"abbr": "BOS", "name": "Boston Celtics"}}
        hawks = {"away": {"abbr": "ATL", "name": "Atlanta Hawks"}, "home": {"abbr": "MIA", "name": "Miami Heat"}}
        spurs = {"away": {"abbr": "SA", "name": "San Antonio Spurs"}, "home": {"abbr": "BKN", "name": "Brooklyn Nets"}}
        lakers = {"away": {"abbr": "DEN", "name": "Denver Nuggets"}, "home": {"abbr": "LAL", "name": "Los Angeles Lakers"}}
        self.assertFalse(matches_query(kings, "SA"))
        self.assertTrue(matches_query(spurs, "SA"))
        self.assertFalse(matches_query(hawks, "LA"))
        self.assertTrue(matches_query(lakers, "LA"))
        self.assertTrue(matches_query(spurs, "马刺"))
        sixers = {"away": {"abbr": "PHI", "name": "Philadelphia 76ers"}, "home": {"abbr": "BOS", "name": "Boston Celtics"}}
        suns = {"away": {"abbr": "PHX", "name": "Phoenix Suns"}, "home": {"abbr": "DEN", "name": "Denver Nuggets"}}
        self.assertTrue(matches_query(sixers, "76"))
        self.assertTrue(matches_query(suns, "sun"))
        celtics = {"away": {"abbr": "BOS", "name": "Boston Celtics"}, "home": {"abbr": "NY", "name": "New York Knicks"}}
        self.assertTrue(matches_query(celtics, "cel"))
        self.assertFalse(matches_query(suns, "cel"))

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
