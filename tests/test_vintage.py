from pathlib import Path
import unittest, sys, tempfile

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "skills/shouzhuo-cycle/scripts")
)
from vintage import fit_weight, blend
from watchdata import industry, rows_for_week
import pandas as pd


class Vintage(unittest.TestCase):
    def test_embargo(self):
        p = pd.DataFrame(dict(freq=[0.8], prior_rate=[0.2], lag=[2]))
        self.assertEqual(fit_weight([(1, p)], 5), 0)
        self.assertGreater(fit_weight([(1, p)], 6), 0)
        self.assertEqual(blend(p, 0).iloc[0], 0.2)

    def test_wrong_direction(self):
        p = pd.DataFrame(dict(freq=[0.8], prior_rate=[0.2], lag=[0]))
        self.assertEqual(fit_weight([(1, p)], 6), 0)

    def test_receipts(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "V.csv").write_text("日期,库存\n2026-12-28,0\n2026-12-30,10\n")
            r = industry(d, "2026-12-29")[0].set_index("symbol")
            self.assertEqual(r.loc["V", "status"], "zero_check")
            self.assertEqual(r.loc["JM", "status"], "missing")
            self.assertEqual(industry(d, "2027-01-15")[0].iloc[0].status, "stale")

    def test_weekly(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "qweek").mkdir()
            (d / "reps.csv").write_text("industry,code\n110101,000001\n")
            (d / "qweek/000001.json").write_text(
                '[{"code":"000001","day":"2026-12-25","basis":"week"}]'
            )
            self.assertEqual(
                rows_for_week(d, "2026-12-29", d / "out.csv").iloc[0].basis, "week"
            )


class ReturnSeries(unittest.TestCase):
    def test_dividend(self):
        from watchdata import adjusted

        a = pd.DataFrame(
            dict(
                day=["2026-12-18", "2026-12-25"],
                close=[10.0, 9.0],
                volume=[20, 30],
                dividend=[0.0, 1.0],
            )
        )
        result = adjusted("159745", a, "total_return")
        self.assertEqual(result[0]["close"], result[1]["close"])
