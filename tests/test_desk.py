import copy,sys,unittest
from pathlib import Path
import pandas as pd
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'skills/shouzhuo-cycle/scripts'))
import desk,signals

class DeskTest(unittest.TestCase):
    def setUp(self):
        self.row=dict(industry='110101',name='种子',usable='True',n='10',pb='1',pb_percentile='12',
            gate='True',yoy=10,sales_breadth=60,acceleration=2,breadth=60,qoq=1,INVENTORY_n=8,
            INVENTORY_yoy=-2,CONSTRUCT_LONG_ASSET_n=9,CONSTRUCT_LONG_ASSET_yoy=-10)
        self.f=dict(industry='110101',candidate='True',window_start='2027-06-30',window_end='2027-09-30',adjusted='.41')
        self.tech=dict(eligible='True',volume_rank='12',base_ok='True')
        self.real=dict(output=dict(value=-4))
    def test_profit_turns_positive(self):
        a=desk.scenarios(dict(sales_yi=100,margin0=-1,pb=1,pb_to_prior_median_pct=30))
        self.assertEqual([x['profit'] for x in a['cases']],[-1.85,0,2.05])
        self.assertEqual([x['price'] for x in a['cases']],[-24,0,26])
        self.assertEqual(a['half'],15)
    def test_missing(self):
        self.assertIsNone(desk.scenarios({})['cases'][1]['profit'])
        self.assertIsNone(desk.flag(dict(self.row,INVENTORY_n=7),'INVENTORY'))
    def test_real_evidence_required(self):
        self.assertEqual(desk.triage(self.row,self.f,self.tech,self.real)['grade'],'重点研究')
        self.assertEqual(desk.triage(self.row,self.f,self.tech,{})['grade'],'观察')
        self.assertEqual(desk.triage(self.row,self.f,self.tech,self.real,True)['grade'],'暂缓')
    def test_stop(self):
        for extra in [dict(usable='False'),dict(industry='480101'),dict(yoy=-1,INVENTORY_yoy=15),
                      dict(yoy=-1,CONSTRUCT_LONG_ASSET_yoy=20)]:
            self.assertTrue(desk.triage(dict(self.row,**extra),self.f,self.tech,self.real)['veto'])
    def test_physical_dates(self):
        m=dict(series='output_yoy',industry='水泥',value='-3',period='2026-11-30',available_cn='2026-12-15',url='nbs')
        self.assertFalse(signals.context('水泥制造',[m],[],'2026-12-14'))
        self.assertIn('output',signals.context('水泥制造',[m],[],'2026-12-15'))
        self.assertFalse(signals.context('水泥制造',[m],[],'2027-03-15'))
        r=dict(symbol='V',day='2026-12-10',status='ok',change_20_pct='-10')
        self.assertIn('stock',signals.context('氯碱',[],[r],'2026-12-15'))
        self.assertFalse(signals.context('氯碱',[],[r],'2026-12-16'))
    def test_paired(self):
        a=pd.DataFrame(dict(industry=['1']*6))
        b=pd.DataFrame(dict(INVENTORY=[2]*5+[100]))
        c=pd.DataFrame(dict(INVENTORY=[1]*5+[None]))
        s=pd.DataFrame(dict(n=[6]),index=['1'])
        signals.paired(a,s,5,{1:c,5:b})
        self.assertEqual(s.inventory.iloc[0],100)
        s.n=7
        signals.paired(a,s,5,{1:c,5:b})
        self.assertTrue(pd.isna(s.inventory.iloc[0]))
    def test_leaders(self):
        a=pd.DataFrame(dict(industry=['1']*3,sales0=[1,9,8],profit0=[1,2,3]),index=pd.Index(['01','02','03'],name='code'))
        self.assertEqual(signals.leaders(a,{}).code.tolist(),['02','03'])
    def test_baseline(self):
        d=dict(updated='2026-12-28',day='2026-12-28',rows=[self.row],forecast=[self.f],representatives=[])
        desk.build(d)
        self.assertIsNone(d['desk']['compare'])
        self.assertEqual(d['desk']['rows']['110101']['etf'],'159698')
        new=copy.deepcopy(d)
        new['updated']='2026-12-29'
        new['forecast'][0]['adjusted']='.44'
        desk.build(new,d)
        self.assertEqual(len(new['desk']['events']),1)
        rerun=copy.deepcopy(new)
        desk.build(rerun,new)
        self.assertEqual(new['desk'],rerun['desk'])
