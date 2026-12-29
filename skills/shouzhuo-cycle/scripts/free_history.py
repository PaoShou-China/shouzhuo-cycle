"""Free history snapshots. The download time, not the observation date, controls visibility."""

import argparse, csv, io, sqlite3, zipfile, math, re
from datetime import datetime
from pathlib import Path
from urllib.request import urlopen
from collections import defaultdict
from warehouse import row, add, DDL, CN, table, dump

GROUPS = "grains_pulses oilseeds livestock cotton sugar dairy".split()
DEFAULT = "002714 300498 000998 002041 600594 600129 000858 600519 000983 601699 002092 600075"
NAMES = dict(
    zip(
        "0440000 0410000 0422110 0430000 0459200 2222000 0813100 4232000 4239100 4243000 0013000 0113000 0011000 0111000 0115000 0612000 2631000 0223000 2226000".split(),
        "玉米 小麦 精米 大麦 高粱 大豆 豆粕 豆油 菜籽油 棕榈油 生猪 猪肉 牛 牛肉 鸡肉 食糖 棉花 液态奶 油菜籽".split(),
    )
)
METRICS = {
    "Area Harvested": "收获面积",
    "Beginning Stocks": "期初库存",
    "Ending Stocks": "期末库存",
    "Production": "产量",
    "Domestic Consumption": "国内消费",
    "Total Dom. Consumption": "国内总消费",
    "Exports": "出口",
    "Imports": "进口",
    "Feed Dom. Consumption": "饲用消费",
    "Yield": "单产",
    "Sow Beginning Stocks": "期初母猪存栏",
    "Total Slaughter": "屠宰量",
    "Total Supply": "总供给",
    "Crush": "压榨量",
    "Total Distribution": "总分配",
}


def ratio(x):
    end = x.get("期末库存")
    cons = x.get("国内总消费", x.get("国内消费"))
    if end and cons and end[1] == cons[1] and cons[0] > 0 and end[0] >= 0:
        return 100 * end[0] / cons[0]


def psd(raw, url, now):
    groups = defaultdict(dict)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        with io.TextIOWrapper(
            z.open(next(n for n in z.namelist() if n.endswith(".csv"))),
            encoding="utf-8-sig",
        ) as f:
            for r in csv.DictReader(
                line
                for line in f
                if ",CH," in line or line.startswith("Commodity_Code,")
            ):
                if r["Country_Name"] != "China":
                    continue
                name = METRICS.get(r["Attribute_Description"])
                year = int(r["Market_Year"])
                if not name or year > int(now[:4]):
                    continue
                code = r["Commodity_Code"]
                ent = NAMES.get(code, r["Commodity_Description"])
                if code in ("0011000", "0013000"):
                    name = {
                        "产量": "生产头数",
                        "期末库存": "期末存栏",
                        "期初库存": "期初存栏",
                    }.get(name, name)
                x = groups[ent, year, code]
                if name in x:
                    raise ValueError("重复供需数据")
                x[name] = (float(r["Value"]), r["Unit_Description"])
    for (ent, year, code), x in groups.items():
        v = ratio(x)
        if v is not None:
            x["库存消费比"] = (v, "%")
        for k, (val, u) in x.items():
            yield row(
                "usda_cn",
                ent,
                k,
                f"{year}-01-01",
                now,
                val,
                u,
                url,
                "中国 市场年度标签 " + code,
                "derived_snapshot" if k == "库存消费比" else "snapshot",
            )


def prices(records, symbol, metric, now):
    monthly = {}
    for r in records:
        d = str(r["date" if metric else "数据日期"])
        for key, col in (
            [(metric, "value")]
            if metric
            else [("市净率", "市净率"), ("市盈率TTM", "PE(TTM)")]
        ):
            if str(r[col]).lower() in ("", "nan", "none", "--"):
                continue
            value = float(r[col])
            if not math.isfinite(value):
                continue
            idx = key, d[:7]
            if idx not in monthly or monthly[idx][0] < d:
                monthly[idx] = d, value
    for (k, m), (d, v) in sorted(monthly.items()):
        yield row(
            "baidu_sample" if metric else "em_daily",
            symbol,
            k,
            d,
            now,
            v,
            "倍",
            (
                f"https://gushitong.baidu.com/stock/ab-{symbol}"
                if metric
                else f"https://data.eastmoney.com/gzfx/detail/{symbol}.html"
            ),
            "月内最后可用样本",
            "snapshot",
        )


def jobs(symbols, mode):
    if mode != "stocks":
        for g in GROUPS:
            yield g, None, None
    if mode != "supply":
        for s in symbols:
            if not re.fullmatch("[0-9]{6}", s):
                raise ValueError("需要6位代码")
            for m in ["市净率", "市盈率TTM", None]:
                yield s + "_" + (m or "daily"), s, m


def get(job, s, m):
    if not s:
        url = f"https://apps.fas.usda.gov/psdonline/downloads/psd_{job}_csv.zip"
        with urlopen(url, timeout=90) as f:
            return psd(f.read(), url, stamp())
    import akshare as ak

    df = (
        ak.stock_zh_valuation_baidu(
            s, "市净率" if m == "市净率" else "市盈率(TTM)", "近十年"
        )
        if m
        else ak.stock_value_em(s)
    )
    return prices(df.to_dict("records"), s, m, stamp())


def stamp():
    return datetime.now(CN).strftime("%Y-%m-%d %H:%M")


def summary(rows):
    series = defaultdict(set)
    for ds, e, k, d, *_ in rows:
        series[ds, e, k].add(d)
    for (ds, e, k), days in sorted(series.items()):
        a, b = min(days), max(days)
        length = int(b[:4]) - int(a[:4])
        if ds != "usda_cn":
            length = length * 12 + int(b[5:7]) - int(a[5:7])
        yield dict(
            dataset=ds,
            entity=e,
            metric=k,
            start=a,
            end=b,
            count=len(days),
            internal_gaps=length + 1 - len(days),
        )


def baskets(rows):
    pairs = dict(
        zip(
            "生猪 种业 中药上市公司 白酒 煤炭 PVC".split(),
            zip(*[iter(DEFAULT.split())] * 2),
        )
    )
    data = defaultdict(dict)
    for ds, e, k, d, known, v, *_ in rows:
        if ds in ("em_daily", "baidu_sample"):
            data[ds, k, d[:7]][e] = (d, v)
    for (ds, k, month), values in sorted(data.items()):
        for group, (a, b) in pairs.items():
            if a not in values or b not in values:
                continue
            (da, x), (db, y) = values[a], values[b]
            yield dict(
                dataset=ds,
                sample=group,
                month=month,
                metric=k,
                code1=a,
                date1=da,
                value1=x,
                code2=b,
                date2=db,
                value2=y,
                positive_pair_mean=(x + y) / 2 if min(x, y) > 0 and da == db else None,
            )


def run(dbfile, out, symbols, mode, loader=get):
    out.mkdir(parents=True, exist_ok=False)
    dbfile.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(dbfile)
    db.executescript(DDL)
    log = {}
    allrows = []
    for job, s, m in jobs(symbols, mode):
        try:
            rows = list(loader(job, s, m))
            if not rows:
                raise ValueError("未返回有效数据")
            with db:
                added = sum(add(db, r) for r in rows)
            log[job] = dict(rows=len(rows), added=added)
            allrows.extend(rows)
        except Exception as ex:
            log[job] = dict(error=str(ex)[:300])
        dump(out / "manifest.json", log)
    db.close()
    if allrows:
        table(out / "coverage.csv", list(summary(allrows)))
        pairs = list(baskets(allrows))
        if pairs:
            table(out / "pairs.csv", pairs)
    return int(any("error" in v for v in log.values()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--mode", choices=["all", "supply", "stocks"], default="all")
    p.add_argument("--symbols", nargs="+", default=DEFAULT.split())
    a = p.parse_args()
    raise SystemExit(run(a.db, a.out, list(dict.fromkeys(a.symbols)), a.mode))
