"""Synthetic paths, lookahead guards and monetary unit conversions."""

import tempfile, sys, unittest, json, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/shouzhuo-cycle/scripts"))
from turns import (
    event,
    hurdles,
    scenarios,
    resolve,
    assess,
    archive,
    vector,
    read_panel,
    screen,
    diagnose,
)
from panel import stamp, index, build, table, read


def row(name="甲", i=8106):
    return dict(
        industry=name,
        quarter=stamp(i),
        valid=10,
        total=12,
        m0=-2.0,
        loss=40.0,
        breadth=55.0,
        loss_change=-1.0,
        sales_yoy=2.0,
        sales_yi=200,
        profit_yi=-4,
        leader_share=20,
        **{"m-4": 2.0, "m-3": 1.0, "m-2": -2.0, "m-1": -2.2},
    )


def records():
    return [
        (
            row(str(k)),
            vector(row()),
            dict(
                industry=str(k),
                anchor=stamp(8090 + k % 4),
                lag=2 + k % 3 if k < 12 else 0,
                delta4=3 if k < 12 else -1,
                after2=1 if k < 12 else None,
            ),
        )
        for k in range(20)
    ]


class TurnTests(unittest.TestCase):
    def test_event(self):
        self.assertEqual(event([0, 0.1, 0.5, -1, -2]), 2)
        self.assertEqual(event([0, -1, -0.5, 0.4, 0.7]), 4)
        for x in [
            [0, 0.9, 0, 0.9, 0],
            [0, -4, -3, -2, -1],
            [0, 0, 0.5, 0.5, 0.5],
            [0, 0, 0, 0, 0.1, 1, 2],
        ]:
            self.assertEqual(event(x), 0)

    def test_stamp(self):
        self.assertEqual(stamp(index("2026-09-30") + 2), "2027-03-31")

    def test_assessment(self):
        a, x = assess(row(), records(), "2026-12-29")
        self.assertEqual((a["hits"], a["samples"], a["status"]), (12, 20, "优先复核"))
        self.assertEqual((a["central"], a["expected_release"]), ("2027Q2", "2027-08"))
        self.assertEqual(a["gain_yi"], 6.0)
        self.assertEqual(a["post2_pp"], 1)

    def test_no_duplicates(self):
        a, x = assess(row(), records() * 10, "2026-12-29")
        self.assertEqual(len(x), 20)

    def test_concentration(self):
        a, _ = assess(dict(row(), leader_share=65), records(), "2026-12-29")
        self.assertEqual(a["status"], "龙头集中")

    def test_small_or_old(self):
        for r in [dict(row(), valid=4), dict(row(), valid=6), row("银行Ⅱ"), row(i=8102)]:
            a, _ = assess(r, records(), "2026-12-29")
            self.assertNotEqual(a["status"], "优先复核")

    def test_insufficient(self):
        a, x = assess(row(), records()[:14], "2026-12-29")
        self.assertIsNone(a["central"])
        self.assertIsNone(a["freq_pct"])
        self.assertFalse(scenarios(a, None, None, 0))

    def test_valuation(self):
        a, _ = assess(row(), records(), "2026-12-29")
        cases = scenarios(a, 20, 15, 0)
        self.assertAlmostEqual(cases[1]["market_change_pct"], 50)
        self.assertIsNone(cases[0]["market_change_pct"])
        self.assertIsNone(cases[1]["profit_growth_pct"])
        self.assertIsNone(scenarios(a, None, None, 0)[1]["market_change_pct"])

    def test_hurdle(self):
        h = hurdles(row())[-1]
        self.assertEqual(
            (h["min_gain_pp"], h["breakeven_pp"], h["profit_per_pp_yi"]), (0.125, 0.5, 2)
        )

    def test_no_future(self):
        x = [row(i=i) for i in range(8090, 8107)]
        self.assertEqual(archive(x, 8097), archive(x[:8], 8097))
        self.assertTrue(all(index(a["quarter"]) <= 8093 for a, _, _ in archive(x, 8097)))
        self.assertTrue(diagnose(x))

    def test_proxy(self):
        self.assertEqual(resolve("生猪", ["养殖业"]), "养殖业")
        with self.assertRaises(ValueError):
            resolve("化学", ["化学制品", "化学原料"])

    def test_paired_cohort(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for i in range(8098, 8107):
                q = stamp(i)
                rows = [
                    dict(
                        period=q,
                        known=q,
                        industry="甲",
                        profit=(i % 4 + 1) * 1e8,
                        sales=(i % 4 + 1) * 10e8,
                        code="000001.SZ",
                    )
                ]
                if i == 8106:
                    rows.append(dict(rows[0], code="000002.SZ"))
                table(root / f"ytd-{q}.csv", rows)
            a = build(root, q, 9, "2026-12-29")[0]
            self.assertEqual((a["valid"], a["total"], a["m0"], a["sales_yi"]), (1, 2, 10, 40))

    def test_cli_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            table(p / "panel.csv", [row("养殖业", j) for j in range(8090, 8107)])
            (p / "meta.json").write_text(
                json.dumps({"as_of": "2026-12-29", "quarter": "2026-09-30"})
            )
            for cmd in [["scan"], ["turn", "生猪"]]:
                out = p / cmd[0]
                r = subprocess.run(
                    [
                        sys.executable,
                        str(ROOT / "cycle.py"),
                        *cmd,
                        "--panel",
                        str(p / "panel.csv"),
                        "--out",
                        str(out),
                    ],
                    capture_output=True,
                )
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertTrue((out / "report.md").exists())
            self.assertIn("代理", (p / "turn/report.md").read_text(encoding="utf8"))


class SnapshotTests(unittest.TestCase):
    def test_real_window_sensitivity(self):
        rows = read_panel(ROOT / "skills/shouzhuo-cycle/assets/reversal/panel.csv")
        a, m = screen(rows, "2026-12-29")
        self.assertEqual(len(a), 129)
        r = next(r for r in a if r["industry"] == "油服工程")
        self.assertEqual((r["samples"], r["hits"], r["short_freq"]), (40, 17, 37.5))
        self.assertTrue(r["sensitive"])
        self.assertEqual(len({v["industry"] for v in m["油服工程"]}), 40)
        self.assertTrue(all(v["industry"] != "油服工程" for v in m["油服工程"]))
        self.assertTrue(all(index(v["anchor"]) + 4 <= index(r["quarter"]) for v in m["油服工程"]))

    def test_history_truncation(self):
        rows = read_panel(ROOT / "skills/shouzhuo-cycle/assets/reversal/panel.csv")
        extra = [row("历史测试", i) for i in range(8070, 8095)]
        self.assertEqual(screen(rows, "2026-12-29"), screen(extra + rows, "2026-12-29"))

    def test_diagnostic_support(self):
        from turns import audit_summary

        x = audit_summary(
            [
                dict(status="观察", realised_lag=0, realised_pp=-1, quarter="2025-03-31"),
                dict(status="优先复核", realised_lag=None, realised_pp=None, quarter="2025-03-31"),
            ]
        )
        self.assertEqual(x[0]["valid"], 1)
        self.assertIsNone(x[1]["ratio"])
        self.assertEqual(x[2]["ratio"], 0)
