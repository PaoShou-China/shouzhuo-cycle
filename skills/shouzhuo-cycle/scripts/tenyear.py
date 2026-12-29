"""Descriptive valuation history only. Never join the 2021 bridge into training."""
from pathlib import Path
import json
import math
import statistics
from collections import defaultdict

ANCHOR = "2021-07-30"
EARLY = Path(__file__).resolve().parents[1]/"assets/early.json"


def month(day):
    return int(day[:4])*12 + int(day[5:7])


def finite(x):
    return x not in (None, "") and math.isfinite(float(x))


def percentile(values, now):
    return round(100 * (sum(v < now for v in values) + .5 * values.count(now)) / len(values), 2)


def monthly(history, day, current, column=1):
    """Prior 120 distinct completed calendar months. No padding or skipped gaps."""
    end = month(day)
    obs = {}
    for point in history:
        m = month(point[0])
        if end-120 <= m < end and len(point)>column and finite(point[column]) and point[column]>0:
            if m in obs:
                raise ValueError("duplicate month")
            obs[m] = point[column]
    if len(obs)!=120 or not finite(current) or float(current)<=0:
        return len(obs), None, None
    vals = list(obs.values())
    return 120, percentile(vals,float(current)), round(100*(statistics.median(vals)/float(current)-1),2)


def history(db, day, early=EARLY):
    """Map old constituents to their classification at the switch, not today's."""
    series = defaultdict(list)
    start = month(day)-120
    if early.exists():
        for code, records in json.loads(early.read_text()).items():
            for m, rec in sorted(records.items()):
                if start <= month(m) and m<'2018-01':
                    series[code].append([m, *[rec[k][0] if k in rec and rec[k][1]>=5 else None
                                             for k in ('pb','pe')]])
    if day>=ANCHOR and start<month(ANCHOR):
        old = defaultdict(lambda:[[],[]])
        for d,k,pb,pe in db.execute("""select a.day,b.industry,a.pb,a.pe from stock a
            join stock b on a.code=b.code and b.day=? where a.day>=? and a.day<?
            and b.industry is not null order by a.day""",(ANCHOR,'2018-01-01',ANCHOR)):
            if month(d)<start:
                continue
            for bucket,value in zip(old[d,k],(pb,pe)):
                if value and value>0:
                    bucket.append(value)
        for (d,k), pair in old.items():
            series[k].append([d,*[round(statistics.median(v),6) if len(v)>=5 else None for v in pair]])
    for k,d,pb,pe,npb,npe in db.execute("""select industry,day,pb,pe,positive_pb,positive_pe
             from sector where level=3 and day between ? and ? order by day""",(ANCHOR,day)):
        if month(d)>=start:
            series[k].append([d,pb if npb>=5 else None,pe if npe>=5 else None])
    return dict(series)


def ranks(points, row):
    out = {}
    for col,key in enumerate(('pb','pe'),1):
        value = row[key] if float(row['positive_'+key])>=5 else None
        count,rank,gap = monthly(points,row['day'],value,col)
        out[key+'_months']=count
        out[key+'_percentile']=rank
        if key=='pb':
            out['pb_to_prior_median_pct']=gap
            out['prior_months']=count
    return out
