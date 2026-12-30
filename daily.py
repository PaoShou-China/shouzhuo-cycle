"""Rebuild the public dashboard in an isolated workspace."""
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import json
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
SCRIPTS = ROOT / "skills/shouzhuo-cycle/scripts"
sys.path.insert(0, str(SCRIPTS))
PUBLIC = ROOT / "docs/latest.json"


def quarter(day):
    year, month = day.year, day.month
    if month <= 4:
        return f"{year-1}-09-30"
    return f"{year}-" + ("03-31" if month <= 8 else "06-30" if month <= 10 else "09-30")


def verify(d, old, today):
    day = date.fromisoformat(d["day"])
    if not (old["day"] <= d["day"] <= d["updated"] == today.isoformat()
            and old["updated"] <= d["updated"] and today-day <= timedelta(days=14)
            and d["quarter"] == quarter(today)):
        raise ValueError("stale or inconsistent dates")
    rows = d["rows"]
    ids = {x["industry"] for x in rows}
    if len(ids) != len(rows) or len(rows) < max(300, .95*len(old["rows"])):
        raise ValueError("industry coverage")
    if any(not re.fullmatch(r"[0-9]{6}", x["industry"]) or not x["name"].strip()
           or x["day"] != d["day"] for x in rows):
        raise ValueError("invalid sector")
    if "desk" in d:
        items=d["desk"]["rows"]
        if set(items)!=ids or any(len(x["scenario"]["cases"])!=3 or len(x["leaders"])>2
                or (x["grade"]=="重点研究" and (x["veto"] or x["gaps"])) for x in items.values()):
            raise ValueError("invalid research desk")
    if d.get("schema")==2:
        from tenyear import monthly
        for r in rows:
            for col,k in enumerate(("pb","pe"),1):
                count,rank,_=monthly(d["hist"].get(r["industry"],[]),d["day"],
                                     r[k] if float(r["positive_"+k])>=5 else None,col)
                if str(count)!=r[k+"_months"] or (float(r[k+"_percentile"]) if r[k+"_percentile"] else None)!=rank:
                    raise ValueError("invalid ten-year rank")
        if old.get("schema")==2:
            for k in ("pb_percentile","pe_percentile"):
                if sum(bool(x[k]) for x in rows)<.9*sum(bool(x[k]) for x in old["rows"]):
                    raise ValueError("valuation coverage regression")
        for f in d["forecast"]:
            if f["window_start"] and not (today.isoformat()<f["window_start"]<=f["window_end"]<=(today+timedelta(days=366)).isoformat()):
                raise ValueError("forecast outside next year")
    for key in ("pb", "margin0", "negative_pe_pct"):
        if sum(bool(x[key]) for x in rows) < .9*sum(bool(x[key]) for x in old["rows"]):
            raise ValueError(key)
    if (len(d["evaluation"]) < 8 or not d["forecast"] or not d["vintage"]
            or len(ids.intersection(d["hist"])) < 300
            or sum(float(x["n"]) for x in rows) < 5000):
        raise ValueError("incomplete financial or market data")
    print(d["updated"], d["day"], d["quarter"], len(ids), flush=True)


def revalue(old, quotes, memberships, today):
    """Keep the last quarterly model frozen when historical feeds are down."""
    import universe
    from collections import defaultdict
    events, groups = defaultdict(list), defaultdict(list)
    day = quotes[0]["TRADE_DATE"][:10]
    if day <= old["day"] or quarter(today) != old["quarter"]:
        raise ValueError("no newer prices or financial quarter changed")
    for row in memberships:
        events[row["symbol"]].append((row["start_date"], row["industry_code"]))
    for row in quotes:
        if row["TRADE_DATE"][:10] != day:
            raise ValueError("mixed dates")
        key = universe.assign(sorted(events[row["SECURITY_CODE"]]), day)
        groups[key].append((universe.number(row["PB_MRQ"]), universe.number(row["PE_TTM"])))
    import copy
    result = copy.deepcopy(old)
    def num(x):
        return float(x) if x else float("nan")
    for row in result["rows"]:
        key = row["industry"]
        bucket = groups[key]
        if not bucket:
            raise ValueError("missing industry " + key)
        fields = universe.values(bucket)
        import tenyear
        history = [r for r in result["hist"].get(key, []) if tenyear.month(day)-120<=tenyear.month(r[0])<tenyear.month(day)]
        history.append([day,*[fields[k] if fields["positive_"+k]>=5 else None for k in ("pb","pe")]])
        result["hist"][key] = history
        row.update({k:str(round(v,5)) if v is not None else "" for k,v in fields.items()})
        row.update(day=day, usable=str(num(row["paired"]) >= max(5, .8*len(bucket))))
    import dashboard
    from panel import stamp, index
    elapsed = sum(stamp(index(old["quarter"])+j)<=today.isoformat() for j in range(1,5))
    if old["forecast"] and elapsed != int(float(old["forecast"][0].get("offset",0))):
        raise ValueError("new forward horizon requires full recalculation")
    result.update(day=day, updated=today.isoformat(), model_date=old.get("model_date", old["updated"]),
                  audit_date=old.get("audit_date", old["updated"]), representatives=[])
    dashboard.annotate(result)
    return result


def collect(work, today):
    import akshare as ak
    import dashboard
    import enrich
    import panel
    import watchdata
    import universe
    from feeds import Client, table
    from concurrent.futures import ThreadPoolExecutor

    cut, q = today.isoformat(), quarter(today)
    fin, classes, market = work/"fin", work/"classes", work/"market"
    def call(name, *args):
        subprocess.run([sys.executable, SCRIPTS/(name+".py"), *args], check=True)

    import shutil
    import time
    cache = ROOT/"local/classification"
    cache.mkdir(parents=True, exist_ok=True)
    try:
        call("bridge", "history", "sh", "sz", "--day", cut, "--out", classes)
    except subprocess.CalledProcessError:
        print("::warning::One or more classification or audit sources missing")
    membership = classes/"history.csv"
    class_date = cut
    for attempt in range(2):
        if membership.exists():
            break
        time.sleep(5*(attempt+1))
        retry = work/f"retry{attempt}"
        try:
            call("bridge", "history", "--day", cut, "--out", retry)
            shutil.copyfile(retry/"history.csv", membership)
        except subprocess.CalledProcessError:
            print("::warning::Industry history retry failed")
    if membership.exists():
        shutil.copyfile(membership, cache/(cut+".csv"))
    else:
        valid = [p for p in cache.glob("????-??-??.csv")
                 if 0 <= (today-date.fromisoformat(p.stem)).days <= 7]
        if not valid:
            raise ValueError("no recent industry history")
        latest = max(valid)
        class_date = latest.stem
        shutil.copyfile(latest, membership)
        print("::warning::Industry classification as of", class_date)
    (work/"classification_date").write_text(class_date)
    audit = class_date == cut and all((classes/f).exists() for f in ("sh.csv", "sz.csv"))
    if not audit:
        print("::warning::Retaining last audit with date.")
    if not (classes/"sz.csv").exists():
        (classes/"sz.csv").write_text("证券代码,证券简称,上市日期,终止上市日期\n")
    market.mkdir()
    # Only one observation per month. Replace the current month with the latest
    # complete trading day, without including today's PB in its own reference.
    from feeds import read
    calendar = {r["day"][:7]:r["day"] for r in read(ROOT/"examples/2026-12-29/universe/coverage.csv")}
    calendar.update({d[:7]:d for points in json.loads(PUBLIC.read_text())["hist"].values()
                     for d,*_ in points if d > "2026-12-28"})
    try:
        calendar.update({s[:7]: s for s in map(str, ak.stock_index_pb_lg("沪深300")["日期"])
                         if "2018-01-01" <= s <= cut and s > calendar.get(s[:7],"")})
    except Exception as exc:
        print("::warning::Using archived month-end calendar", type(exc).__name__)
    raw = market/"raw"
    for lag in range(15):
        day = (today-timedelta(days=lag)).isoformat()
        if day < max(calendar.values()):
            break
        if date.fromisoformat(day).weekday() < 5:
            universe.fetch(day, raw)
            if (raw/(day+".json")).exists():
                calendar[day[:7]] = day
                break
    days = sorted(calendar.values())
    if len(days) < 96:
        raise ValueError("short calendar")
    old = json.loads(PUBLIC.read_text())
    table(market/"l3.csv", [dict(industry_code=x["industry"],industry_name=x["name"]) for x in old["rows"]])
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda d: universe.fetch(d, raw), days))
    if universe.generate(raw, classes/"history.csv", classes/"sz.csv", days, market):
        raise ValueError("incomplete market history")
    db = market/"universe.sqlite"
    panel.download(fin, q, 32, cut, False)
    extra = ["--classes", classes] if audit else []
    try:
        import signals
        signals.statements(ROOT/"local/statement-pages",fin,q,cut)
    except Exception as exc:
        print("::warning::Supplementary accounts unavailable", type(exc).__name__)
    watch = work/"watch"
    # Weekly prices are independent of forward financial labels.
    watchdata.prepare(watch, db, fin, q, cut, None)
    if any((watch/"qweek").glob("*.json")):
        extra.extend(["--watch", watch])
    else:
        print("::warning::No weekly quotes")
    call("radar", "--db", db, "--fin", fin, "--quarter", q,
         "--as-of", cut, "--archive", work/"runs", *extra)
    dashboard.build(work/"runs"/cut, work/"out")
    result = json.loads((work/"out/Shouzhuo.json").read_text())
    try:
        macro,_=enrich.supplements(Client(work/"macro",True),cut,pages=6,weeks=0,months=2)
        result["macro"]=[r for r in macro if r["series"]=="output_yoy"]
    except Exception as exc:
        print("::warning::Production unavailable",type(exc).__name__)
        result["macro"]=[]
    result["audit_date"] = cut if audit else old.get("audit_date",old["updated"])
    if not audit:
        result["vintage"] = old["vintage"]
    result["updated"] = cut
    return result


if __name__ == "__main__":
    now = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    previous = json.loads(PUBLIC.read_text())
    if sys.argv[1:2] == ["--verify"]:
        verify(json.loads(Path(sys.argv[2]).read_text()), previous, now)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            try:
                snapshot = collect(work, now)
                verify(snapshot, previous, now)
            except Exception:
                import traceback
                from feeds import read
                traceback.print_exc()
                files = sorted((work/"market/raw").glob("*.json"))
                if not files or files[-1].stem <= previous["day"]:
                    raise
                print("::warning::Recomputing valuation and gates with frozen financial model")
                snapshot = revalue(previous, json.loads(files[-1].read_text())["rows"],
                                   read(work/"classes/history.csv"), now)
            import desk
            desk.build(snapshot,previous)
            snapshot["classification_date"] = (work/"classification_date").read_text()
            verify(snapshot, previous, now)
            target = ROOT/"local/latest.json"
            target.parent.mkdir(exist_ok=True)
            target.write_text(json.dumps(snapshot, ensure_ascii=False, separators=(",",":")))
