"""Supplement sector screens with independent operational indicators."""

import argparse, calendar, json, math, re
from datetime import date, datetime
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote, urljoin
from feeds import CN, EM, NBS, HOME, Client, clean, read, table, dump, ttm
from panel import index, stamp

MOA = "https://xmsyj.moa.gov.cn/jcyj/"
FIELDS = {
    "BALANCE": "INVENTORY,TOTAL_ASSETS,TOTAL_LIABILITIES",
    "CASHFLOW": "CONSTRUCT_LONG_ASSET,NETCASH_OPERATE",
}


def statement(c, kind, q):
    def page(n):
        expr = quote(f"(REPORT_DATE='{q}')", safe="")
        u = (
            EM
            + f"?reportName=RPT_DMSK_FN_{kind}&columns=SECUCODE,REPORT_DATE,NOTICE_DATE,"
            + FIELDS[kind]
            + f"&pageSize=500&pageNumber={n}&filter="
            + expr
            + "&sortColumns=SECUCODE&sortTypes=1"
        )
        p = json.loads(c.get(u))["result"]
        if not p or not 1 <= p["pages"] <= 40:
            raise ValueError("报表分页错误")
        return p

    first = page(1)
    rows = first["data"][:]
    with ThreadPoolExecutor(3) as pool:
        for p in pool.map(page, range(2, first["pages"] + 1)):
            if p["count"] != first["count"]:
                raise ValueError("分页记录数变化")
            rows.extend(p["data"])
    if (
        len(rows) != first["count"]
        or len({r["SECUCODE"] for r in rows}) != len(rows)
        or any(r["REPORT_DATE"][:10] != q for r in rows)
    ):
        raise ValueError("报表漏页、重复或报告期不符")
    return rows


def fetch_accounts(c, q):
    prev = stamp(index(q) - 4)
    periods = {q, prev}
    if not q.endswith("12-31"):
        periods.update(
            [stamp(index(q) - 8), str(int(q[:4]) - 1) + "-12-31", str(int(q[:4]) - 2) + "-12-31"]
        )
    jobs = [("BALANCE", d) for d in [q, prev]] + [
        ("CASHFLOW", d) for d in sorted(periods, reverse=True)
    ]

    def fetch(job):
        kind, d = job
        return job, c.attempt(kind + d, statement, kind, d)

    with ThreadPoolExecutor(2) as p:
        return dict(p.map(fetch, jobs))


def aggregate(data, companies, q, cut):
    p = stamp(index(q) - 4)
    grouped = defaultdict(list)
    panel = defaultdict(lambda: defaultdict(dict))
    for r in companies:
        if r["period"] != q or r["known"] > cut:
            raise ValueError("公司截面时点不符")
        grouped[r["industry"]].append(r["code"])
    for (kind, period), rows in data.items():
        for row in rows:
            if not row["NOTICE_DATE"] or row["NOTICE_DATE"][:10] > cut:
                continue
            a = panel[row["SECUCODE"]][period]
            for key in FIELDS[kind].split(","):
                x = row.get(key)
                if x is not None and not math.isfinite(x):
                    raise ValueError(key)
                a[key] = x
    out = []
    for name, keys in sorted(grouped.items()):
        r = dict(industry=name, quarter=q, companies=len(keys))
        for label, field in [
            ("capex", "CONSTRUCT_LONG_ASSET"),
            ("ocf", "NETCASH_OPERATE"),
            ("book_inventory", "INVENTORY"),
        ]:

            def value(k, d):
                if field == "INVENTORY":
                    return panel[k][d].get(field)
                return ttm(panel[k], d, field)

            pairs = [(value(k, q), value(k, p)) for k in keys]
            pairs = [(x, y) for x, y in pairs if x is not None and y is not None]
            now = sum(x for x, y in pairs)
            old = sum(y for x, y in pairs)
            r[label + "_n"] = len(pairs)
            r[label + "_yi"] = round(now / 1e8, 4) if pairs else None
            r[label + "_prev_yi"] = round(old / 1e8, 4) if pairs else None
            r[label + "_yoy"] = round(100 * (now / old - 1), 3) if old > 0 else None
        out.append(r)
    return out


def numeric(text):
    text = text.replace("−", "-").replace("－", "-").replace(",", "")
    return float(text) if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", text) else None


def publication(doc):
    raw = re.search(r'name="PubDate" content="([^"]+)"', doc)
    if not raw:
        raise ValueError("未取得发布时间")
    return datetime.strptime(raw[1][:16].replace("/", "-"), "%Y-%m-%d %H:%M").strftime(
        "%Y-%m-%d %H:%M"
    )


def parse_nbs(doc, url, kind):
    known = publication(doc)
    title = clean(re.search(r"<title>(.*?)</title>", doc, re.S)[1])
    m = re.search(r"(\d{4})年(?:1[—－\-至～])?(\d+)月", title)
    if not m:
        m = re.search(r"(\d{4})年()", title)
        if not m or kind != "profit":
            raise ValueError("数据月份不明")
    year, mo = int(m[1]), int(m[2] or "12")
    period = date(year, mo, calendar.monthrange(year, mo)[1]).isoformat()
    if period > known[:10]:
        raise ValueError("未来数据")
    out = {}

    def add(ind, key, val, unit):
        v = numeric(val)
        if v is None:
            return
        item = dict(
            period=period, available_cn=known, series=key, industry=ind, value=v, unit=unit, url=url
        )
        if (ind, key) in out and out[ind, key] != item:
            raise ValueError("重复表格数据冲突")
        out[ind, key] = item

    for t in re.findall(r"<table\b.*?</table>", doc, re.S | re.I):
        rows = [
            [clean(x) for x in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", tr, re.S | re.I)]
            for tr in re.findall(r"<tr\b.*?</tr>", t, re.S | re.I)
        ]
        if not rows:
            continue
        header = "".join("".join(r) for r in rows[:3])
        active = ""
        if kind == "profit":
            if rows[0] != ["行业", "营业收入", "营业成本", "利润总额"] or "亿元" not in header:
                continue
            active = "profit"
        elif kind == "ppi" and ("环比" not in header or "同比" not in header):
            continue
        elif kind == "production" and ("同比增长" not in header or "绝对量" not in header):
            continue
        for r in rows:
            if not r:
                continue
            k = r[0]
            if not k or k == "总计":
                continue
            if kind == "ppi" and "主要行业出厂价格" in k:
                active = "ppi"
                continue
            if kind == "production" and k == "主要行业增加值":
                active = "value_added"
                continue
            if kind == "production" and "主要产品产量" in k:
                active = "output"
                continue
            if active == "profit" and len(r) == 7:
                for j, key in [
                    (1, "sales_ytd"),
                    (2, "sales_ytd_yoy"),
                    (3, "cost_ytd"),
                    (4, "cost_ytd_yoy"),
                    (5, "profit_ytd"),
                    (6, "profit_ytd_yoy"),
                ]:
                    add(k, key, r[j], "亿元" if j % 2 else "%")
            if active == "ppi" and len(r) == 4:
                add(k, "ppi_mom", r[1], "%")
                add(k, "ppi_yoy", r[2], "%")
            if active == "value_added" and len(r) == 5:
                add(
                    k,
                    "va_ytd_yoy" if mo == 2 and re.search("1[—－至-]2月", title) else "va_yoy",
                    r[2],
                    "%",
                )
            if active == "output" and len(r) == 5:
                units = re.fullmatch(r"(.+)（([^（）]+)）", k)
                if not units or units[1] in ("产品销售率", "出口交货值"):
                    continue
                for j, key in [
                    (1, "output"),
                    (2, "output_yoy"),
                    (3, "output_ytd"),
                    (4, "output_ytd_yoy"),
                ]:
                    if j < 3 and mo == 2 and re.search("1[—－至-]2月", title):
                        continue
                    add(units[1], key, r[j], units[2] if j % 2 else "%")
    if not out:
        raise ValueError(kind + " 表头或结构变化")
    return list(out.values())


PIG = {
    "hog": "全国生猪",
    "piglet": "全国仔猪",
    "pork": "全国猪肉",
    "corn": "全国玉米",
    "soymeal": "全国豆粕",
    "feed": "育肥猪配合饲料",
}


def parse_pig(doc, url):
    s = clean(doc)
    known = publication(doc)
    d = re.search(r"采集日为(\d+)月(\d+)日", s)
    if not d:
        raise ValueError("缺少采集日")
    y = int(known[:4]) - int(int(d[1]) > int(known[5:7]))
    period = date(y, int(d[1]), int(d[2])).isoformat()
    if not 0 <= (date.fromisoformat(known[:10]) - date.fromisoformat(period)).days < 35:
        raise ValueError("采集日异常")
    r = dict(period=period, available_cn=known)
    for k, n in PIG.items():
        a = re.search(n + r"平均价格([0-9.]+)元/公斤", s)
        if not a or float(a[1]) <= 0:
            raise ValueError("缺少" + n)
        r[k] = float(a[1])
    return dict(r, url=url)


def links(html, url):
    return [
        (urljoin(url, u), t)
        for u, t in re.findall(r"""href="(\./\d+/t\d+_\d+\.html?)"[^>]*title=['"]([^'"]*)""", html)
    ]


def supplements(c, cut, pages=10, weeks=8, months=4):
    urls = [NBS] + [NBS + f"index_{i}.html" for i in range(1, pages)]

    def getlinks(c, u):
        return links(c.get(u), u)

    types = {
        "profit": "规模以上工业企业利润",
        "ppi": "工业生产者出厂价格",
        "production": "规模以上工业增加值",
    }
    jobs = {}
    with ThreadPoolExecutor(3) as pool:
        for batch in pool.map(lambda u: c.attempt(u, getlinks, u), urls):
            for u, t in batch:
                for key, title in types.items():
                    if (
                        title in t
                        and list(jobs.values()).count(key) < months
                        and u.split("/")[-1][1:9] <= cut.replace("-", "")
                    ):
                        jobs[u] = key
    for k in types:
        if k not in jobs.values():
            c.errors.append(dict(task=k, error="目录没有可用月报"))

    def getnbs(c, u):
        return parse_nbs(c.get(u), u, jobs[u])

    with ThreadPoolExecutor(3) as pool:
        rows = [
            r
            for block in pool.map(lambda u: c.attempt(u, getnbs, u), jobs)
            for r in block
            if r["available_cn"][:10] <= cut
        ]
    for label in ("profit_ytd", "ppi_yoy", "output"):
        dates = {x["period"] for x in rows if x["series"] == label}
        if not dates or (date.fromisoformat(cut) - date.fromisoformat(max(dates))).days > 100:
            c.errors.append(dict(task=label, error="数据过旧或缺失"))
    if rows:
        table(c.root / "macro.csv", rows)
    saved = {
        r["url"]: r for r in read(HOME / "assets/hog-weekly.csv") if r["available_cn"][:10] <= cut
    }
    listing = c.attempt(MOA, getlinks, MOA)
    source = dict.fromkeys(
        u
        for u, t in listing
        if "畜产品和饲料集贸" in t and u.split("/")[-1][1:9] <= cut.replace("-", "")
    )

    def getpig(c, u):
        return parse_pig(c.get(u), u)

    for u in list(source)[:weeks]:
        if u in saved:
            continue
        x = c.attempt(u, getpig, u)
        if x and x["available_cn"][:10] <= cut:
            saved[u] = x
    result = []
    for x in sorted(saved.values(), key=lambda r: r["period"])[-weeks:]:
        result.append(
            dict(
                x,
                hog_corn_ratio=round(float(x["hog"]) / float(x["corn"]), 4),
                source_mode="原文复核存档" if x["available_cn"].endswith("23:59") else "网页采集",
            )
        )
    if result:
        table(c.root / "hog.csv", result)
    if not result or (date.fromisoformat(cut) - date.fromisoformat(result[-1]["period"])).days > 21:
        c.errors.append(dict(task="hog", error="没有近三周的采集值"))
    return rows, result


# Crosswalk is contextual only. A listed sector can be narrower than a statistical industry.
GROUPS = {
    "煤炭开采和洗选业": "煤炭开采",
    "开采专业及辅助性活动": "油服工程",
    "石油和天然气开采业": "油气开采",
    "黑色金属冶炼和压延加工业": "普钢 特钢Ⅱ",
    "有色金属冶炼和压延加工业": "工业金属",
    "农副食品加工业": "农产品加工 饲料",
    "食品制造业": "食品加工 乳品 休闲食品 调味发酵品Ⅱ",
    "酒、饮料和精制茶制造业": "白酒Ⅱ 非白酒 饮料乳品",
    "纺织业": "纺织制造",
    "纺织服装、服饰业": "服装家纺",
    "造纸和纸制品业": "造纸",
    "化学原料和化学制品制造业": "化学原料 化学制品 农化制品",
    "医药制造业": "中药Ⅱ 化学制药 生物制品",
    "化学纤维制造业": "化学纤维",
    "橡胶和塑料制品业": "橡胶 塑料",
    "非金属矿物制品业": "水泥 玻璃玻纤",
    "通用设备制造业": "通用设备",
    "专用设备制造业": "专用设备 工程机械",
    "汽车制造业": "汽车零部件 乘用车 商用车",
    "电气机械和器材制造业": "电机 电池 电网设备 光伏设备 风电设备",
    "计算机、通信和其他电子设备制造业": "计算机设备 通信设备 半导体 光学光电子 消费电子 元件",
    "电力、热力生产和供应业": "电力",
    "燃气生产和供应业": "燃气Ⅱ",
}
MAP = {k: v for v, ss in GROUPS.items() for k in ss.split()}
PRODUCT = {
    "煤炭开采": "原煤",
    "焦炭Ⅱ": "焦炭",
    "电力": "规模以上工业发电量",
    "半导体": "集成电路",
    "光伏设备": "太阳能电池（光伏电池）",
    "炼化及贸易": "原油加工量",
    "乘用车": "汽车",
    "纺织制造": "布",
    "计算机设备": "微型计算机设备",
    "水泥": "水泥",
    "普钢": "粗钢",
    "化学纤维": "化学纤维",
    "玻璃玻纤": "平板玻璃",
    "油气开采": "原油",
    "工业金属": "十种有色金属",
}


def context(accounts, macro, hogs, cut):
    rows = []
    for a in accounts:
        s = a["industry"]
        group = MAP.get(s)
        row = dict(a, context_industry=group, product=PRODUCT.get(s))
        for k, key in [
            ("profit_ytd_yoy", group),
            ("sales_ytd_yoy", group),
            ("ppi_yoy", group),
            ("va_yoy", group),
            ("output_yoy", PRODUCT.get(s)),
        ]:
            records = [
                x
                for x in macro
                if key
                and x["series"] == k
                and x["industry"] == key
                and x["available_cn"][:10] <= cut
            ]
            latest = max(records, key=lambda x: (x["period"], x["available_cn"]), default={})
            for f in ("value", "period", "available_cn", "url"):
                row[k + "_" + f] = latest.get(f)
        pig = max(
            (x for x in hogs if x["available_cn"][:10] <= cut and s == "养殖业"),
            key=lambda x: x["period"],
            default={},
        )
        for k in ("period", "available_cn", "hog", "piglet", "feed", "hog_corn_ratio", "url"):
            row["pig_" + k] = pig.get(k)
        rows.append(row)
    return rows


def attach(out, result, folder, cut):
    meta = json.loads((folder / "coverage.json").read_text(encoding="utf8"))
    if meta["cut"] != cut or meta["quarter"] != result[0]["quarter"]:
        raise ValueError("补充数据与扫描时点不符")
    by = {r["industry"]: r for r in read(folder / "context.csv")}
    selected = [by[x["industry"]] for x in result if x["industry"] in by]
    if not selected:
        return "\n无匹配的补充行业数据。\n"
    table(out / "context.csv", selected)
    lines = [
        "",
        "## 财报与产业交叉核对",
        "",
        "单位为同比百分数。存货按账面金额，资本开支和经营现金流取可比公司 TTM。统计局对应行业为宽口径参照。各指标可比家数、数据月份和原文见 context.csv。未改变模型评分。",
        "",
    ]
    if meta["errors"]:
        lines += ["本次采集不完整，请查看 coverage.json。", ""]
    for a in result:
        if len(result) > 1 and a["status"] != "优先复核":
            continue
        r = by.get(a["industry"])
        if not r:
            continue
        lines += ["### " + a["industry"], ""]

        def show(k):
            v = r[k + "_yoy"]
            return (v + "%" if v else "缺失或基期非正") + f"（{r[k+'_n']}/{r['companies']} 家）"

        lines += [
            f"资本开支 {show('capex')}，经营现金流 {show('ocf')}，账面存货 {show('book_inventory')}。",
            "",
        ]
        for k, label in [
            ("profit_ytd_yoy", "累计利润总额"),
            ("sales_ytd_yoy", "累计营收"),
            ("ppi_yoy", "出厂价"),
            ("va_yoy", "增加值"),
            ("output_yoy", "实物产量"),
        ]:
            if r[k + "_value"]:
                g = r["product"] if k == "output_yoy" else r["context_industry"]
                lines += [
                    f"- {r[k+'_period'][:7]} {g}{label}同比 {r[k+'_value']}%（[统计局 {r[k+'_available_cn'][:10]}]({r[k+'_url']})）"
                ]
        if r["pig_period"]:
            lines += [
                f"- {r['pig_period']} 生猪 {r['pig_hog']}、仔猪 {r['pig_piglet']}、育肥猪饲料 {r['pig_feed']} 元/公斤，猪玉米比 {r['pig_hog_corn_ratio']}（[农业农村部]({r['pig_url']})）"
            ]
        lines += [""]
    return "\n".join(lines) + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dir", required=True, type=Path, help="scan 原始季度目录")
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--as-of", default=datetime.now(CN).date().isoformat())
    p.add_argument("--quarter")
    p.add_argument("--cache", action="store_true")
    args = p.parse_args()
    root = args.out
    cut = date.fromisoformat(args.as_of).isoformat()
    q = args.quarter or max(x.stem[4:] for x in args.dir.glob("ytd-*.csv") if x.stem[4:] <= cut)
    if q > cut or stamp(index(q)) != q:
        p.error("报告期不符")
    if root.exists() and any(x.name != "raw" for x in root.iterdir()):
        p.error("请使用新目录，或只含 raw 的缓存目录")
    companies = read(args.dir / f"ytd-{q}.csv")
    if (args.dir / "snapshot.json").exists() and json.loads(
        (args.dir / "snapshot.json").read_text()
    )["as_of"] != cut:
        p.error("季度快照截止日期不符")
    c = Client(root, not args.cache)
    info = dict(cut=cut, quarter=q)
    try:
        data = fetch_accounts(c, q)
        accounts = aggregate(data, companies, q, cut)
        table(root / "accounts.csv", accounts)
        macro, hogs = supplements(c, cut)
        report = context(accounts, macro, hogs, cut)
        table(root / "context.csv", report)
        info.update(
            groups=len(accounts),
            companies=len(companies),
            macro=len(macro),
            hog_weeks=len(hogs),
            linked=sum(
                bool(x["profit_ytd_yoy_value"] is not None or x["sales_ytd_yoy_value"] is not None)
                for x in report
            ),
            matched={
                k: sum(r[k + "_n"] for r in accounts) for k in ("book_inventory", "capex", "ocf")
            },
        )
    finally:
        c.save()
        info["errors"] = c.errors
        dump(root / "coverage.json", info)
    print(json.dumps(info, ensure_ascii=False, indent=2))
    if c.errors:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
