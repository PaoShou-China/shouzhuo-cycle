import unittest, sys, os, tempfile
from pathlib import Path
from datetime import date
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/shouzhuo-cycle/scripts"))
import enrich as e
import sw


class PublicTests(unittest.TestCase):
    def doc(self, title, rows):
        a = "<title>" + title + '</title><meta name="PubDate" content="2026/12/23 10:00">'
        return (
            a
            + "<table>"
            + "".join("<tr>" + "".join("<td>" + s + "</td>" for s in r) + "</tr>" for r in rows)
            + "</table>"
        )

    def test_prices(self):
        d = self.doc(
            "2026年11月份工业生产者出厂价格",
            [
                ["环比", "同比"],
                ["材料", "1", "1", "3"],
                ["三、主要行业出厂价格"],
                ["食品制造业", "-1", "2", "0"],
            ],
        )
        x = e.parse_nbs(d + d, "source", "ppi")
        self.assertEqual([r["value"] for r in x], [-1, 2])
        self.assertEqual(x[0]["period"], "2026-11-30")

    def test_value(self):
        d = self.doc(
            "2026年11月份规模以上工业增加值",
            [
                ["绝对量", "同比增长"],
                ["主要行业增加值"],
                ["电力", "…", "4", "…", "2"],
                ["规模以上工业主要产品产量"],
                ["水泥（万吨）", "10", "-5", "120", "0"],
            ],
        )
        x = e.parse_nbs(d, "source", "production")
        self.assertEqual(x[1]["unit"], "万吨")
        self.assertEqual(x[1]["industry"], "水泥")
        self.assertEqual(x[2]["value"], -5)

    def test_profit(self):
        d = self.doc(
            "2026年1—11月份全国规模以上工业企业利润",
            [
                ["行业", "营业收入", "营业成本", "利润总额"],
                ["金额（亿元）"],
                ["电力", "10", "7", "8", "10", "-2", "由盈转亏"],
            ],
        )
        x = e.parse_nbs(d, "u", "profit")
        self.assertEqual(len(x), 5)
        self.assertEqual(x[-1]["value"], -2)
        with self.assertRaises(ValueError):
            e.parse_nbs(d.replace("亿元", "万元"), "u", "profit")

    def test_pig(self):
        doc = (
            self.doc("周报", [])
            + "采集日为12月17日"
            + "".join(n + "平均价格1 2.20元/公斤" for n in e.PIG.values())
        )
        r = e.parse_pig(doc, "url")
        self.assertEqual(r["piglet"], 12.2)
        self.assertEqual(r["period"], "2026-12-17")
        with self.assertRaises(ValueError):
            e.parse_pig(doc.replace("豆粕", "其他"), "url")

    def test_accounts(self):
        co = [dict(code=k, industry="甲", period="2025-12-31", known="2026-03-01") for k in "AB"]
        data = {}
        for y in (2024, 2025):
            data["CASHFLOW", str(y) + "-12-31"] = [
                dict(
                    SECUCODE=k,
                    NOTICE_DATE="2026-02-01" if k == "A" else "2026-07-01",
                    CONSTRUCT_LONG_ASSET=(y - 2023) * 1e8,
                    NETCASH_OPERATE=-1,
                )
                for k in "AB"
            ]
        r = e.aggregate(data, co, "2025-12-31", "2026-03-30")[0]
        self.assertEqual((r["capex_n"], r["capex_yoy"], r["capex_yi"]), (1, 100, 2))
        self.assertIsNone(r["ocf_yoy"])
        self.assertEqual(r["book_inventory_n"], 0)

    def test_no_future(self):
        x = dict(
            industry="医药制造业",
            series="ppi_yoy",
            period="2026-11-30",
            available_cn="2026-12-09 09:30",
            value=-2,
        )
        self.assertIsNone(
            e.context([dict(industry="中药Ⅱ")], [x], [], "2026-12-08")[0]["ppi_yoy_value"]
        )
        self.assertEqual(
            e.context([dict(industry="中药Ⅱ")], [x], [], "2026-12-09")[0]["ppi_yoy_value"], -2
        )

    def test_archive(self):
        hh = e.read(e.HOME / "assets/hog-weekly.csv")
        self.assertEqual(len({x["period"] for x in hh}), 8)
        self.assertTrue(all(x["available_cn"][:10] >= x["period"] for x in hh))


class AuthorizedTests(unittest.TestCase):
    def test_proxy(self):
        rows = [
            dict(ts_code="801010.SI", trade_date=t, pb=v)
            for t, v in [("20260130", 1), ("20260101", 2), ("20260225", None), ("20260315", 3)]
        ]
        x = sw.monthly(rows, "159865", date(2026, 3, 31))
        self.assertEqual(len(x), 1)
        self.assertEqual((x[0]["value"], x[0]["known_at"]), (1, "2026-01-30 23:59"))

    @patch.dict(os.environ, {}, clear=True)
    def test_no_token(self):
        with self.assertRaises(ValueError):
            sw.query("sw_daily", {}, [])

    @patch("sw.query")
    def test_years(self, m):
        r = dict(ts_code="801010.SI", trade_date="20260102", close=5)
        m.side_effect = [[], [r]]
        self.assertEqual(sw.valuations("801010.SI", date(2025, 12, 31), date(2026, 1, 2)), [r])
        self.assertEqual(m.call_count, 2)

    @patch("sw.query")
    def test_members(self, m):
        r = dict(l1_code="801010.SI", is_new="Y", in_date="20250301", out_date=None)
        m.side_effect = [[r], [dict(r, is_new="N", out_date="20260301")]]
        self.assertEqual(len(sw.membership("801010.SI", "l1")), 2)

    @patch("sw.query")
    def test_truncation(self, m):
        m.return_value = [{}] * 2000
        with self.assertRaises(ValueError):
            sw.membership("801010.SI", "l1")
