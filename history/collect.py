"""One-off sector medians for the pre-2018 gap. Never used for backtesting."""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json, math, statistics, time
import akshare as ak

folder = Path(__file__).parent
groups = json.loads((folder/'cohort.json').read_text())
months = ['2016-12'] + [f'2017-{i:02}' for i in range(1,13)]
cache = Path('local/early')
cache.mkdir(parents=True,exist_ok=True)

def series(job):
    code, key = job
    path = cache/(code+key+'.json')
    if path.exists():
        return json.loads(path.read_text())
    try:
        time.sleep(.35)
        a = ak.stock_zh_valuation_baidu(code, '市净率' if key=='pb' else '市盈率(TTM)', '全部')
        out = {}
        for d,v in sorted(zip(a.date.astype(str),a.value)):
            if d[:7] in months and math.isfinite(float(v)):
                out[d[:7]]=float(v)
        if len(a): path.write_text(json.dumps(out))
        return out
    except Exception as exc:
        if '403' in str(exc) or '429' in str(exc):
            raise
        return {}

output = {}
priority = ['110702','110101','340501','740102','350206','340702']
with ThreadPoolExecutor(4) as pool:
    for i,k in enumerate(sorted(groups,key=lambda k:priority.index(k) if k in priority else 10)):
        rec = {}
        for key in ('pb','pe'):
            data = list(pool.map(series,[(c,key) for c in groups[k]]))
            for m in months:
                v = [s[m] for s in data if s.get(m,0)>0]
                if len(v)>=5:
                    rec.setdefault(m,{})[key]=[round(statistics.median(v),6),len(v)]
        if rec: output[k]=rec
        print(i,k,len(rec),len(output),flush=True)
        if i>=5 and not output:
            raise ValueError('No usable history')
Path('local/early.json').write_text(json.dumps(output,sort_keys=True,separators=(',',':')))
