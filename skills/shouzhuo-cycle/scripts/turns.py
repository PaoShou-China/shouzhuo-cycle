"""Sector earnings screen and analog-based conditional reversal scenarios."""

import argparse, json, math
from datetime import date, datetime
from pathlib import Path
from statistics import median, median_low

from feeds import CN, table, read, dump
from panel import stamp, index, build, download

PROXY = {
    "生猪": "养殖业",
    "生猪养殖": "养殖业",
    "粮食种子": "种植业",
    "种子": "种植业",
    "种业": "种植业",
    "中药材": "中药Ⅱ",
    "焦煤": "煤炭开采",
    "PVC": "化学原料",
}
SKIP = {"未分类", "银行Ⅱ", "证券Ⅱ", "保险Ⅱ", "多元金融", "综合Ⅱ"}


def eligible(r):
    return (
        r["industry"] not in SKIP
        and r["valid"] >= 5
        and r["valid"] >= r["total"] * 0.7
        and r["m0"] is not None
    )


def weak(r):
    return r["m0"] <= median(r["m" + str(j)] for j in range(-4, 1)) and (
        r["m0"] <= r["m-4"] - 0.5 or r["loss"] >= 30
    )


def vector(r):
    m = r["m0"]
    d = m - r["m-1"]
    return [
        m / 5,
        (m - r["m-4"]) / 3,
        d / 1,
        (d - r["m-1"] + r["m-2"]) / 1.5,
        r["loss"] / 25,
        r["loss_change"] / 10,
        r["breadth"] / 25,
        r["sales_yoy"] / 20,
    ]


def event(path):
    """Relative margin change since observation. Require two gains, no transient bounce."""
    for i in range(2, min(5, len(path))):
        if path[i] > path[i - 1] > path[i - 2] and path[i] >= 0.5:
            return i
    return 0


def archive(rows, t):
    by = {(r["industry"], index(r["quarter"])): r for r in rows if eligible(r)}
    records = []
    for (sector, i), r in by.items():
        if i + 4 > t or not weak(r):
            continue
        path = [0.0]
        for j in range(i + 1, min(i + 6, t) + 1):
            a = by.get((sector, j))
            if not a:
                break
            path.append(path[-1] + a["m0"] - a["m-1"])
        if len(path) < 5:
            continue
        lag = event(path)
        post = path[lag + 2] - path[lag] if lag and len(path) > lag + 2 else None
        records.append(
            (
                r,
                vector(r),
                dict(
                    industry=sector,
                    anchor=r["quarter"],
                    lag=lag,
                    trough=path.index(min(path[:lag])) if lag else None,
                    delta4=round(path[4], 4),
                    after2=round(post, 4) if post is not None else None,
                ),
            )
        )
    return records


def pctile(x, p):
    if not x:
        return None
    a = sorted(x)
    z = p * (len(a) - 1)
    l = int(z)
    return round(a[l] + (z - l) * (a[math.ceil(z)] - a[l]), 4)


def nearest(r, records):
    v = vector(r)
    best = {}
    for a, w, o in records:
        if a["industry"] == r["industry"]:
            continue
        dist = math.dist(v, w)
        if dist > 3.5:
            continue
        if o["industry"] not in best or best[o["industry"]]["distance"] > dist:
            best[o["industry"]] = dict(**o, distance=round(dist, 5))
    return sorted(best.values(), key=lambda x: (x["distance"], x["industry"]))[:40]


def release(i):
    return f'{i//4+int(i%4==3)}-{["04","08","10","04"][i%4]}'


def assess(r, records, cut):
    a = dict(r)
    i = index(r["quarter"])
    ok = eligible(r)
    x = nearest(r, records) if ok and weak(r) else []
    h = [o for o in x if o["lag"]]
    n = len(x)
    changes = [o["delta4"] for o in x]
    wins = [o["delta4"] for o in h]
    post = [o["after2"] for o in h if o["after2"] is not None]
    periods = len(set(o["anchor"] for o in x))
    supported = n >= 15 and periods >= 3
    matched = supported and len(h) >= 5
    d = r["m0"] - r["m-1"] if ok else None
    flags = []
    if ok:
        if d > 0:
            flags.append("利润率回升")
        if d > r["m-1"] - r["m-2"]:
            flags.append("斜率改善")
        if r["breadth"] >= 50:
            flags.append("至少半数增利")
        if r["loss_change"] < 0:
            flags.append("亏损面收窄")
        if r["sales_yoy"] > 0:
            flags.append("收入增长")
    status = "观察"
    if not ok:
        status = "口径不适用" if r["industry"] in SKIP else "公司覆盖不足"
    elif not weak(r):
        status = "不在低位"
    elif (
        release(i + 4) <= cut[:7]
        or (date.fromisoformat(cut) - date.fromisoformat(r["quarter"])).days > 125
    ):
        status = "报告期过旧"
    elif not supported:
        status = "类比不足"
    elif r["leader_share"] > 60:
        status = "龙头集中"
    elif len(flags) >= 3 and len(h) / n >= 0.4 and median(changes) > 0:
        status = "优先复核"
    elif len(flags) < 2:
        status = "改善不足"

    def window(p):
        if not matched:
            return None
        lag = sorted(o["lag"] for o in h)[math.ceil(p * len(h)) - 1]
        return stamp(i + lag)[:4] + "Q" + str((i + lag) % 4 + 1)

    lows = [o["trough"] for o in h if o.get("trough") is not None]
    bottom = stamp(i + median_low(lows)) if matched and len(lows) >= 5 else None
    gain = pctile(wins, 0.5) if matched else None
    a.update(
        status=status,
        trough_median=bottom,
        dq_pp=round(d, 4) if ok else None,
        signals="|".join(flags),
        count=len(flags),
        samples=n,
        anchors=periods,
        hits=len(h),
        freq_pct=round(100 * len(h) / n, 1) if supported else None,
        early=window(0.25),
        central=window(0.5),
        late=window(0.75),
        expected_release=release(i + int(median_low([o["lag"] for o in h]))) if matched else None,
        downside_pp=pctile(changes, 0.25) if supported else None,
        base_pp=pctile(changes, 0.5) if supported else None,
        upside_pp=pctile(changes, 0.75) if supported else None,
        conditional_pp=gain,
        gain_yi=round(gain * r["sales_yi"] / 100, 3) if matched else None,
        post_n=len(post),
        post2_pp=pctile(post, 0.5) if matched and len(post) >= 5 else None,
    )
    return a, x


def screen(rows, cut):
    end = max(r["quarter"] for r in rows)
    pool = archive([r for r in rows if index(r["quarter"]) >= index(end) - 11], index(end))
    short = (
        archive([r for r in rows if index(r["quarter"]) >= index(end) - 7], index(end))
        if min(index(r["quarter"]) for r in rows) < index(end) - 7
        else []
    )
    result = []
    matches = {}
    for r in rows:
        if r["quarter"] != end:
            continue
        a, x = assess(r, pool, cut)
        other = assess(r, short, cut)[0] if short else {}
        a.update(
            short_freq=other.get("freq_pct"),
            short_status=other.get("status"),
            sensitive=other.get("status") != a["status"] if other else None,
        )
        result.append(a)
        matches[r["industry"]] = x
    order = ["优先复核", "观察", "龙头集中", "改善不足", "类比不足"]
    result.sort(
        key=lambda a: (
            order.index(a["status"]) if a["status"] in order else 9,
            -a["count"],
            -(a["freq_pct"] or 0),
            a["industry"],
        )
    )
    return result, matches


def resolve(name, names):
    term = PROXY.get(name, name)
    if term in names:
        return term
    options = [x for x in names if term in x]
    if len(options) != 1:
        raise ValueError(f"行业需唯一匹配，候选 {options}。可先执行 scan 或用 --codes 自定义样本。")
    return options[0]


def scenarios(a, cap, pe, growth):
    if a["base_pp"] is None:
        return []
    result = []
    for label, key in [
        ("下四分位", "downside_pp"),
        ("中位", "base_pp"),
        ("上四分位", "upside_pp"),
        ("确认反转子样本", "conditional_pp"),
    ]:
        if a[key] is None:
            continue
        target = a["m0"] + a[key]
        profit = a["sales_yi"] * (1 + growth / 100) * target / 100
        result.append(
            dict(
                case=label,
                margin_pct=round(target, 4),
                profit_yi=round(profit, 3),
                increment_yi=round(profit - a["profit_yi"], 3),
                profit_growth_pct=(
                    round(100 * (profit / a["profit_yi"] - 1), 2) if a["m0"] >= 1 else None
                ),
                market_change_pct=(
                    round(100 * (profit * pe / cap - 1), 2) if cap and pe and profit > 0 else None
                ),
            )
        )
    return result


def read_panel(path):
    rows = read(path)
    seen = set()
    for r in rows:
        k = r["quarter"], r["industry"]
        if stamp(index(k[0])) != k[0] or k in seen:
            raise ValueError("季度或分组重复")
        seen.add(k)
        for f, s in r.items():
            if f in ("industry", "quarter"):
                continue
            v = float(s) if s else None
            if v is not None and not math.isfinite(v):
                raise ValueError("面板存在非有限值")
            r[f] = v
        if not 0 <= r["valid"] <= r["total"]:
            raise ValueError("公司数异常")
    return rows


def describe(a):
    def fmt(k):
        return (
            "—" if a[k] is None else str(round(a[k], 2)) if isinstance(a[k], float) else str(a[k])
        )

    if a["dq_pp"] is not None and abs(a["dq_pp"]) < 0.005:
        a = dict(a, dq_pp=f"{a['dq_pp']:.4f}")
    return f"|{a['industry']}|{a['status']}|{int(a['valid'])}/{int(a['total'])}|{fmt('m0')}|{fmt('dq_pp')}|{fmt('loss')}|{fmt('breadth')}|{a['hits']}/{a['samples']}|{fmt('early')} ~ {fmt('late')}|{fmt('conditional_pp')}|{fmt('post2_pp')}|"


def report_text(result, cut, detail):
    picks = [a for a in result if a["status"] == "优先复核"]
    selected = result if detail else picks
    lines = [
        f"# 行业盈利修复研究 · 截至 {cut}",
        "",
        f"报告期 {result[0]['quarter']}，扫描 {len(result)} 组，优先复核 {len(picks)} 组。",
        "",
        "同类历史频数仅用于筛查。窗口取已达标样本确认季度的中间 50%。第四季修复指从当前至四个季度后，后续两季指从确认至其后两个季度。单位为百分点。空缺表示证据不足。",
        "",
        "|行业|结论|有效/总数|净利率%|季变动|亏损面%|增利面%|类比命中/总数|确认窗口|达标组第四季修复|确认后两季变化|",
        "|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|",
    ]
    lines.extend(describe(a) for a in selected)
    if not selected:
        lines += ["", "没有同时通过筛选条件的行业。"]
    if not detail:
        watch = [r for r in result if r["status"] == "观察" and r["count"] >= 3][:5]
        if watch:
            lines += ["", "## 次级观察，未通过全部优先条件", "", lines[6], lines[7]]
            lines.extend(describe(r) for r in watch)
    for a in selected:
        lines += [
            "",
            f"## {a['industry']}",
            "",
            (
                f"支持项　{a['signals'] or '暂无'}。收入同比 {a['sales_yoy']:.2f}%，亏损面季变化 {a['loss_change']:.2f} 个百分点。最大一家公司收入占比 {a['leader_share']:.2f}%。"
                if a["valid"]
                else "缺少可比财务数据。"
            ),
        ]
        if a["short_freq"] is not None:
            lines += [
                "",
                f"改用最近 16 季原始数据，达标频数占比 {a['short_freq']}%，结论为「{a['short_status']}」。"
                + ("对样本长度敏感。" if a["sensitive"] else "两种长度的分类相同。"),
            ]
        if a["central"]:
            lines += [
                "",
                f"达标类比推算的低点中位季末 {a['trough_median']}（含当前报告期），中位确认期 {a['central']}，按通常披露节奏约在 {a['expected_release']} 可核对。类比样本覆盖 {a['anchors']} 个锚点季度。四季后全部类比的净利率变化 P25 / P50 / P75 为 {a['downside_pp']} / {a['base_pp']} / {a['upside_pp']} 个百分点。仅看达标组且收入不变，对应利润变化 {a['gain_yi']} 亿元。确认后两季有 {a['post_n']} 个可跟踪样本。",
            ]
        else:
            lines += ["", "未形成有足够样本的转折窗口，检查行业是否处于低位及覆盖限制。"]
        lines += [
            "",
            "下季若增利企业不足一半且净利率继续下降，撤销优先观察。需再核实产品价格、库存和有效产能。",
        ]
    lines += [
        "",
        "统计口径为上市公司滚动归母净利润合计除以营收合计。历史分类和报表可能经修订，类比频数不是未来概率。低点、确认及确认后的变化均为条件统计，不能直接推断股价底部。",
    ]
    return "\n".join(lines) + "\n"


def hurdles(r):
    """Linear repairs beginning next quarter. Not model forecasts."""
    if not eligible(r):
        return []
    i = index(r["quarter"])
    out = []
    for lag in (2, 3, 4):
        out.append(
            dict(
                period=stamp(i + lag),
                release_month=release(i + lag),
                min_gain_pp=round(0.5 / lag, 5),
                breakeven_pp=round(max(0, -r["m0"]) / lag, 5),
                profit_per_pp_yi=round(r["sales_yi"] / 100, 3),
            )
        )
    return out


def diagnose(rows):
    # Use a trailing 20 raw quarters (12 valid feature dates) at every origin.
    last = max(index(r["quarter"]) for r in rows)
    full = {(o["industry"], o["anchor"]): o for _, _, o in archive(rows, last)}
    out = []
    for t in range(min(index(r["quarter"]) for r in rows) + 11, last - 3):
        pool = archive([r for r in rows if index(r["quarter"]) >= t - 11], t)
        for r in rows:
            if index(r["quarter"]) != t or not eligible(r) or not weak(r):
                continue
            a, _ = assess(r, pool, stamp(t))
            future = full.get((r["industry"], r["quarter"]))
            out.append(
                dict(
                    industry=r["industry"],
                    quarter=r["quarter"],
                    status=a["status"],
                    freq_pct=a["freq_pct"],
                    realised_lag=future["lag"] if future else None,
                    realised_pp=future["delta4"] if future else None,
                )
            )
    return out


def audit_summary(audit):
    result = []
    for label in ["全部低位", "优先复核", "其余低位"]:
        selected = [
            r
            for r in audit
            if label == "全部低位" or (r["status"] == "优先复核") == (label == "优先复核")
        ]
        valid = [r for r in selected if r["realised_lag"] is not None]
        hits = sum(r["realised_lag"] > 0 for r in valid)
        result.append(
            dict(
                group=label,
                total=len(selected),
                valid=len(valid),
                hits=hits,
                quarters=len({r["quarter"] for r in valid}),
                ratio=round(100 * hits / len(valid), 2) if valid else None,
                median_delta_pp=pctile([r["realised_pp"] for r in valid], 0.5),
            )
        )
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    verbs = p.add_subparsers(dest="action", required=True)
    for v in ["scan", "turn"]:
        a = verbs.add_parser(v)
        if v == "turn":
            a.add_argument("industry")
            a.add_argument("--codes", help="自定义公司六位代码，逗号分隔")
            a.add_argument("--market-cap", type=float, help="同样本总市值，亿元")
            a.add_argument("--pe", type=float, help="情景市盈率")
            a.add_argument("--growth", type=float, default=0, help="四季后营收同比百分数")
        a.add_argument("--dir", type=Path, default=Path("local/history"))
        a.add_argument("--out", type=Path, required=True)
        a.add_argument("--as-of", type=lambda s: date.fromisoformat(s).isoformat())
        a.add_argument("--quarter", choices=None, help="最后报告期末 YYYY-MM-DD")
        a.add_argument(
            "--periods",
            type=int,
            default=20,
            help="采集季度数。默认20，增加到32可做滚动诊断，当期模型最多使用20季",
        )
        a.add_argument("--panel", type=Path, help="scan 生成的 panel.csv，连同 meta.json 使用")
        a.add_argument("--warehouse", type=Path, help="data build 生成的行业数据库")
        a.add_argument("--context", type=Path, help="enrich 输出目录，须与研究截止日一致")
        a.add_argument("--fetch", action="store_true")
        a.add_argument("--cache", action="store_true")
    args = p.parse_args()
    detail = args.action == "turn"
    if args.out.exists() and any(args.out.iterdir()):
        p.error("请另选空输出目录")
    codes = None
    if detail:
        cap, pe, g = args.market_cap, args.pe, args.growth
        if (
            (cap is None) != (pe is None)
            or any(not math.isfinite(v) or v <= 0 for v in (cap, pe) if v is not None)
            or not math.isfinite(g)
            or g <= -100
        ):
            p.error("市值和 PE 需同时指定正数，收入增幅须大于 -100%")
        if args.codes:
            codes = set(args.codes.split(","))
            if any(not k.isdigit() or len(k) != 6 for k in codes) or len(codes) < 5:
                p.error("至少五家不同公司，六位代码")
    if args.panel:
        if codes or args.fetch or args.quarter:
            p.error("面板模式不能改变样本或报告期")
        meta = json.loads(args.panel.with_name("meta.json").read_text(encoding="utf8"))
        cut = meta["as_of"]
        if args.as_of and cut != args.as_of:
            p.error("请重新生成相应时点的面板")
        rows = read_panel(args.panel)
    else:
        cut = args.as_of or datetime.now(CN).date().isoformat()
        dt = date.fromisoformat(cut)
        q = args.quarter or max(
            stamp(i) for i in range((dt.year - 2) * 4, (dt.year + 1) * 4) if release(i) < cut[:7]
        )
        if stamp(index(q)) != q or q > cut or not 9 <= args.periods <= 60:
            p.error("请检查报告期及季度数")
        if args.fetch:
            if (args.dir / "snapshot.json").exists():
                p.error("另选目录以保护已有快照")
            download(args.dir, q, args.periods, cut, args.cache)
            dump(args.dir / "snapshot.json", dict(as_of=cut, quarter=q, periods=args.periods))
        rows = build(
            args.dir, q, args.periods, cut, codes, "自选·" + args.industry if codes else None
        )
        meta = dict(
            as_of=cut,
            quarter=q,
            periods=args.periods,
            source="https://data.eastmoney.com/bbsj/",
            codes=sorted(codes or []),
        )
    if not args.panel and not args.fetch and (args.dir / "snapshot.json").exists():
        stored = json.loads((args.dir / "snapshot.json").read_text(encoding="utf8"))
        if cut > stored["as_of"]:
            p.error("复用旧快照须明确给出当时的 --as-of 或使用 --panel")
    if not rows or max(r["quarter"] for r in rows) != meta["quarter"] or meta["quarter"] > cut:
        p.error("截止报告期不符")
    result, matches = screen(rows, cut)
    out = args.out
    warning = ""
    if detail:
        name = resolve(
            "自选·" + args.industry if codes else args.industry, [a["industry"] for a in result]
        )
        if not codes and name != args.industry:
            warning = (
                f"查询「{args.industry}」使用「{name}」作为宽口径代理，结果仅适用于代理行业。\n\n"
            )
        result = [r for r in result if r["industry"] == name]
        a = result[0]
        scenarios_out = scenarios(a, cap, pe, g)
        meta.update(request=args.industry, proxy=name, market_cap_yi=cap, pe=pe, growth_pct=g)
        thresholds = hurdles(a)
        if thresholds:
            table(out / "hurdles.csv", thresholds)
        table(out / "history.csv", [r for r in rows if r["industry"] == name])
        if scenarios_out:
            table(out / "scenarios.csv", scenarios_out)
    else:
        table(out / "panel.csv", rows)
        audit = diagnose(rows)
        if audit:
            table(out / "diagnostics.csv", audit)
            table(out / "audit.csv", audit_summary(audit))
    dump(out / "meta.json", meta)
    table(out / "screen.csv", result)
    match_rows = [dict(target=r["industry"], **m) for r in result for m in matches[r["industry"]]]
    if match_rows:
        table(out / "matches.csv", match_rows)
    msg = warning + report_text(result, cut, detail)
    if not detail and audit:
        msg += "\n## 滚动历史检查\n\n每次仅取此前 20 个季度拟合，随后四季度核对。样本窗口重叠，存在修订和分类偏差。\n\n|分组|有效/入组|命中|命中占比%|观察季度数|\n|---|---:|---:|---:|---:|\n"
        for v in audit_summary(audit):
            ratio = v["ratio"] if v["ratio"] is not None else "—"
            msg += f"|{v['group']}|{v['valid']}/{v['total']}|{v['hits']}|{ratio}|{v['quarters']}|\n"
    if detail and thresholds:
        msg += f"\n假设收入不变，净利率每提高 1 个百分点，归母利润增加 {thresholds[0]['profit_per_pp_yi']} 亿元。下表假定从下季度开始匀速改善，仅供检验假设。扭亏栏为达到零利润的要求。\n\n"
        msg += "|目标季末|每季最少提高百分点|扭亏所需每季百分点|可复核月份|\n|---|---:|---:|---|\n"
        for z in thresholds:
            msg += f"|{z['period']}|{z['min_gain_pp']}|{z['breakeven_pp']}|{z['release_month']}|\n"
    if detail and a["post2_pp"] is not None:
        msg += f"\n确认后两季的净利率变化中位数 {a['post2_pp']:+.2f} 个百分点，按当期收入折算利润变化 {a['post2_pp']*a['sales_yi']/100:+.2f} 亿元。该变化不与四季修复相加。\n"
    if detail and scenarios_out:
        msg += (
            f"\n四季后营收增长假设 {g}%。利润单位亿元。未提供估值参数或利润非正时不推算市值。\n\n"
        )
        msg += "|情景|利润|利润增量|市值变化%|\n|---|---:|---:|---:|\n"
        for row in scenarios_out:
            v = row["market_change_pct"]
            msg += f"|{row['case']}|{row['profit_yi']}|{row['increment_yi']}|{v if v is not None else '—'}|\n"
    if args.context:
        from enrich import attach

        msg += attach(out, result, args.context, cut)
    if args.warehouse:
        from research_link import link

        msg += link(args.warehouse, cut, result, out)
    (out / "report.md").write_text(msg, encoding="utf8")
    print(msg)


if __name__ == "__main__":
    main()
