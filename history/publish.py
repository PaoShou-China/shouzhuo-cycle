"""Merge only validated monthly aggregates into a previously verified dashboard."""
from pathlib import Path
import json
import sys
import math
from datetime import date
root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import dashboard, daily, tenyear


def merge(archive, snapshot, groups):
    if not set(archive)<=set(groups) or len(archive)<10:
        raise ValueError("unexpected industry coverage")
    permitted = {'2016-12'} | {f'2017-{i:02}' for i in range(1,13)}
    for code,points in archive.items():
        if not set(points)<=permitted:
            raise ValueError("bad month")
        for item in points.values():
            if not item or not set(item)<={'pb','pe'}:
                raise ValueError("unrecognized metric")
            for value,n in item.values():
                if not isinstance(n,int) or not 5<=n<=len(groups[code]) or not math.isfinite(value) or value<=0:
                    raise ValueError("bad observation")
    import copy
    d = copy.deepcopy(snapshot)
    for code,points in d['hist'].items():
        prefix=[]
        for m,item in sorted(archive.get(code,{}).items()):
            if tenyear.month(d['day'])-120<=tenyear.month(m):
                prefix.append([m,*[item[k][0] if k in item else None for k in ('pb','pe')]])
        d['hist'][code]=prefix+[r for r in points if r[0]>='2018-01']
    dashboard.annotate(d)
    if "desk" in d:
        import desk
        desk.build(d,snapshot)
    daily.verify(d,snapshot,date.fromisoformat(d['updated']))
    for k in ('pb','pe'):
        n=sum(bool(r[k+'_percentile']) for r in d['rows'])
        print(k,n)
        if n<1:
            raise ValueError('no complete histories')
    return d


if __name__=='__main__':
    archive=json.loads(Path(sys.argv[1]).read_text())
    groups=json.loads((root/'history/cohort.json').read_text())
    updated=merge(archive,json.loads(daily.PUBLIC.read_text()),groups)
    for path,obj in [(tenyear.EARLY,archive),(daily.PUBLIC,updated)]:
        path.write_text(json.dumps(obj,separators=(',',':'),ensure_ascii=False,allow_nan=False))
