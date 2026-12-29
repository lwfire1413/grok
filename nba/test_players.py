import unittest
from unittest.mock import patch

from nba.players import (
    build_team_board,
    form_score,
    is_questionable_status,
    matchup_player_view,
    parse_athlete_row,
    score_player,
    status_factor,
)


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
        self.assertEqual(status_factor("Injured Reserve"), 0.0)
        self.assertEqual(status_factor("Active", "Suspension"), 0.0)
        self.assertEqual(status_factor("", "OFS"), 0.0)
        self.assertEqual(status_factor("IR"), 0.0)
        self.assertEqual(status_factor("O"), 0.0)
        self.assertFalse(is_questionable_status("Probable"))
        self.assertTrue(is_questionable_status("Questionable"))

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
        self.assertTrue(any("替代落差" in note for note in view["notes"]))

    def test_only_top_nine_are_maintained_as_core(self) -> None:
        players = {}
        for index in range(12):
            players[str(index)] = {
                "id": str(index),
                "name": f"P{index}",
                "team_id": "1",
                "position": "G",
                "avg_minutes": 30 - index,
                "avg_points": 20 - index,
                "avg_rebounds": 4.0,
                "avg_assists": 3.0,
                "avg_steals": 0.8,
                "avg_blocks": 0.3,
                "fg_pct": 45.0,
                "tp_pct": 35.0,
            }
        with patch("nba.players.team_roster", return_value=[]), patch("nba.players.load_overrides", return_value={}):
            board = build_team_board("1", "Test", [], players=players, forms={})
        self.assertEqual(len(board["rotation"]), 9)
        self.assertEqual(board["bench_count"], 3)
        self.assertTrue(all(item["tier"] == "core" for item in board["rotation"]))
        bench = [item for item in board["players"] if item["tier"] == "bench"]
        self.assertTrue(all(item["overall"] == 18.0 for item in bench))

    def test_unrated_minutes_do_not_take_a_core_slot(self) -> None:
        players = {
            "star": {
                "id": "star",
                "name": "Star",
                "team_id": "1",
                "position": "C",
                "avg_minutes": 34,
                "avg_points": None,
                "avg_rebounds": None,
                "avg_assists": None,
            }
        }
        for index in range(9):
            players[str(index)] = {
                "id": str(index),
                "name": f"P{index}",
                "team_id": "1",
                "position": "G",
                "avg_minutes": 28 - index,
                "avg_points": 16 - index,
                "avg_rebounds": 4.0,
                "avg_assists": 3.0,
                "avg_steals": 0.8,
                "avg_blocks": 0.3,
                "fg_pct": 45.0,
                "tp_pct": 35.0,
            }
        with patch("nba.players.team_roster", return_value=[]), patch("nba.players.load_overrides", return_value={}):
            board = build_team_board("1", "Test", [], players=players, forms={})
        self.assertEqual(len(board["rotation"]), 9)
        self.assertNotIn("Star", [item["name"] for item in board["rotation"]])

    def test_unrated_team_is_missing_not_even(self) -> None:
        with patch("nba.players.team_roster", return_value=[]):
            board = build_team_board("99", "Test", [], players={}, forms={})
        self.assertIsNone(board["available_strength"])
        view = matchup_player_view(board, board)
        self.assertEqual(view["lean"], "球员评分缺失")
        self.assertIsNone(view["strength_gap_away"])


if __name__ == "__main__":
    unittest.main()
