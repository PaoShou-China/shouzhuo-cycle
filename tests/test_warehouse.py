"""Release dates, deduplication, mixed vintages and public table fixtures."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
import sqlite3, sys, subprocess, json

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/shouzhuo-cycle/scripts"))
import warehouse as wh
import leading, agri, coverage_report, research_link


class DBTests(TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(wh.DDL)

    def tearDown(self):
        self.db.close()

    def entry(self, n=1, at="2026-11-15 10:00", unit="万吨", basis=""):
        return wh.row("commodity", "乙", "销量", "2026-10-31", at, n, unit, "source", basis)

    def test_release(self):
        wh.add(self.db, self.entry())
        self.assertEqual(list(wh.visible(self.db, "2026-11-15T09:59")), [])
        self.assertEqual(list(wh.visible(self.db, "2026-11-15T10:00"))[0]["value"], 1)

    def test_revise(self):
        self.assertEqual(wh.add(self.db, self.entry()), 1)
        self.assertEqual(wh.add(self.db, self.entry()), 0)
        wh.add(self.db, self.entry(2, "2026-12-20"))
        self.assertEqual(list(wh.visible(self.db, "2026-11-20"))[0]["value"], 1)
        self.assertEqual(list(wh.visible(self.db, "2026-12-20"))[0]["value"], 2)

    def test_vintage(self):
        for b in ["2025/26", "2026/27（11月预测）"]:
            wh.add(self.db, self.entry(basis=b))
        self.assertEqual(len(list(wh.visible(self.db, "2026-12-15"))), 2)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            self.entry(float("inf"))
        with self.assertRaises(ValueError):
            self.entry(at="2026-10-01")
        wh.add(self.db, self.entry())
        with self.assertRaises(ValueError):
            wh.add(self.db, self.entry(2))
        with self.assertRaises(ValueError):
            wh.add(self.db, self.entry(2, "2026-12-01", "吨"))

    def test_scoring_map(self):
        m = coverage_report.metadata()
        self.assertEqual(
            (len(m), sum(x["weight"] for x in m), sum(x["core"] for x in m)), (22, 100, 6)
        )

    def test_time_gate(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            db = root / "test.sqlite"
            cmd = [sys.executable, str(ROOT / "cycle.py"), "data"]
            for i in range(2):
                subprocess.run(
                    cmd
                    + [
                        "build",
                        "--db",
                        str(db),
                        "--out",
                        str(root / str(i)),
                        "--as-of",
                        "2026-12-29",
                    ],
                    check=True,
                    capture_output=True,
                )
            self.assertFalse(
                sum(json.loads((root / "1/coverage.json").read_text())["inserted"].values())
            )
            r = subprocess.run(
                cmd + ["find", "生猪", "--db", str(db), "--as-of", "2026-12-20", "--limit", "1"],
                capture_output=True,
                check=True,
            )
            self.assertLessEqual(json.loads(r.stdout)["rows"][0]["known_at"][:10], "2026-12-20")

    def test_map(self):
        r = dict(entity="非金属矿物制品业", dataset="capacity", metric="utilization")
        self.assertTrue(research_link.applicable("水泥", r))
        self.assertFalse(research_link.applicable("中药Ⅱ", r))


class TableTests(TestCase):
    def page(self, title, rows):
        return (
            "<title>"
            + title
            + '</title><meta name="PubDate" content="2026/12/18 10:00"><table>'
            + "".join("<tr>" + "".join("<td>" + s + "</td>" for s in r) + "</tr>" for r in rows)
            + "</table>"
        )

    def test_capacity(self):
        t = self.page(
            "2026年三季度全国规模以上工业产能利用率",
            [
                ["行业", "三季度"],
                ["产能利用率", "同比（百分点）"],
                ["其中：食品制造业", "71", "-2", "80", "1"],
            ],
        )
        r = leading.parse(t, "test", "capacity")
        self.assertEqual([x["unit"] for x in r], ["%", "百分点"])
        self.assertEqual((r[1]["period"], r[1]["value"]), ("2026-09-30", -2))

    def test_realestate(self):
        t = self.page(
            "2026年1—11月份全国房地产市场基本情况",
            [
                ["指标", "绝对量", "同比增长（%）"],
                ["房屋新开工面积（万平方米）", "100", "-2"],
                ["其中：住宅", "50", "3"],
            ],
        )
        self.assertEqual(len(leading.parse(t + t, "test", "estate")), 2)

    def test_pmi_guard(self):
        t = self.page(
            "2026年11月中国采购经理指数运行情况",
            [["PMI", "原材料库存", "新订单"], ["2026年11月"] + ["50"] * 6],
        )
        with self.assertRaises(ValueError):
            leading.parse(t, "test", "pmi")

    def test_casde(self):
        t = self.page(
            "CASDE", [["", "2025/26", "2026/27（12月预测）"], ["万吨"], ["种子用量", "125", "126"]]
        ).replace("<table>", "中国玉米供需平衡表<table>")
        self.assertEqual([r["status"] for r in agri.crops(t, "test")], ["reported", "forecast"])
        with self.assertRaises(ValueError):
            agri.crops(t.replace("万吨", "亿吨"), "test")

    def test_herbs(self):
        rows = [["序号", "类别", "本期指数", "幅度"], ["", "大盘", "100", "1%"]] + [
            [str(i), str(i), "100", "-0.2%"] for i in range(1, 13)
        ]
        t = "2026年12月第一期亳州中药材价格大盘指数为100点" + self.page("市场", rows)
        self.assertEqual(len(agri.herbs(t, "test")), 26)
        with self.assertRaises(ValueError):
            agri.herbs(t.replace("100点", "99点"), "test")

    def test_csi_code(self):
        with self.assertRaises(ValueError):
            leading.csi_url("../keys")
        self.assertTrue(leading.csi_url("931946").endswith("931946indicator.xls"))
