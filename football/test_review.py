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
            post["home"] = {"name": "Home", "score": "2"}
            post["away"] = {"name": "Away", "score": "1"}
            second = apply_reviews([post], data_dir)
            self.assertEqual(second["scored"], 1)
            self.assertEqual(second["hits"], 1)
            self.assertTrue(post["review"]["hit"])


if __name__ == "__main__":
    unittest.main()
