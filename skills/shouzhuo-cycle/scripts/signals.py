"""Quarterly supply / demand proxies, with a separate observational layer."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import csv
import json
import math
from pathlib import Path

from panel import stamp,index
from feeds import Client

def statements(cache, fin, quarter, cut):
    """Cache older public statement pages. Always re-fetch the latest two quarters."""
    from enrich import statement
    client=Client(cache)
    current=Client(fin/'recent', True)
    def task(t):
        q=stamp(t)
        c=current if t>=index(quarter)-1 else client
        items=defaultdict(dict)
        for kind,key in [('BALANCE','INVENTORY'),('CASHFLOW','CONSTRUCT_LONG_ASSET')]:
            rows=c.attempt(kind+q,statement,kind,q)
            for x in rows:
                if x.get("NOTICE_DATE") and x["NOTICE_DATE"][:10]<=cut and x.get(key) is not None:
                    items[x["SECUCODE"][:6]][key]=x[key]
        if items:
            (fin/f"physical-{q}.json").write_text(json.dumps(items))
        return len(items)
    with ThreadPoolExecutor(2) as pool:
        counts=list(pool.map(task,range(index(quarter),index(quarter)-32,-1)))
    print("Statement coverage",counts,flush=True)
    if client.errors or current.errors:
        print("::warning::Statement gaps, falling back to matched financial evidence",len(client.errors)+len(current.errors))

def load(folder):
    import pandas as pd
    return {index(f.stem[9:]):pd.DataFrame.from_dict(json.loads(f.read_text()),orient="index")
            for f in folder.glob('physical-*.json')}

def paired(company,s,t,book):
    import pandas as pd
    # Use the same companies on both sides, restrict thin samples.
    if t not in book or t-4 not in book:
        return
    for k,label in [('INVENTORY','inventory'),('CONSTRUCT_LONG_ASSET','investment')]:
        if any(k not in book[j] for j in (t,t-4)):
            continue
        a=company[['industry']].join(book[t][k].rename('now')).join(book[t-4][k].rename('prev')).dropna()
        g=a.groupby('industry')
        sums=g[['now','prev']].sum()
        n=g.size().reindex(s.index,fill_value=0)
        ratio=100*(sums['now']/sums.prev.where(sums.prev>0)-1)
        s[label]=ratio.where((n>=5)&(n>=.8*s.n))
        s[k+'_n']=n
        s[k+'_yoy']=ratio

def leaders(company,names):
    c=company[company.sales0>0].reset_index().sort_values(
        ['industry','sales0','code'],ascending=[True,False,True]).groupby("industry").head(2).copy()
    c["company"]=c.code.map(names).fillna("")
    return c[['industry','code','company','sales0','profit0']]

# Context proxies, not exact product consumption or national inventories.
PRODUCTION={'水泥制造':'水泥','玻璃制造':'平板玻璃','氯碱':'烧碱（折100％）','铝':'其中：原铝（电解铝）',
'动力煤':'原煤','焦炭Ⅲ':'焦炭','集成电路制造':'集成电路','光伏电池组件':'太阳能电池（光伏电池）',
'板材':'钢材','长材':'钢材','综合乘用车':'汽车','电动乘用车':'其中：新能源汽车','核力发电':'核能发电量',
'水力发电':'水力发电量','火力发电':'火力发电量','风力发电':'风力发电量','光伏发电':'太阳能发电量',
'燃气Ⅲ':'天然气','机器人':'工业机器人','机床工具':'金属切削机床'}
RECEIPTS={'氯碱':('V','PVC'),'焦煤':('JM','焦煤'),'焦炭Ⅲ':('J','焦炭'),'纯碱':('SA','纯碱'),
'玻璃制造':('FG','玻璃'),'长材':('RB','螺纹钢'),'板材':('HC','热卷'),'铜':('CU','铜'),
'铝':('AL','铝'),'镍':('NI','镍'),'铅锌':('ZN','锌'),'煤化工':('MA','甲醇'),'铁矿石':('I','铁矿石'),
'氮肥':('UR','尿素'),'合成树脂':('PP','聚丙烯'),'冶钢辅料':('SF','硅铁')}
def number(x):
    try:
        v=float(x)
        return v if math.isfinite(v) else None
    except (TypeError,ValueError):
        return None

def context(name,macro,receipts,cut):
    result={}
    def age(s):
        return (date.fromisoformat(cut)-date.fromisoformat(s)).days
    for r in sorted(macro,key=lambda x:x["period"]):
        if (r["series"]=="output_yoy" and r["industry"]==PRODUCTION.get(name)
            and r['available_cn'][:10]<=cut and 0<=age(r['period'])<=75 and number(r['value']) is not None):
            result['output']=dict(label=r['industry'],day=r['period'],value=float(r['value']),url=r['url'])
    if name in RECEIPTS:
        code,label=RECEIPTS[name]
        for r in receipts:
            if (r['symbol']==code and r['status']=='ok' and 0<=age(r['day'])<=5
                    and number(r.get('change_20_pct')) is not None):
                result['stock']=dict(label=label,day=r['day'],value=float(r['change_20_pct']))
    return result
