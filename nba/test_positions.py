import unittest

from nba.model import injury_penalty
from nba.positions import is_guard, normalize_pos


class PositionTests(unittest.TestCase):
    def test_normalize_guard_aliases(self) -> None:
        self.assertEqual(normalize_pos("PG"), "G")
        self.assertEqual(normalize_pos("sg"), "G")
        self.assertTrue(is_guard("PG"))

    def test_pg_out_uses_guard_penalty(self) -> None:
        group = {
            "skeleton": [
                {"player": "A Guard", "position": "PG", "is_out": True, "starter": False},
            ],
        }
        penalty, notes = injury_penalty(group, {"leading_playmaker": "A Guard"}, {})
        self.assertEqual(penalty, 2.0)
        self.assertTrue(any("后卫" in note for note in notes))

    def test_multiple_skeleton_out_accumulates(self) -> None:
        group = {
            "skeleton": [
                {"player": "Big", "position": "C", "is_out": True, "starter": True},
                {"player": "Wing", "position": "SF", "is_out": True, "starter": True},
            ],
        }
        penalty, notes = injury_penalty(group, {"leading_scorer": "Big"}, {})
        self.assertEqual(penalty, 4.0)
        self.assertEqual(len([note for note in notes if "叠加扣分" in note]), 1)


if __name__ == "__main__":
    unittest.main()