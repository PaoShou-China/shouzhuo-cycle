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
    for key in ("pb", "pb_percentile", "margin0", "negative_pe_pct"):
        if sum(bool(x[key]) for x in rows) < .9*sum(bool(x[key]) for x in old["rows"]):
            raise ValueError(key)
    if (len(d["evaluation"]) < 8 or not d["forecast"] or not d["vintage"]
            or len(ids.intersection(d["hist"])) < 300
            or sum(float(x["n"]) for x in rows) < 5000):
        raise ValueError("incomplete financial or market data")
    print(d["updated"], d["day"], d["quarter"], len(ids), flush=True)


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

    call("bridge", "history", "sh", "sz", "--day", cut, "--out", classes)
    market.mkdir()
    # Only one observation per month. Replace the current month with the latest
    # complete trading day, without including today's PB in its own reference.
    calendar = {s[:7]: s for s in map(str, ak.stock_index_pb_lg("沪深300")["日期"])
                if "2018-01-01" <= s <= cut}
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
    extra = []
    try:
        enrich.fetch_accounts(Client(work/"accounts", True), q)
        extra.extend(["--raw", work/"accounts/raw"])
    except Exception as exc:
        print("::warning::Supplementary accounts unavailable", type(exc).__name__)
    watch = work/"watch"
    watchdata.prepare(watch, db, fin, q, cut, None)
    if any((watch/"qweek").glob("*.json")):
        extra.extend(["--watch", watch])
    else:
        print("::warning::No weekly quotes")
    call("radar", "--db", db, "--classes", classes, "--fin", fin, "--quarter", q,
         "--as-of", cut, "--archive", work/"runs", *extra)
    dashboard.build(work/"runs"/cut, work/"out")
    result = json.loads((work/"out/Shouzhuo.json").read_text())
    result.pop("receipts", None)
    result["updated"] = cut
    return result


if __name__ == "__main__":
    now = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    previous = json.loads(PUBLIC.read_text())
    if sys.argv[1:2] == ["--verify"]:
        verify(json.loads(Path(sys.argv[2]).read_text()), previous, now)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = collect(Path(tmp), now)
            verify(snapshot, previous, now)
            target = ROOT/"local/latest.json"
            target.parent.mkdir(exist_ok=True)
            target.write_text(json.dumps(snapshot, ensure_ascii=False, separators=(",",":")))
