"""Keep external evidence, market observations and current classifications distinct."""

import csv
import io
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlparse
from feeds import CN, read, table
from replay import Evidence

COLS = ["code", "period", "known_at", "field", "value", "source"]


def merge_feeds(client, config, inputs, cut):
    """Merge versioned, publicly accessible HTTPS CSVs or local authorized exports."""
    rows = []
    for src in inputs:
        if src.startswith("https://"):
            parsed = urlparse(src)
            if parsed.username or parsed.password or parsed.query or parsed.fragment:
                raise ValueError("外部数据地址仅接受无凭据、无参数的公开 HTTPS CSV")
            values = list(csv.DictReader(io.StringIO(client.get(src))))
        else:
            values = read(Path(src))
        if not values:
            raise ValueError("空外部指标文件")
        for r in values:
            if not set(COLS).issubset(r) or r["code"] not in config:
                raise ValueError("证据列缺失或代码不匹配")
            if r["source"].lower().startswith("demo"):
                raise ValueError("演示文件仅用于 --demo")
            if r["known_at"][:10] <= cut:
                rows.append({k: r[k] for k in COLS})
    Evidence(rows)
    table(client.root / "evidence.csv", rows, COLS)
    return len(rows)


def coverage(client, config, cut):
    """List source coverage; do not label company samples as entire industries."""
    root = client.root

    def records(name):
        return read(root / name) if (root / name).exists() else []

    bars = records("bars.csv")
    reports = records("statements.csv")
    observations = records("industry.csv")
    output = []
    for code, u in config.items():
        ds = [r["day"] for r in bars if r["code"] == code]
        facts = [r for r in observations if r["sector"] == u["sector"]]
        rs = [r for r in reports if r["code"] in u["stocks"]]
        output.append(
            dict(
                sector=u["sector"],
                code=code,
                price_start=min(ds, default=""),
                price_end=max(ds, default=""),
                trading_days=len(ds),
                financial_rows=len(rs),
                actual_companies=len(set(r["code"] for r in rs)),
                configured_companies=len(u["stocks"]),
                industry_rows=len(facts),
                last_publication=max((r["available_cn"] for r in facts), default=""),
                indicators="|".join(sorted(set(r["indicator"] for r in facts))),
            )
        )
    table(root / "universe-coverage.csv", output)
    return output


def sample_trends(root, config):
    rows = read(root / "statements.csv")
    out = []
    for code, u in config.items():
        sample = {s: {} for s in u["stocks"]}
        if not sample:
            continue
        for r in rows:
            if r["code"] in sample:
                sample[r["code"]][r["quarter"]] = r
        for q in sorted(set.intersection(*(set(x) for x in sample.values()))):
            prev = str(int(q[:4]) - 1) + q[4:]
            if not all(prev in a for a in sample.values()):
                continue
            g = [a[q] for a in sample.values()]
            h = [a[prev] for a in sample.values()]

            def total(group, k):
                if any(not a[k] for a in group):
                    return None
                return sum(float(a[k]) for a in group)

            def growth(k):
                x, y = total(g, k), total(h, k)
                return round(100 * (x / y - 1), 4) if y and y > 0 and x is not None else None

            out.append(
                dict(
                    code=code,
                    sector=u["sector"],
                    period=q,
                    sample="|".join(sample),
                    known_after=max(a["known_after"] for a in g + h),
                    profit_ttm=total(g, "PARENT_NETPROFIT_TTM"),
                    ocf_ttm=total(g, "NETCASH_OPERATE_TTM"),
                    capex_yoy=growth("CONSTRUCT_LONG_ASSET_TTM"),
                    sales_yoy=growth("TOTAL_OPERATE_INCOME_TTM"),
                    book_inventory_yoy=growth("INVENTORY"),
                )
            )
    if out:
        table(root / "sample-trends.csv", out)
    return len(out)
