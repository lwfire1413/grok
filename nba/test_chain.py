import unittest
from datetime import datetime

from nba.live import evaluate_live
from nba.odds_history import movement, snapshot_from_odds
from nba.official_injuries import display_name, injuries_for_matchup, latest_report_url, parse_words
from nba.review import classify_error, settle_direction


class ChainTests(unittest.TestCase):
    def test_latest_report_url_uses_clock_time(self):
        html = """
        <a href="https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-12-22_12_45AM.pdf"></a>
        <a href="https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-12-22_07_45AM.pdf"></a>
        """
        stamp, url = latest_report_url(html)
        self.assertEqual(stamp, datetime(2026, 12, 22, 7, 45))
        self.assertTrue(url.endswith("07_45AM.pdf"))

    def test_parse_words_reads_player_status(self):
        pages = [[
            {"text": "12/22/2026", "x0": 24, "top": 129},
            {"text": "07:00(ET)", "x0": 120, "top": 129},
            {"text": "TOR@WAS", "x0": 200, "top": 129},
            {"text": "TorontoRaptors", "x0": 265, "top": 129},
            {"text": "Poeltl,Jakob", "x0": 425, "top": 129},
            {"text": "Questionable", "x0": 586, "top": 129},
            {"text": "Injury/Illness-RightObliqueStrain", "x0": 667, "top": 129},
        ]]
        rows = parse_words(pages)
        self.assertEqual(rows[0]["player"], "Jakob Poeltl")
        self.assertEqual(rows[0]["status"], "Questionable")
        self.assertEqual(rows[0]["matchup"], "TOR@WAS")

    def test_display_name(self):
        self.assertEqual(display_name("Jackson-Davis,Trayce"), "Trayce Jackson-Davis")

    def test_matchup_maps_espn_wizards_abbr(self):
        report = {"rows": [{"matchup": "TOR@WAS", "player": "Jakob Poeltl", "status": "Questionable"}]}
        rows = injuries_for_matchup(report, "TOR", "WSH")
        self.assertEqual(len(rows), 1)

    def test_odds_movement(self):
        rows = [
            snapshot_from_odds({"provider": "DraftKings", "total_close": 218.5, "spread_home_close": 1.5}, "t1"),
            snapshot_from_odds({"provider": "DraftKings", "total_close": 221.5, "spread_home_close": -1.5}, "t2"),
        ]
        move = movement(rows)
        self.assertEqual(move["snapshots"], 2)
        self.assertEqual(move["total_delta"], 3.0)

    def test_live_r13_signal(self):
        game = {
            "state": "in",
            "period": 3,
            "detail": "Q3",
            "clock": "8:00",
            "away": {"score": "60", "periods": ["30", "28"]},
            "home": {"score": "58", "periods": ["29", "27"]},
            "box": {
                "away": {"fieldGoalPct": "40", "threePointFieldGoalPct": "30", "turnovers": "16"},
                "home": {"fieldGoalPct": "41", "threePointFieldGoalPct": "28", "turnovers": "10"},
            },
        }
        live = evaluate_live(game, {"main_direction": "大球", "odds": {"total_close": 220.5}})
        self.assertTrue(any("R13" in item for item in live["signals"]))
        self.assertTrue(live["invalidated"])

    def test_settle_and_variance(self):
        self.assertEqual(settle_direction("大球", 230, 221.5), "对")
        self.assertEqual(settle_direction("小球", 230, 221.5), "错")
        game = {"box": {"away": {"fieldGoalPct": "52"}, "home": {"fieldGoalPct": "44"}}}
        self.assertIn("方差", classify_error(game, {"missing": []}, "错"))


if __name__ == "__main__":
    unittest.main()
