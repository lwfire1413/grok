import unittest

from datetime import datetime, timezone

from nba.collect import date_window, missing_fields, normalize_event, parse_box, parse_injuries


class CollectTests(unittest.TestCase):
    def test_normalize_event_reads_score_and_periods(self):
        event = {
            "id": "1",
            "name": "Away at Home",
            "date": "2026-12-22T00:00Z",
            "status": {"period": 4, "displayClock": "0.0", "type": {"state": "post", "completed": True, "description": "Final", "detail": "Final"}},
            "competitions": [{
                "competitors": [
                    {"homeAway": "home", "score": "107", "team": {"id": "30", "displayName": "Home"}, "linescores": [{"displayValue": "27", "period": 1}]},
                    {"homeAway": "away", "score": "96", "team": {"id": "20", "displayName": "Away"}, "linescores": [{"displayValue": "30", "period": 1}]},
                ]
            }],
        }
        game = normalize_event(event)
        self.assertEqual(game["home"]["score"], "107")
        self.assertEqual(game["away"]["periods"], ["30"])
        self.assertTrue(game["completed"])

    def test_parse_box_and_injuries(self):
        summary = {
            "boxscore": {"teams": [
                {"homeAway": "home", "statistics": [{"name": "fieldGoalPct", "displayValue": "45"}, {"name": "turnovers", "displayValue": "12"}]},
                {"homeAway": "away", "statistics": [{"name": "fieldGoalPct", "displayValue": "41"}]},
            ]},
            "injuries": [{
                "team": {"displayName": "Home"},
                "injuries": [{"status": "Out", "date": "2026-12-20T22:08Z", "athlete": {"displayName": "Player A"}, "details": {"type": "Hamstring"}}],
            }],
        }
        box = parse_box(summary)
        self.assertEqual(box["home"]["fieldGoalPct"], "45")
        injuries = parse_injuries(summary)
        self.assertEqual(injuries[0]["player"], "Player A")
        self.assertEqual(injuries[0]["reason"], "Hamstring")

    def test_missing_fields_mark_pregame_stats(self):
        missing = missing_fields({"summary_ok": True, "state": "pre", "injuries": [], "box": {}})
        self.assertTrue(any("未开始" in item for item in missing))
        self.assertFalse(any("盘口本阶段未接入" in item for item in missing))

    def test_date_window_uses_eastern_slate_date(self):
        # 02:00 UTC on Dec 23 is still Dec 22 evening in New York.
        now = datetime(2026, 12, 23, 2, 0, tzinfo=timezone.utc)
        self.assertEqual(date_window(now), ["20261221", "20261222", "20261223"])


if __name__ == "__main__":
    unittest.main()
