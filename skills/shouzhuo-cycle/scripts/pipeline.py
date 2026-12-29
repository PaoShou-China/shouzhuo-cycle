"""Command line orchestrator for data ingestion, validation and historical simulation."""

import argparse
import json
from pathlib import Path
from datetime import datetime, date, timedelta
from collections import defaultdict
from bridges import merge_feeds, coverage, sample_trends
from feeds import HOME, CN, Client, download_market, census, industries, table, read, dump
from replay import simulate, load_bars, Evidence, month, FIELDS

CONFIG = HOME / "assets" / "universe.json"
MODES = ["strict", "dip", "dca", "hold", "benchmark"]


def finance_check(root, quarter):
    """Reconcile independent API tables for the same companies and fiscal window."""
    f = root / f"companies-{quarter}.csv"
    if not f.exists() or not (root / "statements.csv").exists():
        return []
    panel = {r["code"].split(".")[0]: r for r in read(f)}
    result = []
    for r in read(root / "statements.csv"):
        if r["quarter"] != quarter or r["code"] not in panel:
            continue
        x = panel[r["code"]]
        if not r["PARENT_NETPROFIT_TTM"] or not x["profit_ttm"]:
            continue
        diff = float(r["PARENT_NETPROFIT_TTM"]) - float(x["profit_ttm"])
        result.append(
            dict(
                code=r["code"],
                quarter=quarter,
                profit_difference_cny=round(diff, 2),
                matched=abs(diff) < 1,
            )
        )
    if result:
        table(root / "reconcile.csv", result)
    return result


def pull(args, config):
    root = args.dir
    if root.exists() and any(f.name != "raw" for f in root.iterdir()):
        raise SystemExit("快照目录已有数据，请改用空目录或只含 raw 的目录")
    c = Client(root, not args.cache)
    info = {"as_of": args.as_of, "requested": args.only}
    try:
        if args.only in ("all", "market", "financials"):
            info.update(download_market(c, config, args.as_of, args.only))
        if args.only in ("all", "industry"):
            info["industry_observations"] = c.attempt("industry", industries, args.as_of)
        if args.only in ("all", "census"):
            for q in args.quarter:
                info[q] = c.attempt("census-" + q, census, q, args.as_of)
                if args.only == "all" and info[q]:
                    checks = finance_check(root, q)
                    info[q]["checked"] = len(checks)
                    if any(not r["matched"] for r in checks):
                        c.errors.append(dict(task=q, error="财务表间存在差异，需复核"))
        if args.feeds:
            info["external_rows"] = c.attempt(
                "external", merge_feeds, config, args.feeds, args.as_of
            )
        if (root / "statements.csv").exists():
            info["sample_rows"] = sample_trends(root, config)
        coverage(c, config, args.as_of)
    finally:
        c.save()
        info["errors"] = c.errors
        dump(root / "coverage.json", info)
        print(json.dumps(info, ensure_ascii=False, indent=2))
    if c.errors and not args.allow_partial:
        raise SystemExit(2)


def replay(args, config):
    bars = load_bars(read(args.dir / "bars.csv"))
    extra = args.dir / "evidence.csv"
    if extra.exists() and extra not in args.evidence:
        args.evidence.append(extra)
    facts = [r for path in args.evidence for r in read(path)]
    if any(r["code"] not in config for r in facts):
        raise ValueError("evidence ticker not in universe")
    if not args.demo and any(r["source"].lower().startswith("demo") for r in facts):
        raise ValueError("模拟数据须使用 --demo")
    ev = Evidence(facts)
    out = args.out
    if out.exists() and any(out.iterdir()):
        raise SystemExit("结果目录已有文件，另选 --out 保留原结果")
    if args.start >= args.end:
        raise ValueError("起止日顺序错误")
    chosen = MODES if args.mode == "all" else [args.mode]
    summaries = []
    windows = []
    for mode in chosen:

        def run(start, end):
            return simulate(
                bars,
                config,
                ev,
                start,
                end,
                mode,
                args.capital,
                args.fee,
                args.slippage,
                args.lot,
                args.demo,
            )

        s, curve, trades, checks = run(args.start, args.end)
        s["demo"] = args.demo
        summaries.append(s)
        table(out / f"{mode}-nav.csv", curve)
        table(
            out / f"{mode}-trades.csv",
            trades,
            ["signal", "day", "code", "side", "qty", "fill", "fee", "reason"],
        )
        if checks:
            table(out / "strict-signals.csv", checks)
            gaps = defaultdict(int)
            for row in checks:
                for k in filter(None, row["missing"].split("|")):
                    gaps[row["code"], k] += 1
            table(
                out / "missing.csv",
                [dict(code=c, field=k, months=gaps[c, k]) for c, k in sorted(gaps)],
                ["code", "field", "months"],
            )
        if args.rolling:
            # Full calendar months only. Keep the preceding month end for the first decision.
            ends = [r["day"] for r, nxt in zip(curve, curve[1:]) if r["day"][:7] != nxt["day"][:7]]
            for a, b in zip(ends, ends[args.rolling :]):
                if month(b) - month(a) != args.rolling:
                    continue
                result = run(a, b)[0]
                windows.append(dict(**result, demo=args.demo))
    table(out / "summary.csv", summaries)
    if windows:
        table(out / "windows.csv", windows)
    supported = [s for s in summaries if s["mode"] == "strict" and s["orders"]]
    note = (
        "严格版没有成交，不能估计其胜率。"
        if not supported
        else "严格版有成交，参阅信号及费用流水。"
    )
    if "strict" not in chosen:
        note = "本次未运行严格版。"
    if args.demo:
        note = "模拟数据，仅验证流程。" + note
    meta = dict(
        inputs={k: str(v) for k, v in vars(args).items()},
        config=config,
        comment=note,
        windows=len(windows),
        evidence_rows=len(facts),
        source_bars=str(args.dir / "bars.csv"),
    )
    import hashlib

    meta["hashes"] = {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in [args.dir / "bars.csv", *args.evidence, args.universe]
    }
    dump(out / "run.json", meta)
    print((out / "summary.csv").read_text(encoding="utf-8-sig"), note)


def iso(s):
    return date.fromisoformat(s).isoformat()


def parse():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="verb", required=True)
    now = datetime.now(CN).date()
    a = sub.add_parser("sync", help="公开行情、三张财报、全行业截面及产业数据")
    a.add_argument(
        "--only", choices=["all", "market", "financials", "industry", "census"], default="all"
    )
    a.add_argument("--quarter", action="append", type=iso, help="报告期末，可重复")
    a.add_argument("--as-of", type=iso, default=now.isoformat())
    a.add_argument(
        "--feeds", action="append", default=[], help="指标 CSV 路径或公开 HTTPS 地址，可重复"
    )
    a.add_argument("--cache", action="store_true", help="重用已下载响应，不代表实时")
    a.add_argument("--allow-partial", action="store_true", help="仍保留错误清单")
    b = sub.add_parser("backtest", help="输出 NAV、交易、证据缺口和滚动收益")
    b.add_argument("--start", type=iso, required=True)
    b.add_argument("--end", type=iso, required=True)
    b.add_argument("--mode", choices=["all"] + MODES, default="all")
    b.add_argument("--evidence", type=Path, action="append", default=[])
    b.add_argument("--fee", type=float, default=3, help="每边基点")
    b.add_argument("--slippage", type=float, default=5, help="每边基点")
    b.add_argument("--capital", type=float, default=100000)
    b.add_argument("--lot", type=int, default=100)
    b.add_argument("--rolling", type=int, default=0, help="按完整自然月滚动，0 关闭")
    b.add_argument("--out", type=Path, default=Path("local/result"))
    b.add_argument("--demo", action="store_true")
    for sp in (a, b):
        sp.add_argument("--dir", type=Path, default=Path("local/data"))
        sp.add_argument("--universe", type=Path, default=CONFIG)
    args = p.parse_args()
    config = json.loads(args.universe.read_text(encoding="utf-8-sig"))
    if sum(x["sector"] == "基准" for x in config.values()) != 1:
        p.error("指定唯一的交易日历基准")
    if not all(
        len(code) == 6
        and code.isdigit()
        and u["group"]
        and u["sector"]
        and all(len(x) == 6 and x.isdigit() for x in u["stocks"])
        for code, u in config.items()
    ):
        p.error("检查六位代码和行业分组")
    if args.verb == "sync":
        if any(q > args.as_of for q in args.quarter or []):
            p.error("报告期晚于截止日")
        if not args.quarter:
            cut = date.fromisoformat(args.as_of)
            args.quarter = [
                max(
                    f"{y}-{q}"
                    for y in (cut.year - 1, cut.year)
                    for q in ("03-31", "06-30", "09-30", "12-31")
                    if f"{y}-{q}" <= (cut - timedelta(days=65)).isoformat()
                )
            ]
        pull(args, config)
    else:
        if args.rolling < 0:
            p.error("rolling 必须大于等于零")
        replay(args, config)


if __name__ == "__main__":
    parse()
