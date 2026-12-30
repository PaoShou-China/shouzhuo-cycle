"""Build a personal dashboard outside the GitHub Pages publishing directory."""
import sys
import csv,json,sqlite3,argparse,hashlib
from pathlib import Path
BASE=Path(__file__).resolve().parent
sys.path.insert(0,str(BASE/'skills/shouzhuo-cycle/scripts'))
import tenyear

def annotate(data):
    data['schema']=2
    for r in data['rows']:
        stats=tenyear.ranks(data['hist'].get(r['industry'],[]),r)
        r.update({k:str(v) if v is not None else '' for k,v in stats.items()})
        def number(k):
            return float(r[k]) if r.get(k) else float('nan')
        gate=(r['usable']=='True' and number('pb_percentile')<=20 and number('pb')<=1.5
              and number('negative_pe_pct')>=25)
        turn=gate and number('delta')>0 and number('qoq')>0 and number('breadth')>=50
        robust=turn and number('ex0')>number('ex1') and number('ex0')>number('ex4')
        r.update(gate=str(gate),turn=str(turn),robust=str(robust))
    sectors={r['industry']:r for r in data['rows']}
    for f in data['forecast']:
        r=sectors[f['industry']]
        f['gate']=r['gate']
        f['candidate']=str(r['usable']=='True' and float(r['delta'])<=0
                           and float(f['adjusted'])>float(f['prior_rate'])
                           and bool(f['window_start']) and f['window_start']>data.get('updated',data['day']))
    data['forecast'].sort(key=lambda f:(-float(f['adjusted']),-float(f['freq']),f['industry']))

def build(run,out):
    meta=json.loads((run/'done.json').read_text())
    def read(name):
        f=run/(name+'.csv')
        if f.name not in meta['hashes']:return []
        if hashlib.sha256(f.read_bytes()).hexdigest()!=meta['hashes'][f.name]:raise ValueError(f)
        with f.open(encoding='utf-8-sig') as h:return list(csv.DictReader(h))
    rows=read('screen')
    if not rows or len(rows)!=meta['sectors']:raise ValueError('incomplete')
    hist={}
    db=run/'frozen/universe.sqlite'
    if db.exists():
        if hashlib.sha256(db.read_bytes()).hexdigest()!=meta['frozen_hashes'][db.name]:raise ValueError(db)
        with sqlite3.connect(db.resolve().as_uri()+'?mode=ro',uri=True) as c:
            hist=tenyear.history(c,meta['price_day'])
    data=dict(rows=rows,hist=hist,day=meta['price_day'],quarter=meta['quarter'],**{n:read(n) for n in ('forecast','evaluation','representatives','receipts','vintage','leaders','macro')})
    data["updated"]=meta["as_of"]
    annotate(data)
    import desk
    desk.build(data)
    text=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
    if (BASE/'docs') in out.resolve().parents:raise ValueError('请将个人数据保存在 docs 之外')
    out.mkdir(parents=True,exist_ok=True)
    (out/'Shouzhuo.json').write_text(text,encoding='utf8')
    template=(BASE/'docs/index.html').read_text(encoding='utf8')
    (out/'Shouzhuo.html').write_text(template.replace('/*snapshot*/null',text),encoding='utf8')
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('run',type=Path)
    p.add_argument('--out',type=Path,default=BASE/'local/dashboard')
    a=p.parse_args()
    build(a.run,a.out)
