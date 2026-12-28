"""按当时可见信息查询公开数据，或检索数据来源。"""
import argparse
import csv
import json
import sqlite3
from datetime import datetime
from pathlib import Path

HOME = Path(__file__).resolve().parents[1]
ALIASES = {"pvc":"聚氯乙烯", "猪价":"生猪", "煤焦":"焦煤", "主焦煤":"焦煤", "铜价":"电解铜"}

def records(keyword, cutoff, db=None):
    term = ALIASES.get(keyword.lower(), keyword)
    if db:
        with sqlite3.connect(Path(db).resolve().as_uri()+"?mode=ro", uri=True) as con:
            rows = con.execute("SELECT * FROM nbs WHERE published_cn<=?", (cutoff,)).fetchall()
    else:
        with (HOME/"assets/quotes.csv").open(encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            next(reader)
            rows = list(reader)
    history = {}
    for period,end,pub,name,value,unit,change,pct,status,url in sorted(rows,key=lambda x:x[1]):
        if pub > cutoff or term not in name:
            continue
        history.setdefault(name, []).append(dict(period=period,end=end,published=pub,product=name,
            value=float(value) if value is not None and value!="" else None,unit=unit,status=status,url=url))
    return history

def sources(term):
    with (HOME/"references/sources.tsv").open(encoding="utf-8") as f:
        return [r for r in csv.DictReader(f,delimiter="\t") if term.casefold() in " ".join(r.values()).casefold()]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="action",required=True)
    s=sub.add_parser("sources")
    s.add_argument("term",nargs="?",default="")
    q=sub.add_parser("price")
    q.add_argument("term")
    q.add_argument("--as-of",required=True,help="北京时间 YYYY-MM-DD 或 YYYY-MM-DDTHH:MM")
    q.add_argument("--last",type=int,default=1)
    q.add_argument("--db",help="可选，使用 database.py 生成的 SQLite 文件")
    args=p.parse_args()
    if args.action=="sources":
        out=sources(args.term)
    else:
        ts=args.as_of if len(args.as_of)>10 else args.as_of+"T23:59"
        ts=datetime.strptime(ts,"%Y-%m-%dT%H:%M").strftime("%Y-%m-%d %H:%M")
        if args.last<1: p.error("--last 必须为正数")
        out=[]
        for series in records(args.term,ts,args.db).values():
            out.extend(series[-args.last:])
    if not out: p.error("未找到可见记录，请核对关键词、日期和数据覆盖范围")
    print(json.dumps(out,ensure_ascii=False,indent=2))
if __name__=="__main__":
    main()
