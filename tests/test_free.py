import unittest, sys
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "skills/shouzhuo-cycle/scripts")
)
from free_history import prices, baskets, ratio, summary


class Free(unittest.TestCase):
    def test_ratio(self):
        x = {"期末库存": (2, "吨"), "国内消费": (4, "吨")}
        self.assertEqual(ratio(x), 50)
        for v in [(4, "千吨"), (0, "吨")]:
            x["国内消费"] = v
            self.assertIsNone(ratio(x))

    def test_samples(self):
        data = [
            dict(date="2025-" + m, value=v)
            for m, v in [("01-28", 2), ("01-02", 1), ("03-01", -1)]
        ]
        r = list(prices(data, "002714", "市盈率TTM", "2026-01-01"))
        self.assertEqual([x[5] for x in r], [2, -1])
        self.assertEqual(next(summary(r))["internal_gaps"], 1)
        pairs = list(
            baskets(r + list(prices(data, "300498", "市盈率TTM", "2026-01-01")))
        )
        self.assertEqual(pairs[0]["positive_pair_mean"], 2)
        self.assertIsNone(pairs[1]["positive_pair_mean"])

    def test_future(self):
        with self.assertRaises(ValueError):
            list(
                prices(
                    [dict(date="2026-01-02", value=1)], "002714", "市净率", "2026-01-01"
                )
            )
