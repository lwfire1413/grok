import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from nba.live import build_live, clock_minutes, evaluate_live, remaining_minutes
from nba.odds_history import movement, snapshot_from_odds
from nba.official_injuries import display_name, injuries_for_matchup, latest_report_url, parse_words
from nba.pregame import overlay_official_injuries
from nba import review
from nba.review import classify_error, lockable, settle_direction, update_ledger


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

    def test_final_minute_clock_is_seconds(self):
        self.assertAlmostEqual(clock_minutes("32.4"), 0.54)
        self.assertAlmostEqual(clock_minutes("0.0"), 0.0)
        self.assertAlmostEqual(remaining_minutes({"period": 4, "clock": "32.4"}, "第四节"), 0.54)
        self.assertAlmostEqual(remaining_minutes({"period": 5, "clock": "2:00"}, "加时1"), 2.0)

    def test_finished_game_stops_live_signals(self):
        game = {
            "state": "post",
            "completed": True,
            "period": 4,
            "detail": "Final",
            "clock": "0.0",
            "away": {"score": "110", "periods": ["30", "28", "26", "26"]},
            "home": {"score": "108", "periods": ["29", "27", "25", "27"]},
            "box": {
                "away": {"fieldGoalPct": "40", "threePointFieldGoalPct": "30", "turnovers": "16"},
                "home": {"fieldGoalPct": "41", "threePointFieldGoalPct": "28", "turnovers": "10"},
            },
        }
        locked = {
            "main_direction": "大球",
            "odds": {"total_close": 220.5},
            "teams": {"away": {"skeleton_injuries": [{"is_out": True, "position": "G"}]}, "home": {"skeleton_injuries": []}},
        }
        game["id"] = "1"
        live = evaluate_live(game, locked)
        self.assertEqual(live["checkpoint"], "完场")
        self.assertFalse(any("R13" in item or "R14" in item for item in live["signals"]))
        self.assertEqual(build_live([game], {"1": locked})["1"]["action"], "复盘")

    def test_g_league_reason_with_spaces_starts_new_row(self):
        pages = [[
            {"text": "12/22/2026", "x0": 24, "top": 129},
            {"text": "07:00(ET)", "x0": 120, "top": 129},
            {"text": "TOR@WAS", "x0": 200, "top": 129},
            {"text": "TorontoRaptors", "x0": 265, "top": 129},
            {"text": "Poeltl,Jakob", "x0": 425, "top": 129},
            {"text": "Questionable", "x0": 586, "top": 129},
            {"text": "Injury/Illness-RightObliqueStrain", "x0": 667, "top": 129},
            {"text": "G", "x0": 667, "top": 145},
            {"text": "League", "x0": 680, "top": 145},
            {"text": "-", "x0": 710, "top": 145},
            {"text": "On", "x0": 720, "top": 145},
            {"text": "Assignment", "x0": 740, "top": 145},
            {"text": "Barnes,Scottie", "x0": 425, "top": 161},
            {"text": "Out", "x0": 586, "top": 161},
        ]]
        rows = parse_words(pages)
        self.assertEqual(rows[0]["player"], "Jakob Poeltl")
        self.assertEqual(rows[0]["reason"], "Injury/Illness-RightObliqueStrain")
        self.assertEqual(rows[1]["player"], "Scottie Barnes")
        self.assertIn("G League", rows[1]["reason"])

    def test_official_only_player_keeps_roster_position(self):
        merged = overlay_official_injuries(
            {"Toronto Raptors": []},
            [{"player": "Jakob Poeltl", "team": "Toronto Raptors", "status": "Out", "reason": "Injury"}],
            "Toronto Raptors",
            "Washington Wizards",
            {"Jakob Poeltl": "C"},
        )
        self.assertEqual(merged["Toronto Raptors"][0]["position"], "C")

    def test_error_payload_is_not_lockable(self):
        self.assertFalse(lockable({"state": "error", "main_direction": "观望", "missing": ["赛前判断未生成：timeout"]}))
        self.assertTrue(lockable({"main_direction": "大球", "odds": {"total_close": 221.5}}))

    def test_failed_refresh_keeps_previous_lock(self):
        original = review.PATH
        try:
            with tempfile.TemporaryDirectory() as folder:
                review.PATH = Path(folder) / "nba-ledger.json"
                game = {
                    "id": "401",
                    "state": "pre",
                    "away": {"name": "Toronto Raptors"},
                    "home": {"name": "Washington Wizards"},
                }
                update_ledger([game], {"401": {"main_direction": "大球", "odds": {"total_close": 221.5}}}, {})
                update_ledger([game], {"401": {"state": "error", "main_direction": "观望", "missing": ["赛前判断未生成：timeout"]}}, {})
                locked = review.load_ledger()["games"]["401"]["locked"]
                self.assertEqual(locked["main_direction"], "大球")
                self.assertEqual(locked["odds"]["total_close"], 221.5)
        finally:
            review.PATH = original

    def test_settle_and_variance(self):
        self.assertEqual(settle_direction("大球", 230, 221.5), "对")
        self.assertEqual(settle_direction("小球", 230, 221.5), "错")
        game = {"box": {"away": {"fieldGoalPct": "52"}, "home": {"fieldGoalPct": "44"}}}
        self.assertIn("方差", classify_error(game, {"missing": []}, "错"))


if __name__ == "__main__":
    unittest.main()
