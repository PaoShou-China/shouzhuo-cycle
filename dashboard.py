"""Build a personal dashboard outside the GitHub Pages publishing directory."""
import csv,json,sqlite3,argparse,hashlib
from pathlib import Path
BASE=Path(__file__).resolve().parent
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
            for k,d,v in c.execute("select industry,day,pb from sector where level=3 and day between '2021-07-30' and ? order by day",(meta['price_day'],)):
                if v is not None:hist.setdefault(k,[]).append([d,round(v,4)])
    data=dict(rows=rows,hist=hist,day=meta['price_day'],quarter=meta['quarter'],**{n:read(n) for n in ('forecast','evaluation','representatives','receipts','vintage')})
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
