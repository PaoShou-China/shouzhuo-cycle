import sys, unittest
from pathlib import Path
from datetime import date

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "skills/shouzhuo-cycle/scripts")
)
from bridge import curve, process, specs


class BridgeTests(unittest.TestCase):
    def test_curve(self):
        data = "行情(2026-12-28)\n合约代码|今结算|成交量(手)\nAP703|4,878|2,000\nAP701|5896|3\n小计|0|0".encode()
        rows = curve(data, date(2026, 12, 28))
        self.assertEqual([r["delivery"] for r in rows], ["2027-01", "2027-03"])
        self.assertEqual(rows[1]["volume"], 2000)
        with self.assertRaises(ValueError):
            curve(data, date(2026, 12, 27))

    def test_basis(self):
        r = process(
            "basis",
            [
                dict(
                    spot_price=5170,
                    near_contract_price=5129,
                    dominant_contract_price=5298,
                )
            ],
        )[0]
        self.assertEqual((r["spot_minus_near"], r["spot_minus_dominant"]), (41, -128))

    def test_history(self):
        a, b, c = process(
            "history",
            [dict(symbol=s, start_date=t) for s, t in [("a", 2), ("a", 1), ("b", 3)]],
        )
        self.assertEqual(a["next_classification_date"], 2)
        self.assertIsNone(b["next_classification_date"])
        with self.assertRaises(ValueError):
            process("history", [a, a])

    def test_zero(self):
        row = dict(
            周期="2025年7月", 生猪出栏=0, 生猪存栏=0, 猪肉产量=0, 能繁母猪存栏=4042
        )
        process("capacity", [row])
        self.assertIsNone(row["生猪出栏"])
        self.assertEqual(row["频率"], "月")

    def test_events(self):
        self.assertEqual(
            process("company", [{"公告标题": "关于检修及复产的公告"}])[0]["待核线索"],
            "运行",
        )

    def test_request(self):
        jobs = specs(
            date(2026, 12, 28),
            date(2026, 1, 1),
            "002092",
            "V",
            "20263",
            "DCE",
            "一级行业",
        )
        self.assertEqual(jobs["company"][-2:], ("20260101", "20261228"))
        self.assertEqual(len(jobs), 22)
