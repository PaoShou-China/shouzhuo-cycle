import csv, json, time, statistics, math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from collections import defaultdict
from feeds import table, dump, read, EM, CN
from datetime import datetime


def fetch(day, root):
    import requests

    dest = root / (day + ".json")
    if dest.exists():
        return
    rows = []
    for page in range(1, 10):
        params = dict(
            reportName="RPT_VALUEANALYSIS_DET",
            columns="SECURITY_CODE,TRADE_DATE,PB_MRQ,PE_TTM",
            pageSize=5000,
            pageNumber=page,
            sortColumns="SECURITY_CODE",
            sortTypes=1,
            filter=f"(TRADE_DATE='{day}')",
            source="WEB",
            client="WEB",
        )
        for i in range(3):
            try:
                r = requests.get(EM, params=params, timeout=35)
                if r.status_code in (403, 429):
                    return print(day, "blocked", flush=True)
                data = r.json()["result"]
                if not data:
                    raise ValueError("empty")
                break
            except Exception as e:
                if i == 2:
                    return print(day, e, flush=True)
                time.sleep(2**i)
        rows.extend(data["data"])
        if page >= data["pages"]:
            break
    if (
        len(rows) != data["count"]
        or len(set(x["SECURITY_CODE"] for x in rows)) != len(rows)
        or not all(x["TRADE_DATE"][:10] == day for x in rows)
    ):
        return print("invalid", day, flush=True)
    dest.parent.mkdir(exist_ok=True, parents=True)
    dest.write_text(json.dumps(dict(rows=rows, at=datetime.now(CN).isoformat())))
    print(day, len(rows), flush=True)


import argparse, sqlite3
from bisect import bisect_right

NAMES = dict(
    zip(
        "11 22 23 24 27 28 33 34 35 36 37 41 42 43 45 46 48 49 51 61 62 63 64 65 71 72 73 74 75 76 77".split(),
        "农林牧渔 基础化工 钢铁 有色金属 电子 汽车 家用电器 食品饮料 纺织服饰 轻工制造 医药生物 公用事业 交通运输 房地产 商贸零售 社会服务 银行 非银金融 综合 建筑材料 建筑装饰 电力设备 机械设备 国防军工 计算机 传媒 通信 煤炭 石油石化 环保 美容护理".split(),
    )
)


def assign(events, day):
    i = bisect_right(events, (day, "~"))
    return events[i - 1][1] if i else None


def values(group):
    pb = [x for x, y in group if x is not None and x > 0]
    pe = [y for x, y in group if y is not None and y != 0]
    pos = [y for y in pe if y > 0]
    return dict(
        n=len(group),
        positive_pb=len(pb),
        positive_pe=len(pos),
        nonzero_pe=len(pe),
        pb=statistics.median(pb) if pb else None,
        pe=statistics.median(pos) if pos else None,
        below_book_pct=100 * sum(x < 1 for x in pb) / len(pb) if pb else None,
        negative_pe_pct=100 * sum(y < 0 for y in pe) / len(pe) if pe else None,
    )


def trend(history, x):
    history = history[-120:]
    if x is None or x <= 0 or len(history) < 120:
        return None, None
    return round(
        100 * (sum(y < x for y in history) + 0.5 * history.count(x)) / len(history), 2
    ), round(100 * (statistics.median(history) / x - 1), 2)


def number(x):
    return float(x) if x is not None and math.isfinite(float(x)) else None


def labels(folder, online=False):
    names = NAMES.copy()
    for i in (2, 3):
        path = folder / f"l{i}.csv"
        if online and not path.exists():
            import requests

            try:
                r = requests.get(
                    f"https://huggingface.co/spaces/zwq2018/Data-Copilot/raw/main/SW2021_industry_L{i}.csv",
                    timeout=20,
                )
                r.raise_for_status()
                if b"industry_code" in r.content:
                    path.write_bytes(r.content)
            except requests.RequestException:
                pass
        if path.exists():
            for item in read(path):
                names[item["industry_code"][: 2 * i]] = item["industry_name"]
    return names


def generate(root, history, sz, days, out):
    names = labels(root.parent)
    events = defaultdict(list)
    for r in read(history):
        events[r["symbol"]].append((r["start_date"], r["industry_code"]))
    for v in events.values():
        v.sort()
        if len(set(d for d, c in v)) != len(v):
            raise ValueError("同日行业归属冲突")
    exited = {r["证券代码"]: (r["上市日期"], r["终止上市日期"]) for r in read(sz)}
    output = []
    audit = []
    past = defaultdict(list)
    out.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(out / "universe.sqlite")
    with db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS stock(day TEXT,code TEXT,industry TEXT,pb REAL,pe REAL,retrieved TEXT,PRIMARY KEY(day,code)) WITHOUT ROWID"
        )
        db.execute("DELETE FROM stock")
        for day in sorted(days):
            file = root / (day + ".json")
            if not file.exists():
                continue
            doc = json.loads(file.read_text())
            buckets = defaultdict(list)
            records = []
            for x in doc["rows"]:
                if x["TRADE_DATE"][:10] != day:
                    raise ValueError(day)
                s = x["SECURITY_CODE"]
                industry = assign(events.get(s, []), day)
                pb, pe = number(x["PB_MRQ"]), number(x["PE_TTM"])
                records.append((day, s, industry, pb, pe, doc["at"]))
                if industry:
                    for n in (2, 4, 6):
                        buckets[industry[:n]].append((pb, pe))
            db.executemany("INSERT INTO stock VALUES (?,?,?,?,?,?)", records)
            want = {s for s, (a, b) in exited.items() if a and a <= day < b}
            audit.append(
                dict(
                    day=day,
                    rows=len(records),
                    classified=sum(x[2] != None for x in records),
                    sz_later_delisted=len(want),
                    sz_present=len(want.intersection(x[1] for x in records)),
                )
            )
            for k, g in sorted(buckets.items()):
                r = values(g)
                h = past[k, day >= "2021-07-30"]
                # Restart on absent months; exclude current observation from comparison.
                month = int(day[:4]) * 12 + int(day[5:7])
                if h and h[-1][0] != month - 1:
                    h.clear()
                vector = [p for _, p in h]
                rank, gap = (
                    trend(vector, r["pb"]) if r["positive_pb"] >= 5 else (None, None)
                )
                output.append(
                    dict(
                        day=day,
                        level=len(k) // 2,
                        industry=k,
                        name=names.get(k, "") if day >= "2021-07-30" else "",
                        **r,
                        prior_months=min(120,len(h)),
                        pb_percentile=rank,
                        pb_to_prior_median_pct=gap,
                    )
                )
                if r["positive_pb"] >= 5:
                    h.append((month, r["pb"]))
        if not output:
            raise ValueError("无行业数据")
        db.execute("DROP TABLE IF EXISTS sector")
        types = [
            "TEXT" if k in ("industry", "name", "day") else "REAL" for k in output[0]
        ]
        db.execute(
            "CREATE TABLE sector("
            + ",".join(k + " " + t for k, t in zip(output[0], types))
            + ")"
        )
        db.executemany(
            "INSERT INTO sector VALUES (" + ",".join("?" for k in output[0]) + ")",
            [tuple(r.values()) for r in output],
        )
    db.close()
    table(out / "coverage.csv", audit)
    table(out / "sectors.csv", output)
    table(
        out / "latest.csv",
        [r for r in output if r["level"] == 1 and r["day"] == audit[-1]["day"]],
    )
    watch = [
        r
        for r in output
        if r["day"] == audit[-1]["day"]
        and r["industry"]
        in ("110101", "110702", "340501", "740102", "220202", "370201")
    ]
    table(out / "watch.csv", watch, list(output[0]))
    missing = sorted(set(days) - {r["day"] for r in audit})
    dump(out / "missing.json", missing)
    print(len(audit), sum(r["rows"] for r in audit), len(output), missing)
    return int(bool(missing))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--bridge", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--calendar", type=Path)
    p.add_argument("--offline", action="store_true")
    a = p.parse_args()
    if a.calendar:
        days = [r["day"] for r in read(a.calendar)]
    else:
        import akshare as ak

        days = [
            str(d)
            for d in ak.stock_index_pb_lg("沪深300")["日期"]
            if str(d) >= "2018-01-01"
        ]
    if not days or len({d[:7] for d in days}) != len(days):
        raise ValueError("日历重复或为空")
    root = a.out / "raw"
    a.out.mkdir(parents=True, exist_ok=True)
    labels(a.out, not a.offline)
    for day in days:
        datetime.strptime(day, "%Y-%m-%d")
    if not a.offline:
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda d: fetch(d, root), days))
    raise SystemExit(
        generate(root, a.bridge / "history.csv", a.bridge / "sz.csv", days, a.out)
    )
