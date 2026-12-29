"""Offline regression suite. All trading signals in this file are synthetic."""

import sys, json, tempfile, subprocess, unittest
from pathlib import Path
from datetime import date, timedelta
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "skills/shouzhuo-cycle"
sys.path.insert(0, str(BASE / "scripts"))
from feeds import ttm, report, industry_page, table, read, Client, bars, census
from bridges import merge_feeds
from replay import Evidence, simulate, features, technical, load_bars, stage, corr

U = json.loads((BASE / "assets/universe.json").read_text())
A, B, C, M = U
GOOD = dict(
    json.loads((BASE / "assets/demo.json").read_text())["metrics"], risk_clear=1, history_ok=1
)


def facts(day="2024-01-31", code=A, time="15:00", **kw):
    return [
        dict(code=code, period=day, known_at=day + " " + time, field=k, value=v, source="demo-case")
        for k, v in kw.items()
    ]


def market(start="2024-01-22", end="2024-05-06"):
    d = date.fromisoformat(start)
    data = {}
    while d.isoformat() <= end:
        if d.weekday() < 5:
            data[d.isoformat()] = (10, 50000, 0)
        d += timedelta(days=1)
    return {c: data.copy() for c in U}


def sim(rows=None, data=None, mode="strict", **kw):
    data = data or market()
    return simulate(data, U, Evidence(rows or []), min(data[M]), max(data[M]), mode, **kw)


class SourceTests(unittest.TestCase):
    def test_ttm(self):
        p = {q: dict(x=x) for q, x in [("2023-12-31", 80), ("2023-09-30", 55), ("2024-09-30", 35)]}
        self.assertEqual(ttm(p, "2024-09-30", "x"), 60)
        self.assertEqual(ttm(p, "2023-12-31", "x"), 80)
        self.assertIsNone(ttm(p, "2024-03-31", "x"))

    def test_short_page(self):
        c = Mock()
        c.get.return_value = json.dumps(dict(result=dict(count=2, pages=1, data=[1])))
        with self.assertRaises(ValueError):
            report(c, "X", "")

    def test_census_cutoff(self):
        r = dict(
            SECUCODE="000001.SZ",
            REPORTDATE="2023-12-31",
            SECURITY_TYPE="A股",
            NOTICE_DATE="2024-03-01",
            SECURITY_NAME_ABBR="甲",
            PARENT_NETPROFIT=-5,
            TOTAL_OPERATE_INCOME=50,
        )
        with tempfile.TemporaryDirectory() as d:
            c = Mock(root=Path(d))
            c.get.return_value = json.dumps(
                dict(
                    result=dict(
                        count=2,
                        pages=1,
                        data=[r, dict(r, SECUCODE="000002.SZ", UPDATE_DATE="2024-05-10")],
                    )
                )
            )
            self.assertEqual(census(c, "2023-12-31", "2024-04-30")["valid"], 1)
            self.assertEqual(read(c.root / "sectors-2023-12-31.csv")[0]["loss_pct"], "100.0")

    def parse(self, sector, body):
        c = Mock()
        c.get.return_value = (
            '<meta name="PubDate" content="2026-12-01 10:30"><title>季报</title>' + body
        )
        return industry_page(c, sector, "https://example.org")

    def test_hog(self):
        self.assertEqual(self.parse("生猪养殖", "能繁母猪存栏3602万头")[0]["value"], 3602)
        with self.assertRaises(ValueError):
            self.parse("生猪养殖", "生猪存栏3602万头")

    def test_seed(self):
        page = "中国玉米供需平衡表<tr><td>万吨</td><td>12月预测</td></tr><tr><td>种子用量</td><td>129</td></tr>"
        self.assertEqual(self.parse("粮食种子", page)[0]["basis"], "12月预测")
        with self.assertRaises(ValueError):
            self.parse("粮食种子", page.replace("万吨", "公斤"))

    def test_herb(self):
        self.assertEqual(
            self.parse("中药材", "2026年12月份第一期亳州中药材价格大盘指数为1219.04点")[0]["value"],
            1219.04,
        )

    def test_dividend_units(self):
        c = Mock()
        c.get.side_effect = [
            '[{"day":"2024-01-01","close":"1","volume":500}]',
            f'fS_code="{A}";Data_netWorthTrend=[{{"x":1704067200000,"unitMoney":"分红"}}];',
            "<tr><td>a</td><td>b</td><td>2024-01-01</td><td>每10份派现金0.5元</td><td>x</td></tr>",
        ]
        self.assertAlmostEqual(bars(c, A)[0]["dividend"], 0.05)

    def test_external(self):
        with tempfile.TemporaryDirectory() as d:
            c = Client(Path(d))
            p = c.root / "add.csv"
            table(p, [dict(x, source="archive") for x in facts(pb=1) + facts("2024-02-28", pb=2)])
            self.assertEqual(merge_feeds(c, U, [str(p)], "2024-02-01"), 1)
            with self.assertRaises(ValueError):
                merge_feeds(c, U, ["https://host/data?key=x"], "2024-02-01")


class TimeTests(unittest.TestCase):
    def test_lag_revision_expiry(self):
        x = facts(pb=1) + facts(time="15:01", pb=2)
        a = Evidence(x[::-1])
        self.assertEqual(a.snapshot(A, "2024-01-31")["pb"], 1)
        self.assertEqual(a.snapshot(A, "2024-02-01")["pb"], 2)
        self.assertNotIn("pb", a.snapshot(A, "2024-03-31"))

    def test_bad_values(self):
        for f in [
            facts(pb=1) + facts(pb=2),
            facts(pb=float("nan")),
            facts(pb_rank=-1),
            facts(typo=1),
            facts(risk_clear=2),
            facts(crisis=2),
        ]:
            with self.assertRaises(ValueError):
                Evidence(f)

    def test_monthly_derived(self):
        x = []
        for i in range(120):
            x += facts(
                f"{2014+i//12}-{1+i%12:02}-28",
                pb=120 - i,
                capacity=200 - i,
                demand=100 + i,
                supply=100,
            )
        a = Evidence(x).snapshot(A, "2023-12-29")
        self.assertNotIn("pb_rank",a)
        x.extend(facts("2013-12-28",pb=121))
        a=Evidence(x).snapshot(A,"2023-12-29")
        self.assertEqual(a["pb_rank"],0)
        self.assertAlmostEqual(a["upside_pct"],6050)
        self.assertEqual(a["decline_months"], 12)
        self.assertGreater(a["demand_minus_supply"], 0)
        self.assertNotIn("pb_rank", Evidence(x[4:]).snapshot(A, "2023-12-29"))

    def test_technical(self):
        data = market("2013-12-01", "2023-12-29")
        for i, d in enumerate(data[A]):
            data[A][d] = data[B][d] = (10 + i, 1, 0)
        h = features(data)
        day = "2023-12-29"
        m = technical(h, A, day, M)
        self.assertEqual(m["price_rank"], 100)
        self.assertGreater(m["support_gap"], 0)
        self.assertAlmostEqual(corr(h, A, B, day), 1)
        self.assertIsNone(corr(h, A, C, day))

    def test_bad_bars(self):
        x = dict(code=A, day="2024-01-01", close=1, volume=2, dividend=0)
        for data in [[x, x], [dict(x, volume=-1)], [dict(x, close=0)]]:
            with self.assertRaises(ValueError):
                load_bars(data)

    def test_calendar(self):
        data = market()
        del data[B]["2024-02-01"]
        with self.assertRaises(ValueError):
            sim(data=data)

    def test_future_independent(self):
        before = sim(facts(**GOOD))[2]
        after = sim(facts(**GOOD) + facts("2024-05-01", exit_now=1))[2]
        self.assertEqual(before, after)


class MoneyTests(unittest.TestCase):
    def test_no_evidence(self):
        s, _, orders, checks = sim()
        self.assertFalse(orders)
        self.assertIsNone(s["return_pct"])
        self.assertIn("pb", checks[0]["missing"])

    def test_execution_and_pause(self):
        rows = facts(**GOOD) + facts("2024-02-29", capacity_rising=1, **GOOD)
        orders = sim(rows, fee=0, slip=0, lot=1)[2]
        self.assertEqual(
            [(x["signal"], x["day"], x["qty"]) for x in orders], [("2024-01-31", "2024-02-01", 375)]
        )

    def test_staged(self):
        rows = (
            facts(**GOOD)
            + facts("2024-02-29", pb_rank=55, product_rank=70)
            + facts("2024-03-29", pb_rank=80, margin_rank=85)
            + facts("2024-04-30", pb_rank=95, margin_rank=95)
        )
        s, curve, orders, _ = sim(rows, fee=0, slip=0, lot=1)
        self.assertEqual([x["side"] * x["qty"] for x in orders], [375, -113, -150, -112])
        self.assertEqual(curve[-1]["cash"], 100000)
        self.assertEqual(stage({"product_dd": 20, "inventory_hot": 1}, 100), 1)

    def test_risk_exit(self):
        orders = sim(facts(**GOOD) + facts("2024-02-29", exit_now=1))[2]
        self.assertEqual([x["side"] for x in orders], [1, -1])

    def test_volume(self):
        data = market()
        data[A]["2024-02-01"] = (10, 0, 0)
        s, _, _, checks = sim(facts(**GOOD), data)
        self.assertEqual(s["orders"], 1)
        self.assertEqual(checks[3]["execution"], "已成交")
        self.assertEqual(checks[0]["execution"], "零成交量")

    def test_corr_missing(self):
        orders = sim(facts(**GOOD) + facts(code=B, **GOOD))[2]
        self.assertEqual([o["code"] for o in orders], [A, A])

    def test_dividend_cost(self):
        data = market()
        data[A]["2024-02-02"] = (10, 20, 0.25)
        s, curve, orders, _ = sim(data=data, mode="hold")
        self.assertEqual(orders[0]["qty"], 2900)
        self.assertAlmostEqual(
            curve[-1]["nav"], 100000 + 2900 * 0.25 - 8700 * (0.005 + 10.005 * 0.0003)
        )
        self.assertTrue(all(x["cash"] >= 0 for x in curve))

    def test_drawdown(self):
        data = market()
        for d in data[M]:
            if d >= "2024-02-12":
                data[M][d] = (8, 100, 0)
        s = sim(data=data, mode="benchmark", fee=0, slip=0)[0]
        self.assertEqual(s["max_dd_pct"], 20)

    def test_no_terminal_order(self):
        self.assertFalse(sim(data=market(end="2024-01-31"), mode="hold")[2])

    def test_budget(self):
        for kw in [dict(initial=0), dict(slip=-1), dict(lot=0), dict(fee=float("inf"))]:
            with self.assertRaises(ValueError):
                sim(**kw)

    def test_exposure_caps(self):
        data = market("2020-01-01", "2024-12-31")
        import math

        for i, d in enumerate(data[A]):
            for j, c in enumerate((A, B, C)):
                data[c][d] = (10 + 0.01 * math.sin(i / (j + 1)), 50000, 0)
        rows = []
        for c in (A, B, C):
            for month in sorted({d[:7] for d in data[c] if d.startswith("2024")}):
                rows += facts(
                    max(d for d in data[c] if d.startswith(month)),
                    code=c,
                    **dict(
                        GOOD,
                        pb=0.75,
                        pb_rank=2,
                        loss_pct=90,
                        crisis=1,
                        roe_rank=1,
                        margin_rank=1,
                        capacity_yoy=-20,
                        decline_months=10,
                        capex_yoy=-50,
                        inventory_yoy=-50,
                        demand_minus_supply=20,
                        drawdown_pct=90,
                        price_rank=1,
                        support_gap=1,
                        range52_pct=10,
                        slope13_pct=0,
                        position52_pct=1,
                        upside_pct=130,
                    ),
                )
        summary, curve, orders, checks = simulate(
            data, U, Evidence(rows), "2024-01-01", "2024-12-31", "strict", lot=1
        )
        invested = {
            c: sum(x["qty"] * x["fill"] for x in orders if x["code"] == c) for c in (A, B, C)
        }
        self.assertGreater(min(invested.values()), 5000)
        self.assertLessEqual(max(invested.values()), 30000)
        self.assertLess(invested[A] + invested[B], 40100)
        self.assertGreater(invested[A] + invested[B], 39000)

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            table(
                p / "bars.csv",
                [
                    dict(code=c, day=t, close=x, volume=y, dividend=z)
                    for c, g in market().items()
                    for t, (x, y, z) in g.items()
                ],
            )
            table(p / "evidence.csv", facts(**GOOD))
            cmd = [
                sys.executable,
                str(ROOT / "cycle.py"),
                "backtest",
                "--dir",
                d,
                "--out",
                str(p / "o"),
                "--start",
                "2024-01-22",
                "--end",
                "2024-05-06",
                "--rolling",
                "2",
            ]

            def invoke(*opts):
                return subprocess.run(cmd + list(opts), capture_output=True)

            self.assertNotEqual(invoke().returncode, 0)
            r = invoke("--demo")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(len(read(p / "o/summary.csv")), 5)
            self.assertEqual(len(read(p / "o/windows.csv")), 10)
            self.assertNotEqual(invoke("--demo").returncode, 0)


class PublishedSnapshot(unittest.TestCase):
    folder = ROOT / "examples/2026-12-28"

    def test_aggregate(self):
        rows = read(self.folder / "sectors-2026-09-30.csv")
        coverage = json.loads((self.folder / "coverage.json").read_text())["2026-09-30"]
        self.assertEqual(len(rows), coverage["groups"])
        self.assertEqual(sum(int(r["valid"]) for r in rows), coverage["valid"])
        for row in rows:
            if int(row["valid"]):
                self.assertAlmostEqual(
                    float(row["loss_pct"]),
                    100 * int(row["losses"]) / int(row["valid"]),
                    delta=0.00051,
                )

    def test_examples(self):
        checks = read(self.folder / "reconcile.csv")
        self.assertEqual(len(checks), 6)
        self.assertTrue(all(x["matched"] == "True" for x in checks))
        self.assertEqual(
            {x["sector"] for x in read(self.folder / "industry.csv")},
            {U[k]["sector"] for k in [A, B, C]},
        )

    def test_windows(self):
        rows = read(self.folder / "windows.csv")
        self.assertEqual(len(rows), 20)
        for row in rows:
            self.assertEqual(row["demo"], "False")
            if row["mode"] == "strict":
                self.assertEqual((row["orders"], row["return_pct"]), ("0", ""))
            else:
                self.assertGreater(int(row["orders"]), 0)

    def test_self_contained_demo(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(
                [
                    sys.executable,
                    str(BASE / "scripts/demo_replay.py"),
                    "--dir",
                    str(Path(d) / "smoke"),
                ],
                check=True,
                capture_output=True,
            )
