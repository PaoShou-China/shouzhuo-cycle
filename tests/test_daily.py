from datetime import date
import json
import unittest
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from daily import PUBLIC, quarter, verify, revalue


class Daily(unittest.TestCase):
    def setUp(self):
        self.old = json.loads(PUBLIC.read_text())
        self.day = date.fromisoformat(self.old["updated"])

    def test_boundaries(self):
        self.assertEqual([quarter(date(2027,m,1)) for m in (1,4,5,8,9,10,11)],
            ["2026-09-30"]*2 + ["2027-03-31"]*2 + ["2027-06-30"]*2 + ["2027-09-30"])

    def test_published(self):
        verify(self.old, self.old, self.day)

    def test_regressions(self):
        for changes in (dict(day="2000-01-01"), dict(rows=self.old["rows"][:20]),
                        dict(hist={}), dict(forecast=[]), dict(quarter="2099-09-30"),
                        dict(rows=self.old["rows"][:-1]+[self.old["rows"][0]])):
            with self.assertRaises(ValueError):
                verify(dict(self.old, **changes), self.old, self.day)

    def test_reprice(self):
        row = dict(industry="123456",paired="6",prior_months="120",positive_pb="6",
                   delta="1",qoq="2",breadth="60",ex0="3",ex1="2",ex4="1")
        history = [[f"{year}-{m:02}-10",2] for year in range(2016,2026) for m in range(1,13)]
        old = dict(day="2026-01-01",quarter="2025-09-30",updated="2026-01-02",rows=[row],
                   hist={"123456":history+[["2026-01-01",.5]]},forecast=[])
        prices = [dict(TRADE_DATE="2026-01-05",SECURITY_CODE=str(i),PB_MRQ=1,PE_TTM=-5)
                  for i in range(6)]
        groups = [dict(symbol=str(i),start_date="2020-01-01",industry_code="123456")
                  for i in range(6)]
        new = revalue(old,prices,groups,date(2026,1,5))
        self.assertEqual(new["rows"][0]["robust"],"True")
        self.assertEqual(len(new["hist"]["123456"]),121)
        self.assertEqual(new["model_date"],"2026-01-02")
        with self.assertRaises(ValueError):
            revalue(new,prices,groups,date(2026,1,6))
