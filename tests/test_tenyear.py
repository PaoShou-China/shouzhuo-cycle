from datetime import date, timedelta
from pathlib import Path
import json,sys,tempfile,unittest

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import dashboard
from tenyear import monthly, ranks
from radar import delay,index,predict,pd,technical
from replay import Evidence


class Decade(unittest.TestCase):
    def setUp(self):
        self.months=[[f"{year}-{m:02}",2.,10.] for year in range(2016,2026) for m in range(1,13)]
        self.day="2026-01-10"

    def test_window(self):
        self.assertEqual(monthly(self.months,self.day,2),(120,50,0))
        obs=[["2015-12",900,1]]+self.months+[[self.day,0.1,1]]
        self.assertEqual(monthly(obs,self.day,1),(120,0,100))
        self.assertEqual(monthly(obs,self.day,12,2)[1],100)

    def test_gap_and_duplicate(self):
        self.months[20][1]=None
        self.assertEqual(monthly(self.months,self.day,1),(119,None,None))
        self.assertEqual(monthly(self.months,self.day,10,2)[1],50)
        with self.assertRaises(ValueError):
            monthly(self.months+self.months[:1],self.day,1)

    def test_thin(self):
        r=ranks(self.months,dict(day=self.day,pb=2,pe=10,positive_pb=4,positive_pe=5))
        self.assertIsNone(r["pb_percentile"])
        self.assertEqual(r["pe_percentile"],50)

    def test_forward_anchor(self):
        t=index("2026-09-30")
        self.assertEqual(delay(t,"2026-12-29"),0)
        self.assertEqual(delay(t,"2026-12-31"),1)
        self.assertEqual(delay(t,"2027-04-30"),2)
        with self.assertRaises(ValueError):
            delay(t,"2027-09-30")

    def test_disclosure_gap_embargo(self):
        f=pd.DataFrame([dict(t=t,offset=1,industry=str(i),usable=True,lag=2 if t==4 else 0,
                            delta=-1,qoq=1,breadth=50,yoy=0,margin0=-1)
                        for t in (3,4,9) for i in range(50)])
        self.assertTrue(predict(f,9).hits.eq(0).all())
        f.loc[f.t==9,"delta"]=1
        self.assertTrue(predict(f,9).empty)

    def test_volume(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"vol.csv"
            a=pd.DataFrame(dict(code="000001",day=pd.date_range(end="2026-12-25",periods=530,freq="W-FRI"),
                                volume=100,close=100))
            for n,valid in [(156,False),(530,True)]:
                a.tail(n).to_csv(path,index=False)
                val=technical(path,"2026-12-29").iloc[0].volume_rank
                self.assertEqual(pd.notna(val),valid)
                if valid:self.assertEqual(val,50.)

    def test_long_adjusted_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"week.csv"
            a=pd.DataFrame(dict(code="000333",day=pd.date_range(end="2026-12-25",periods=540,freq="W-FRI"),
                                volume=100,close=100))
            a.loc[0,"close"]=-1
            other=a.assign(code="000999")
            other.loc[539,"close"]=0
            pd.concat([a,other]).to_csv(path,index=False)
            t=technical(path,"2026-12-29")
            self.assertEqual(t.index.tolist(),["000333"])
            self.assertEqual(t.iloc[0].volume_rank,50.)

    def test_attention(self):
        rows=[dict(code="000001",period=m+"-10",known_at=m+"-11 10:00",field=k,value=1,source="test")
              for m,_,_ in self.months+[["2026-01",1,1]] for k in ("fund_share","turnover_share")]
        self.assertNotIn("fund_rank", Evidence(rows[2:]).snapshot("000001","2026-01-28"))
        for k in ("fund_rank","turnover_rank"):
            self.assertEqual(Evidence(rows).snapshot("000001","2026-01-28")[k],50)

    def test_live_candidates(self):
        d=json.loads((root/"docs/latest.json").read_text())
        self.assertEqual(d["schema"],2)
        by_id={x["industry"]:x for x in d["rows"]}
        for f in d["forecast"]:
            r=by_id[f["industry"]]
            self.assertLessEqual(float(r["delta"]),0)
            self.assertEqual(f["candidate"]=="True",float(f["adjusted"])>float(f["prior_rate"]) and bool(f["window_start"]))
            if f["window_start"]:
                self.assertGreater(f["window_start"],d["updated"])
                self.assertLessEqual(date.fromisoformat(f["window_end"]),date.fromisoformat(d["updated"])+timedelta(days=366))
