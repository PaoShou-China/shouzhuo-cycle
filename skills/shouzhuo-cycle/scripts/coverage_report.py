"""Read-only audit of live, non-demo signal inputs, using the same feature code as replay."""

from datetime import date
import json
from feeds import HOME, read, table
from replay import Evidence, technical, features, load_bars
from score import RULES, CORE
import csv


def metadata():
    with (HOME / "references/metrics.tsv").open(encoding="utf8") as f:
        items = list(csv.DictReader(f, delimiter="\t"))
    rules = {k: (group, w) for group, (_, r) in RULES.items() for k, w, _ in r}
    if len(items) != len(rules) or {r["field"] for r in items} != set(rules):
        raise ValueError("字段与评分代码不一致")
    return [
        dict(
            r, group=rules[r["field"]][0], weight=rules[r["field"]][1], core=int(r["field"] in CORE)
        )
        for r in items
    ]


def audit(args):
    data = metadata()
    if not args.dir:
        return data
    config = json.loads(args.universe.read_text(encoding="utf8"))
    base = next(c for c, u in config.items() if u["sector"] == "基准")
    prices = load_bars(read(args.dir / "bars.csv"))
    if not all(c in prices for c in config):
        raise ValueError("行情缺少指定代码")
    dates = sorted(set.intersection(*(set(prices[c]) for c in config)))
    if not dates:
        raise ValueError("没有共同交易日")
    if any({d for d in prices[c] if dates[0] <= d <= dates[-1]} != set(dates) for c in config):
        raise ValueError("共同交易日不完整")
    eligible = [
        d
        for d, nxt in zip(dates, dates[1:])
        if d[:7] != nxt[:7]
        and d + " 15:00" <= args.cut
        and (date.fromisoformat(nxt) - date.fromisoformat(d)).days <= 15
    ]
    if not eligible:
        raise ValueError("没有可确认的月末交易日")
    day = eligible[-1]
    hist = features({c: {d: v for d, v in prices[c].items() if d <= day} for c in config})
    paths = set(args.evidence)
    if (args.dir / "evidence.csv").exists():
        paths.add(args.dir / "evidence.csv")
    rows = [r for f in paths for r in read(f)]
    if any(r["source"].lower().startswith("demo") or r["code"] not in config for r in rows):
        raise ValueError("发现演示数据或未知标的")
    ev = Evidence(rows)
    out = []
    for c, item in config.items():
        if c == base:
            continue
        m = ev.snapshot(c, day)
        tech = technical(hist, c, day, base)
        inputs = {**tech, **m}
        coverage = sum(x["weight"] for x in data if x["field"] in inputs)
        for r in data:
            k = r["field"]
            out.append(
                dict(
                    code=c,
                    sector=item["sector"],
                    day=day,
                    weighted_coverage=coverage,
                    **r,
                    value=inputs.get(k),
                    origin="外部或衍生" if k in m else "行情计算" if k in tech else "缺失",
                    risk_clear=m.get("risk_clear"),
                    history_ok=m.get("history_ok")
                )
            )
    return out
