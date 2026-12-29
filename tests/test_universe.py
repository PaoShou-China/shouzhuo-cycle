import unittest, sys
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "skills/shouzhuo-cycle/scripts")
)
from universe import assign, trend, values


class Universe(unittest.TestCase):
    def test_dates(self):
        events = [("2020-01-31", "a"), ("2022-01-01", "b")]
        self.assertIsNone(assign(events, "2019-01-01"))
        self.assertEqual(assign(events, "2021-12-31"), "a")
        self.assertEqual(assign(events, "2022-01-01"), "b")

    def test_denominators(self):
        v = values([(0.9, -2), (1.1, 10), (-1, 0), (None, None)])
        self.assertEqual(
            [v[k] for k in ("pb", "pe", "below_book_pct", "negative_pe_pct")],
            [1, 10, 50, 50],
        )
        self.assertIsNone(values([(None, -1)])["pe"])

    def test_history(self):
        self.assertEqual(trend([1] * 119, 2), (None, None))
        self.assertEqual(trend([2] * 120, 1), (0, 100))
        self.assertEqual(trend([2] * 120, 2), (50, 0))
