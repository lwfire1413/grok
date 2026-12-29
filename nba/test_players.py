import unittest

from nba.players import form_score, matchup_player_view, parse_athlete_row, score_player, status_factor


class PlayerScoreTests(unittest.TestCase):
    def test_star_scores_higher_than_bench(self) -> None:
        star = score_player({
            "avg_points": 28.0,
            "avg_assists": 6.0,
            "avg_rebounds": 8.0,
            "avg_steals": 1.2,
            "avg_blocks": 0.8,
            "fg_pct": 48.0,
            "tp_pct": 37.0,
            "avg_minutes": 34.0,
        })
        bench = score_player({
            "avg_points": 6.0,
            "avg_assists": 1.0,
            "avg_rebounds": 2.0,
            "avg_steals": 0.4,
            "avg_blocks": 0.2,
            "fg_pct": 42.0,
            "tp_pct": 33.0,
            "avg_minutes": 14.0,
        })
        self.assertGreater(star["overall"], bench["overall"])

    def test_out_player_has_zero_status_factor(self) -> None:
        self.assertEqual(status_factor("Out"), 0.0)
        self.assertEqual(status_factor("Questionable"), 0.55)

    def test_hot_form_raises_form_score(self) -> None:
        self.assertGreater(form_score(18.0, 24.0), form_score(18.0, 14.0))

    def test_parse_uses_shared_category_names(self) -> None:
        row = {
            "athlete": {"id": "1", "displayName": "Star", "teamId": "13", "position": {"abbreviation": "G"}},
            "categories": [{"name": "offensive", "values": [30.0, 8.0]}],
        }
        parsed = parse_athlete_row(row, {"offensive": ["avgPoints", "avgAssists"]})
        self.assertEqual(parsed["avg_points"], 30.0)
        self.assertEqual(parsed["team_id"], "13")

    def test_missing_strength_changes_lean(self) -> None:
        view = matchup_player_view(
            {"available_strength": 420.0, "missing_strength": 0, "questionable": []},
            {"available_strength": 360.0, "missing_strength": 80.0, "questionable": ["Star"]},
        )
        self.assertEqual(view["lean"], "客队可用阵容更强")
        self.assertTrue(any("主队确认缺阵" in note for note in view["notes"]))


if __name__ == "__main__":
    unittest.main()
