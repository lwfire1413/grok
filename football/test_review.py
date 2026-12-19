import tempfile
import unittest
from pathlib import Path

from football.review import apply_reviews


class ReviewTests(unittest.TestCase):
    def test_locks_then_scores_our_lean(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            pre = {
                "id": "9",
                "state": "pre",
                "league_name": "英超",
                "home": {"name": "Home", "score": "0"},
                "away": {"name": "Away", "score": "0"},
                "conclusion": {"lean": "主队方向"},
            }
            first = apply_reviews([pre], data_dir)
            self.assertEqual(first["locked"], 1)
            self.assertIsNone(first["rate"])

            post = dict(pre)
            post["state"] = "post"
            post["completed"] = True
            post["home"] = {"name": "Home", "score": "2"}
            post["away"] = {"name": "Away", "score": "1"}
            post["conclusion"] = {
                "lean": "客队方向",
                "text": "比赛已结束，赛果 Home 2 : 1 Away。我们赛前的判断口径是客队方向。收盘公开价格偏向主队方向。结构候选为对攻候选。触发预警：无。",
                "invalidate": "首发变化",
            }
            post["steps"] = [{"n": 14, "text": post["conclusion"]["text"]}]
            second = apply_reviews([post], data_dir)
            self.assertEqual(second["scored"], 1)
            self.assertEqual(second["hits"], 1)
            self.assertTrue(post["review"]["hit"])
            self.assertIn("赛前锁定的判断是主队方向", post["conclusion"]["text"])
            self.assertIn("收盘公开价格偏向主队方向", post["conclusion"]["text"])
            self.assertIn("结构候选为对攻候选", post["steps"][0]["text"])
            self.assertNotIn("客队方向", post["steps"][0]["text"])

    def test_locked_lean_updates_conclusion_step(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            pre = {
                "id": "8",
                "state": "pre",
                "home": {"name": "Home", "score": "0"},
                "away": {"name": "Away", "score": "0"},
                "conclusion": {"lean": "主队方向", "text": "我们的判断是主队方向。", "invalidate": "首发变化"},
                "steps": [{"n": 14, "text": "我们的判断是主队方向。"}],
            }
            apply_reviews([pre], data_dir)
            later = dict(pre)
            later["conclusion"] = {"lean": "客队方向", "text": "我们的判断是客队方向。", "invalidate": "首发变化"}
            later["steps"] = [{"n": 14, "text": "我们的判断是客队方向。"}]
            apply_reviews([later], data_dir)
            self.assertEqual(later["conclusion"]["lean"], "主队方向")
            self.assertIn("主队方向", later["steps"][0]["text"])
            self.assertNotIn("客队方向", later["steps"][0]["text"])

    def test_unscored_final_keeps_locked_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            pre = {
                "id": "6",
                "state": "pre",
                "home": {"name": "Home", "score": "0"},
                "away": {"name": "Away", "score": "0"},
                "conclusion": {"lean": "主队方向", "text": "我们的判断是主队方向。"},
            }
            apply_reviews([pre], data_dir)
            final = dict(pre)
            final["state"] = "post"
            final["completed"] = True
            final["home"] = {"name": "Home", "score": None}
            final["away"] = {"name": "Away", "score": None}
            final["conclusion"] = {"lean": "客队方向", "text": "我们的判断是客队方向。"}
            apply_reviews([final], data_dir)
            self.assertEqual(final["review"]["locked_lean"], "主队方向")
            self.assertEqual(final["conclusion"]["lean"], "主队方向")
            self.assertFalse(final["review"]["scored"])

    def test_postponed_match_is_not_scored(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            pre = {
                "id": "3",
                "state": "pre",
                "completed": False,
                "home": {"name": "Home", "score": "0"},
                "away": {"name": "Away", "score": "0"},
                "conclusion": {"lean": "主队方向", "text": "我们的判断是主队方向。"},
            }
            apply_reviews([pre], data_dir)
            postponed = dict(pre)
            postponed["state"] = "post"
            postponed["completed"] = False
            postponed["status"] = "Postponed"
            result = apply_reviews([postponed], data_dir)
            self.assertEqual(result["scored"], 0)
            self.assertFalse(postponed["review"]["scored"])

    def test_close_call_is_excluded_from_accuracy(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            pre = {
                "id": "4",
                "state": "pre",
                "home": {"name": "Home", "score": "0"},
                "away": {"name": "Away", "score": "0"},
                "conclusion": {"lean": "胶着", "text": "我们的判断是胶着。"},
            }
            apply_reviews([pre], data_dir)
            post = dict(pre)
            post["state"] = "post"
            post["completed"] = True
            post["home"] = {"name": "Home", "score": "1"}
            post["away"] = {"name": "Away", "score": "0"}
            result = apply_reviews([post], data_dir)
            self.assertEqual(result["scored"], 0)
            self.assertTrue(post["review"]["excluded"])

    def test_corrupt_ledger_does_not_block_review(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            (data_dir / "ledger.json").write_text("{broken", encoding="utf-8")
            match = {
                "id": "5",
                "state": "pre",
                "home": {"name": "Home", "score": "0"},
                "away": {"name": "Away", "score": "0"},
                "conclusion": {"lean": "客队方向", "text": "我们的判断是客队方向。"},
            }
            result = apply_reviews([match], data_dir)
            self.assertEqual(result["locked"], 1)
            self.assertTrue((data_dir / "ledger.json.bad").exists())


if __name__ == "__main__":
    unittest.main()
