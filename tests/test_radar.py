from pathlib import Path
import sys, unittest, tempfile

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "skills/shouzhuo-cycle/scripts")
)
from radar import *


class Radar(unittest.TestCase):
    def test_single(self):
        d = {0: 4, 1: 11, 4: 1}
        self.assertEqual(single(d, 1), 7)
        self.assertEqual(single(d, 4), 1)

    def test_shortage(self):
        self.assertEqual(balance(10, 50, 3, 80, 1, 0), (-18, 18, 0))
        with self.assertRaises(ValueError):
            balance(-1, 2, 3, 4, 0, 0)

    def test_event(self):
        self.assertEqual(event([0, 1, 2, -1]), 3)
        self.assertEqual(event([1, -1, 1, 0]), 0)

    def test_maturity(self):
        a = pd.DataFrame(
            [
                dict(
                    t=t,
                    industry=str(i),
                    usable=True,
                    lag=2 if t == 5 else 0,
                    delta=-1,
                    qoq=0,
                    breadth=20,
                    yoy=1,
                    margin0=-1,
                )
                for i in range(50)
                for t in [4, 5, 9]
            ]
        )
        self.assertEqual(predict(a, 9).hits.sum(), 0)
        self.assertTrue(predict(a, 8).empty)

    def test_elasticity(self):
        a = pd.DataFrame(
            [dict(name="x", margin0=-2, pb=1, sales_yi=100, pb_to_prior_median_pct=10)]
        )
        r = shocks(a)
        self.assertTrue(r.profit_change_pct.isna().all())
        self.assertEqual(list(r.profit_change_yi), [-2, 0, 2])

    def test_chains(self):
        s = pd.DataFrame(
            dict(robust=True, pb_percentile=5, delta=1, qoq=1), index=list("abcd")
        )
        tech = pd.DataFrame(dict(base_ok=True, quiet=True), index=s.index)
        m = pd.DataFrame(
            dict(code=s.index, industry=s.index, chain=list("AABC"), priority=range(4))
        )
        a = portfolio(s, tech, m, 600)
        self.assertAlmostEqual(a.target_pct.sum(), 100)
        self.assertEqual(a.monthly_budget.sum(), 90)
        self.assertEqual(portfolio(s, tech, m.head(3), 600).monthly_budget.sum(), 0)

    def test_technical(self):
        with tempfile.TemporaryDirectory() as root:
            f = Path(root) / "x.csv"
            z = pd.DataFrame(
                dict(
                    day=pd.date_range(end="2026-12-25", periods=150, freq="W-FRI"),
                    code="000001",
                    close=1,
                    volume=100,
                )
            )
            z.drop(30).to_csv(f, index=False)
            self.assertEqual(len(technical(f, "2026-12-25")), 1)
            self.assertTrue(technical(f, "2027-01-20").empty)

    def test_review(self):
        with tempfile.TemporaryDirectory() as root:
            d = Path(root) / "a"
            d.mkdir()
            (d / "forecast.csv").write_text("industry,t,freq\n001,1,0.5\n")
            (d / "done.json").write_text("{}")
            a = pd.DataFrame(
                dict(industry="001", t=[2, 3, 4, 5], usable=True, delta=[0, 1, 2, 0])
            )
            self.assertTrue(review(d.parent, a.head(3), 4).empty)
            self.assertEqual(review(d.parent, a, 5).observed_q.iloc[0], 3)
