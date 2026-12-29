"""Build and query a versioned local SQLite research catalogue."""

import argparse, sqlite3, json, math
from pathlib import Path
from datetime import date, datetime
from collections import Counter
from feeds import HOME, CN, Client, read, table, dump
import leading, agri

FIELDS = "dataset,entity,metric,period,known_at,value,unit,basis,status,source".split(",")
DDL = """CREATE TABLE IF NOT EXISTS observations(
 dataset TEXT NOT NULL,entity TEXT NOT NULL,metric TEXT NOT NULL,
 period TEXT NOT NULL,known_at TEXT NOT NULL,value REAL NOT NULL,
 unit TEXT NOT NULL,basis TEXT NOT NULL,status TEXT NOT NULL,source TEXT NOT NULL,
 PRIMARY KEY(dataset,entity,metric,period,basis,known_at)
 ) WITHOUT ROWID;
 CREATE INDEX IF NOT EXISTS lookup ON observations(entity,metric,known_at);
 CREATE TABLE IF NOT EXISTS imports(run_at TEXT PRIMARY KEY,cut TEXT,counts TEXT,issues TEXT);
"""
NAMES = {
    "profit_ytd": "累计利润总额",
    "sales_ytd": "累计营业收入",
    "cost_ytd": "累计营业成本",
    "ppi_mom": "出厂价格环比",
    "ppi_yoy": "出厂价格同比",
    "va_yoy": "工业增加值同比",
    "va_ytd_yoy": "累计工业增加值同比",
    "output": "当月产量",
    "output_ytd": "累计产量",
    "utilization": "产能利用率",
    "utilization_delta": "产能利用率同比变化",
    "fixed_ytd_yoy": "固定资产投资累计同比",
    "pe_total": "市盈率总股本",
    "pe_index": "市盈率计算用股本",
    "yield_total": "股息率总股本",
    "yield_index": "股息率计算用股本",
    "hog": "生猪均价",
    "piglet": "仔猪均价",
    "feed": "育肥猪饲料均价",
    "pork": "猪肉均价",
    "soymeal": "豆粕均价",
    "corn": "玉米均价",
    "hog_corn_ratio": "猪玉米比",
    "loss": "亏损面",
    "breadth": "增利面",
    "sales_yi": "营业收入TTM",
    "profit_yi": "归母净利润TTM",
    "m0": "滚动归母净利率",
    "valid": "有效公司数",
    "total": "报告公司数",
    "leader_share": "最大公司收入占比",
    "sales_yoy": "滚动营业收入同比",
    "book_inventory_yi": "账面存货",
    "capex_yi": "资本开支TTM",
    "ocf_yi": "经营现金流TTM",
    "capex_n": "资本开支可比家数",
    "ocf_n": "经营现金流可比家数",
    "book_inventory_n": "账面存货可比家数",
    "book_inventory_yoy": "账面存货同比",
    "capex_yoy": "资本开支同比",
    "ocf_yoy": "经营现金流同比",
}
NAMES.update(
    zip(
        leading.PMI1 + leading.PMI2,
        "制造业PMI 生产 新订单 原材料库存 从业人员 供应商配送时间 新出口订单 进口 采购量 原材料购进价格 出厂价格 产成品库存 在手订单 生产经营活动预期".split(),
    )
)
NAMES.update({v: k for k, v in leading.ESTATE.items()})


def label(k):
    if k in NAMES:
        return NAMES[k]
    if k.endswith("_yoy"):
        return label(k[:-4]) + "同比"
    return k


def instant(x):
    if len(x) == 10:
        x += " 23:59"
    return datetime.strptime(x.replace("T", " "), "%Y-%m-%d %H:%M").strftime("%Y-%m-%d %H:%M")


def row(ds, entity, key, period, known, v, u, source, basis="", status="published"):
    if not all(isinstance(a, str) and a.strip() for a in (ds, entity, key, u, source, status)):
        raise ValueError("元信息不完整")
    if not math.isfinite(float(v)):
        raise ValueError("缺失或非有限数值")
    period = date.fromisoformat(period).isoformat()
    known = instant(known)
    if period > known[:10] and ds != "pmi":
        raise ValueError("观察日晚于发布日")
    if ds == "pmi" and period[:7] != known[:7] and period > known[:10]:
        raise ValueError("PMI 期次错误")
    return (ds, entity, key, period, known, float(v), u, basis, status, source)


def convert(ds, r):
    return row(
        ds,
        r["industry"],
        r["series"],
        r["period"],
        r["available_cn"],
        r["value"],
        r["unit"],
        r["url"],
        r.get("basis", ""),
        r.get("status", "retrieved" if ds == "csi" else "published"),
    )


def add(db, r):
    ds, entity, key, period, known, val, u, basis, status, source = r
    old = db.execute(
        "SELECT value,unit,status FROM observations WHERE dataset=? AND entity=? AND metric=? AND period=? AND basis=? AND known_at=?",
        (ds, entity, key, period, basis, known),
    ).fetchone()
    if old:
        if tuple(old) != (val, u, status):
            raise ValueError(f"同一版本冲突 {ds} {entity} {key} {period}")
        return 0
    prev = db.execute(
        "SELECT unit FROM observations WHERE dataset=? AND entity=? AND metric=? LIMIT 1",
        (ds, entity, key),
    ).fetchone()
    if prev and prev[0] != u:
        raise ValueError(f"单位变化 {entity} {key} {prev[0]} {u}")
    db.execute("INSERT INTO observations VALUES(?,?,?,?,?,?,?,?,?,?)", r)
    return 1


def visible(db, cut):
    cur = db.execute(
        """SELECT dataset,entity,metric,period,known_at,value,unit,basis,status,source FROM
    (SELECT *,row_number() OVER (PARTITION BY dataset,entity,metric,period,basis ORDER BY known_at DESC) AS pos
    FROM observations WHERE known_at<=?) WHERE pos=1 ORDER BY period DESC,known_at DESC,dataset,entity,metric,basis""",
        (instant(cut),),
    )
    for x in cur:
        r = dict(zip(FIELDS, x))
        r["name"] = label(r["metric"])
        yield r


def local_rows(panel, plus):
    for r in read(HOME / "assets/hog-monthly.csv"):
        yield row(
            "hog_month",
            "全国生猪月报",
            r["metric"],
            r["period"],
            r["known_at"],
            r["value"],
            r["unit"],
            r["source"],
            status="snapshot",
        )
    for r in read(HOME / "assets/quotes.csv"):
        if r["本期价格"]:
            yield row(
                "quotes",
                r["品种规格"],
                "旬度市场价",
                r["期末日期"],
                r["发布时间_北京时间"],
                r["本期价格"],
                r["单位"],
                r["来源网址"],
            )
    hog = (
        plus / "hog.csv" if plus and (plus / "hog.csv").exists() else HOME / "assets/hog-weekly.csv"
    )
    for r in read(hog):
        for k in ("hog", "piglet", "pork", "feed", "corn", "soymeal", "hog_corn_ratio"):
            v = r[k] if k in r else round(float(r["hog"]) / float(r["corn"]), 4)
            yield row(
                "livestock",
                "全国畜牧周报",
                k,
                r["period"],
                r["available_cn"],
                v,
                "倍" if k == "hog_corn_ratio" else "元/公斤",
                r["url"],
                status="derived" if k == "hog_corn_ratio" else "published",
            )
    if panel:
        meta = json.loads(panel.with_name("meta.json").read_text(encoding="utf8"))
        for r in read(panel):
            for k in (
                "valid",
                "total",
                "sales_yi",
                "profit_yi",
                "loss",
                "breadth",
                "sales_yoy",
                "leader_share",
                "m0",
            ):
                if not r[k]:
                    continue
                u = "家" if k in ("valid", "total") else "亿元" if k.endswith("_yi") else "%"
                yield row(
                    "financial",
                    r["industry"],
                    k,
                    r["quarter"],
                    meta["as_of"],
                    r[k],
                    u,
                    meta["source"],
                    status="snapshot",
                )
    if plus:
        coverage = json.loads((plus / "coverage.json").read_text(encoding="utf8"))
        for r in read(plus / "accounts.csv"):
            for prefix in ("book_inventory", "capex", "ocf"):
                for suffix, u in [("_yi", "亿元"), ("_yoy", "%"), ("_n", "家")]:
                    k = prefix + suffix
                    if r[k]:
                        yield row(
                            "accounts",
                            r["industry"],
                            k,
                            r["quarter"],
                            coverage["cut"],
                            r[k],
                            u,
                            "https://data.eastmoney.com/bbsj/",
                            status="snapshot",
                        )
        if (plus / "macro.csv").exists():
            for r in read(plus / "macro.csv"):
                ds = (
                    "ppi"
                    if r["series"].startswith("ppi")
                    else "production" if r["series"].startswith(("va_", "output")) else "profit"
                )
                if r["industry"] not in ("出口交货值", "产品销售率"):
                    yield convert(ds, r)


def catalogue(rows, cut):
    groups = {}
    for r in rows:
        k = r["dataset"], r["entity"], r["metric"], r["unit"], r["status"]
        if k not in groups:
            groups[k] = dict(
                dataset=k[0],
                entity=k[1],
                metric=k[2],
                name=r["name"],
                unit=k[3],
                status=k[4],
                first=r["period"],
                last=r["period"],
                records=0,
                age_days=(date.fromisoformat(cut[:10]) - date.fromisoformat(r["period"])).days,
                source=r["source"],
            )
        g = groups[k]
        g["first"] = min(g["first"], r["period"])
        g["records"] += 1
    return [groups[k] for k in sorted(groups)]


def gather(args, c):
    yield from local_rows(args.panel, args.plus)
    if args.public:
        for ds, r in leading.collect(c, args.cut, args.pages):
            yield convert(ds, r)
        for ds, r in agri.collect(c, args.cut):
            yield convert(ds, r)
    for code in args.csi:
        for r in c.attempt(code, leading.csi, code):
            yield convert("csi", r)
    for inp in args.csv:
        for r in read(inp):
            yield row(*(r[k] for k in FIELDS))


FREQUENCY = {
    "csi": "交易日",
    "livestock": "周",
    "hog_month": "月",
    "herb": "周刊发布批次",
    "casde": "月刊发布批次",
    "capacity": "季",
    "financial": "季末滚动",
    "accounts": "季末截面",
    "quotes": "旬",
    "estate": "月报",
    "fixed": "月报",
    "production": "月报",
    "profit": "月报",
    "pmi": "月",
    "ppi": "月",
}


def dictionary(rows):
    metrics = {}
    for r in rows:
        key = r["dataset"], r["metric"]
        if key not in metrics:
            metrics[key] = dict(
                dataset=key[0],
                metric=key[1],
                name=r["name"],
                frequency=FREQUENCY.get(key[0], "自定义"),
                units=set(),
                statuses=set(),
                entities=set(),
                periods=set(),
                values=0,
                source_example=r["source"],
            )
        a = metrics[key]
        a["units"].add(r["unit"])
        a["statuses"].add(r["status"])
        a["entities"].add(r["entity"])
        a["periods"].add(r["period"])
        a["values"] += 1
    for k in sorted(metrics):
        a = metrics[k]
        a["first"] = min(a["periods"])
        a["last"] = max(a["periods"])
        for term in ["units", "statuses"]:
            a[term] = "|".join(sorted(a[term]))
        for term in ["entities", "periods"]:
            a[term] = len(a[term])
        yield a


def build(args):
    root = args.out
    if root.exists() and any(x.name != "raw" for x in root.iterdir()):
        raise ValueError("请指定空目录或只含 raw 的目录")
    c = Client(root, not args.cache)
    args.db.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(args.db)
    db.executescript(DDL)
    now = datetime.now(CN).isoformat()
    changed = Counter()
    skipped = Counter()
    seen = Counter()
    try:
        with db:
            for r in gather(args, c):
                if r[4] > args.cut:
                    skipped[r[0]] += 1
                    continue
                seen[r[0]] += 1
                changed[r[0]] += add(db, r)
            required = set(leading.KIND.values()) | {"casde", "herb"} if args.public else set()
            for k in sorted(required - set(seen)):
                c.errors.append(dict(task=k, error="本次无可见记录"))
            if args.csi and not seen["csi"]:
                c.errors.append(dict(task="csi", error="没有可见估值，获取时点可能晚于截止日"))
            db.execute(
                "INSERT INTO imports VALUES(?,?,?,?)",
                (now, args.cut, json.dumps(changed), json.dumps(c.errors, ensure_ascii=False)),
            )
        rows = list(visible(db, args.cut))
        stats = catalogue(rows, args.cut)
        if stats:
            table(root / "series.csv", stats)
        if rows:
            table(root / "observations.csv", rows)
            table(root / "dictionary.csv", list(dictionary(rows)))
        info = dict(
            as_of=args.cut,
            visible=dict(Counter(r["dataset"] for r in rows)),
            series=len(stats),
            total=len(rows),
            metric_count=len(set((r["dataset"], r["metric"]) for r in rows)),
            inserted=dict(changed),
            excluded_after_cut=dict(skipped),
            errors=c.errors,
        )
        dump(root / "coverage.json", info)
        print(json.dumps(info, ensure_ascii=False, indent=2))
    finally:
        db.close()
        c.save()
    if c.errors:
        raise SystemExit(2)


def lookup(args):
    with sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True) as db:
        rows = [
            r
            for r in visible(db, args.cut)
            if (not args.dataset or r["dataset"] == args.dataset)
            and (not args.entity or args.entity in r["entity"])
            and all(
                w.casefold()
                in " ".join(
                    r[k] for k in ("dataset", "entity", "metric", "name", "basis")
                ).casefold()
                for w in args.words
            )
        ]
    if not rows:
        raise ValueError("无匹配的可见记录")
    if args.action == "catalog":
        rows = catalogue(rows, args.cut)
    if args.export:
        table(args.export, rows)
    print(
        json.dumps(dict(matches=len(rows), rows=rows[: args.limit]), ensure_ascii=False, indent=2)
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="action", required=True)
    for v in ("build", "catalog", "find", "gaps"):
        a = sub.add_parser(v)
        a.add_argument("--db", type=Path, default=Path("local/industry.sqlite"))
        a.add_argument(
            "--as-of", dest="cut", type=instant, default=datetime.now(CN).strftime("%Y-%m-%d %H:%M")
        )
        if v == "gaps":
            a.add_argument("--dir", type=Path)
            a.add_argument("--universe", type=Path, default=HOME / "assets/universe.json")
            a.add_argument("--evidence", type=Path, action="append", default=[])
            a.add_argument("--export", type=Path)
        elif v == "build":
            a.add_argument("--out", required=True, type=Path)
            a.add_argument("--public", action="store_true")
            a.add_argument("--cache", action="store_true")
            a.add_argument("--pages", type=int, default=12)
            a.add_argument("--csi", action="append", default=[])
            a.add_argument("--csv", action="append", type=Path, default=[])
            a.add_argument("--panel", type=Path)
            a.add_argument("--plus", type=Path)
        else:
            a.add_argument("words", nargs="*")
            a.add_argument("--dataset")
            a.add_argument("--entity")
            a.add_argument("--limit", type=int, default=10)
            a.add_argument("--export", type=Path)
    args = p.parse_args()
    try:
        if args.action == "gaps":
            from coverage_report import audit

            rows = audit(args)
            if args.export:
                table(args.export, rows)
            if args.dir:
                for code in sorted({r["code"] for r in rows}):
                    group = [r for r in rows if r["code"] == code]
                    print(
                        code,
                        group[0]["day"],
                        group[0]["weighted_coverage"],
                        "%",
                        "缺失核心项",
                        [r["field"] for r in group if r["core"] and r["origin"] == "缺失"],
                    )
            else:
                print(json.dumps(rows, ensure_ascii=False, indent=2))
        elif args.action == "build":
            if not 1 <= args.pages <= 60:
                p.error("目录页数 1 至 60")
            build(args)
        else:
            if args.limit < 1:
                p.error("limit 须为正数")
            lookup(args)
    except (ValueError, sqlite3.Error, OSError, KeyError) as e:
        p.error(str(e))


if __name__ == "__main__":
    main()
