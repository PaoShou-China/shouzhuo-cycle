import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path
from subprocess import check_output

ROOT=Path(__file__).resolve().parents[1]
SKILL=ROOT/"skills/shouzhuo-cycle"
sys.path.insert(0,str(SKILL/"scripts"))
from query import records,sources
from score import evaluate

def run(*args,cwd=None):
    return check_output([sys.executable,str(ROOT/"cycle.py"),*args],cwd=cwd,encoding="utf8")

class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.demo=json.loads((SKILL/"assets/demo.json").read_text("utf8"))

    def test_release_minute(self):
        for at,v in [("09:29",9.7),("09:30",9.8)]:
            self.assertEqual(json.loads(run("price","生猪","--as-of","2026-12-24T"+at))[0]["value"],v)

    def test_no_lookahead(self):
        self.assertFalse(records("焦煤","2025-01-01 23:59"))

    def test_retired(self):
        out=json.loads(run("price","PVC","--as-of","2026-01-14","--last","2"))
        self.assertEqual([r["value"] for r in out],[4483,None])

    def test_coal(self):
        out=json.loads(run("price","焦煤","--as-of","2026-12-24","--last","2"))
        self.assertEqual([r["value"] for r in out],[2150,2150])

    def test_coverage(self):
        with (SKILL/"assets/quotes.csv").open(encoding="utf-8-sig") as f:
            r=list(csv.reader(f))[1:]
        self.assertEqual(len(set(x[1] for x in r)),67)
        self.assertEqual(sum(bool(x[4]) for x in r),3350)
        self.assertTrue(all(x[1]<=x[2] and x[-1].startswith('https://www.stats.gov.cn/') for x in r))

    def test_catalogue(self):
        self.assertGreaterEqual(len(sources("")),48)
        self.assertTrue(all(len(x)==5 and None not in x for x in sources("")))
        for term in ("930707","931946","种子","PVC","白酒","焦煤","生猪"):
            self.assertTrue(sources(term))

    def test_budget(self):
        result=json.loads(run("score"))
        self.assertEqual((result["observed_points"],result["industry_budget_cap_pct"]),(80,50))

    def test_missing_supply(self):
        del self.demo["metrics"]["demand_minus_supply"]
        v=evaluate(self.demo)
        self.assertEqual((v["observed_points"],v["coverage_pct"],v["industry_budget_cap_pct"]),(76,96,0))

    def test_invalid(self):
        self.demo["metrics"]["pb_rank"]=101
        with self.assertRaises(ValueError):evaluate(self.demo)

    def test_real_requires_evidence(self):
        self.demo["demo"]=False
        self.assertEqual(evaluate(self.demo)["industry_budget_cap_pct"],0)

    def test_sqlite_replay(self):
        with tempfile.TemporaryDirectory() as d:
            for _ in range(2):run("import",cwd=d)
            self.assertEqual(records("焦煤","2026-09-01",Path(d)/"sector.sqlite"),records("焦煤","2026-09-01"))

if __name__=="__main__":unittest.main()
