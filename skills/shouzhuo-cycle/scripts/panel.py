"""Collect comparable quarterly A-share earnings snapshots."""

from feeds import Client, EM, table, read, ttm
from urllib.parse import quote
from datetime import date
from concurrent.futures import ThreadPoolExecutor
import json, math

DATES = ["03-31", "06-30", "09-30", "12-31"]


def stamp(i):
    return f"{i//4}-{DATES[i%4]}"


def index(q):
    return int(q[:4]) * 4 + DATES.index(q[5:])


def fetch(c, q, page):
    expr = f"(REPORTDATE='{q}')(SECURITY_TYPE_CODE=\"058001001\")"
    u = (
        EM
        + "?reportName=RPT_LICO_FN_CPD&columns=SECUCODE,SECURITY_NAME_ABBR,REPORTDATE,PUBLISHNAME,PARENT_NETPROFIT,TOTAL_OPERATE_INCOME,NOTICE_DATE,UPDATE_DATE,SECURITY_TYPE&pageSize=500&pageNumber="
        + str(page)
        + "&filter="
        + quote(expr, safe="")
        + "&sortColumns=SECURITY_CODE&sortTypes=1"
    )
    try:
        result = json.loads(c.get(u))["result"]
    except (KeyError,ValueError):
        result = None
    if not result:
        result = json.loads(c.get(u.replace("SECURITY_NAME_ABBR,","")))["result"]
    if not result or not 1 <= result["pages"] <= 50:
        raise ValueError(q + " 无结果")
    return result


def download(root, end, n, cut, cache):
    if end > cut or not 5 <= n <= 60:
        raise ValueError("检查报告期及季度数 5..60")
    c = Client(root, not cache)

    def pull(i):
        q = stamp(i)
        first = fetch(c, q, 1)
        rec = first["data"][:]
        with ThreadPoolExecutor(3) as pool:
            for p in pool.map(lambda j: fetch(c, q, j), range(2, first["pages"] + 1)):
                if p["count"] != first["count"]:
                    raise ValueError("分页变动")
                rec.extend(p["data"])
        if len(rec) != first["count"] or len({r["SECUCODE"] for r in rec}) != len(rec):
            raise ValueError("漏页或重复")
        rows = []
        for r in rec:
            code = r["SECUCODE"]
            if r["REPORTDATE"][:10] != q or r["SECURITY_TYPE"] != "A股":
                raise ValueError("报告期或证券类型不匹配")
            known = max(r["NOTICE_DATE"] or "", r["UPDATE_DATE"] or "")[:10]
            if not code.endswith((".SH", ".SZ", ".BJ")) or not r["NOTICE_DATE"] or known > cut:
                continue
            x, y = r["PARENT_NETPROFIT"], r["TOTAL_OPERATE_INCOME"]
            rows.append(
                dict(
                    code=code,
                    company=r.get('SECURITY_NAME_ABBR') or '',
                    industry=r["PUBLISHNAME"] or "未分类",
                    period=q,
                    known=known,
                    profit=x,
                    sales=y,
                )
            )
        table(root / f"ytd-{q}.csv", rows)
        print(q, len(rows), flush=True)

    with ThreadPoolExecutor(2) as pool:
        list(
            pool.map(
                lambda i: c.attempt(stamp(i), lambda _: pull(i)),
                range(index(end), index(end) - n, -1),
            )
        )
    c.save()
    if c.errors:
        raise ValueError(c.errors)


from collections import defaultdict


def build(root, end, n, cut, codes=None, name=None):
    """Build one fixed five-TTM cohort per industry and observation date."""
    data = defaultdict(dict)
    stop = index(end)
    for i in range(stop - n + 1, stop + 1):
        q = stamp(i)
        for r in read(root / f"ytd-{q}.csv"):
            k = r["code"]
            if r["period"] != q or q in data[k]:
                raise ValueError("重复或错期 " + k)
            if date.fromisoformat(r["known"]).isoformat() > cut:
                continue
            if r["known"] < q:
                raise ValueError("披露日早于报告期")
            for f in ("sales", "profit"):
                v = float(r[f]) if r[f] else None
                if v is not None and not math.isfinite(v):
                    raise ValueError(f)
                r[f] = v
            data[k][q] = r
    vals = defaultdict(dict)
    for k, p in data.items():
        for q, r in p.items():
            x, y = ttm(p, q, "profit"), ttm(p, q, "sales")
            if x is not None and y is not None and y > 0:
                vals[k][index(q)] = (x, y)
    out = []
    for i in range(stop - n + 9, stop + 1):
        q = stamp(i)
        groups = defaultdict(list)
        for k, p in data.items():
            if q not in p:
                continue
            groups[p[q]["industry"]].append(k)
            if codes and k.split(".")[0] in codes:
                groups[name].append(k)
        for sector, keys in sorted(groups.items()):
            group = [k for k in keys if all(j in vals[k] for j in range(i - 4, i + 1))]
            size = len(group)
            a = dict(
                industry=sector,
                quarter=q,
                total=len(codes) if codes and sector == name else len(keys),
                valid=size,
            )

            def totals(j):
                z = [vals[k][j] for k in group if j in vals[k]]
                x = sum(t[0] for t in z)
                y = sum(t[1] for t in z)
                return x, y, 100 * x / y if y else None

            x, y, m = totals(i)
            metrics = dict(
                sales_yi=y / 1e8,
                profit_yi=x / 1e8,
                loss=None,
                loss_change=None,
                breadth=None,
                sales_yoy=None,
                leader_share=None,
            )
            if size:

                def loss(j):
                    return 100 * sum(vals[k][j][0] < 0 for k in group) / size

                metrics.update(
                    loss=loss(i),
                    loss_change=loss(i) - loss(i - 1),
                    breadth=100 * sum(vals[k][i][0] > vals[k][i - 1][0] for k in group) / size,
                    sales_yoy=100 * (y / totals(i - 4)[1] - 1),
                    leader_share=100 * max(vals[k][i][1] for k in group) / y,
                )
            for j in range(-4, 1):
                metrics["m" + str(j)] = totals(i + j)[2]
            out.append(
                {**a, **{k: round(v, 5) if v is not None else None for k, v in metrics.items()}}
            )
    if not out:
        raise ValueError("季度不足，至少需要9个季度")
    return out
