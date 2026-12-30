"""Quarterly cross-sector research. Historical reconstructions use revised data."""

from pathlib import Path
import argparse, json, sqlite3, hashlib
from datetime import date
import numpy as np
import pandas as pd
from panel import stamp, index
from feeds import dump
import tenyear, signals
from vintage import vintage_audit, fit_weight, blend


def reports(folder, cut):
    result = {}
    for path in sorted(folder.glob("ytd-*.csv")):
        q = index(path.stem[4:])
        if stamp(q) > cut:
            continue
        a = pd.read_csv(path, dtype={"code": str})
        a = a[a.known.notna() & (a.known <= cut) & (a.period == stamp(q))].copy()
        a.index = a.code.str[:6]
        if not a.index.is_unique:
            raise ValueError(path)
        result[q] = a[["sales", "profit"]]
    return result


def single(data, t):
    return data[t] if t % 4 == 0 else data[t] - data[t - 1]


def screen(db, data, t, day):
    s = pd.read_sql(
        "select * from sector where day=? and level=3", db, params=[day]
    ).set_index("industry")
    c = pd.read_sql(
        "select code,industry from stock where day=?", db, params=[day]
    ).set_index("code")
    for j in (0, 1, 4, 5):
        c = c.join(single(data, t - j).add_suffix(str(j)))
    c = c.dropna()
    g = c.groupby("industry")
    f = g.sum(numeric_only=True)
    s["paired"] = g.size()
    for j in (0, 1, 4, 5):
        v = f["sales" + str(j)]
        s["margin" + str(j)] = 100 * f["profit" + str(j)] / v.where(v > 0)
    s["sales_yi"] = f.sales0 / 1e8
    s["yoy"] = 100 * (f.sales0 / f.sales4.where(f.sales4 > 0) - 1)
    s["sales_breadth"] = 100*(c.sales0>c.sales4).groupby(c.industry).mean()
    s["acceleration"] = s.yoy-100*(f.sales1/f.sales5.where(f.sales5>0)-1)
    s["breadth"] = 100 * (c.profit0 > c.profit4).groupby(c.industry).mean()
    s["delta"] = s.margin0 - s.margin4
    s["qoq"] = s.margin0 - s.margin1
    s["usable"] = (s.paired >= 5) & (s.paired >= 0.8 * s.n)
    s["gate"] = (
        s.usable & (s.pb_percentile <= 20) & (s.pb <= 1.5) & (s.negative_pe_pct >= 25)
    )
    s["turn"] = s.gate & (s.delta > 0) & (s.qoq > 0) & (s.breadth >= 50)
    drop = (c.profit0 - c.profit4).groupby(c.industry).idxmax()
    h = c.drop(drop).groupby("industry").sum(numeric_only=True)
    s["excluded"] = drop
    for j in (0, 1, 4):
        v = h["sales" + str(j)]
        s["ex" + str(j)] = 100 * h["profit" + str(j)] / v.where(v > 0)
    s["robust"] = s.turn & (s.ex0 > s.ex1) & (s.ex0 > s.ex4)
    return s, c


def accounts(raw, c, t, cut):
    rows = []
    for file in raw.glob("*"):
        try:
            batch = json.loads(file.read_bytes())["result"]["data"]
        except (KeyError, TypeError, ValueError):
            continue
        for r in batch:
            if not r.get("NOTICE_DATE") or r["NOTICE_DATE"][:10] > cut:
                continue
            for k in ("INVENTORY", "CONSTRUCT_LONG_ASSET"):
                for j in (0, 4):
                    if r.get(k) != None and r["REPORT_DATE"][:10] == stamp(t - j):
                        rows.append((r["SECUCODE"][:6], k + str(j), r[k]))
    if not rows:
        return pd.DataFrame()
    a = (
        pd.DataFrame(rows, columns=["code", "key", "value"])
        .drop_duplicates()
        .pivot(index="code", columns="key", values="value")
    )
    out = {}
    for k in ("INVENTORY", "CONSTRUCT_LONG_ASSET"):
        if not {k + "4", k + "0"} <= set(a):
            continue
        g = c[["industry"]].join(a[[k + "4", k + "0"]]).dropna().groupby("industry")
        h = g.sum()
        out[k + "_n"] = g.size()
        out[k + "_yoy"] = 100 * (h[k + "0"] / h[k + "4"].where(h[k + "4"] > 0) - 1)
    return pd.DataFrame(out)


def balance(stock, production, imports, demand, exports, rate):
    need = demand * (1 + rate)
    if min(stock, production, imports, exports) < 0 or need <= 0:
        raise ValueError("invalid balance")
    end = stock + production + imports - need - exports
    return end, max(0, -end), 100 * max(end, 0) / need


def supply(path, cut):
    from warehouse import visible

    with sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        rows = [x for x in visible(db, cut) if x["dataset"] == "usda_cn"]
    out = []
    if rows:
        for (entity, unit, basis), g in pd.DataFrame(rows).groupby(
            ["entity", "unit", "basis"]
        ):
            g = g[g.period == g.period.max()]
            d = dict(zip(g.metric, g.value))
            use = d.get("国内总消费", d.get("国内消费"))
            if not use or not {"期末库存", "产量", "进口", "出口"} <= set(d):
                continue
            for rate in (-0.05, 0, 0.05):
                end, gap, ratio = balance(
                    d["期末库存"], d["产量"], d["进口"], use, d["出口"], rate
                )
                out.append(
                    dict(
                        entity=entity,
                        unit=unit,
                        base=g.period.iloc[0],
                        demand_pct=rate * 100,
                        start=d["期末库存"],
                        net_end=end,
                        shortage=gap,
                        stock_use_pct=ratio,
                        source=g.source.iloc[0],
                    )
                )
    return pd.DataFrame(out)


# A recovery requires two consecutive year-on-year margin improvements.
def event(path):
    return next((i + 1 for i in range(1, len(path)) if min(path[i - 1 : i + 1]) > 0), 0)


features = ["delta", "qoq", "breadth", "yoy", "margin0"]


def delay(t, as_of):
    # Four quarter ends strictly after the research date. Exclude elapsed periods
    # even if their statements have not been released yet.
    if stamp(t)>as_of or stamp(t+4)<=as_of:
        raise ValueError("stale or future financial anchor")
    return sum(stamp(t+j) <= as_of for j in range(1,5))


def panel(db, data, end, day, offset=0, book=None):
    dates = [
        x[0]
        for x in db.execute(
            "select distinct day from sector where day<=? order by day", (day,)
        )
    ]
    parts = []
    for t in range(min(data) + 6, end + 1):
        limit = (
            pd.Timestamp(stamp(t)) + pd.offsets.MonthEnd([1, 2, 1, 4][t % 4])
        ).strftime("%Y-%m-%d")
        ds = [d for d in dates if d[:7] == limit[:7]]
        if t != end and not ds:
            continue
        if not all(j in data for j in range(t - 6, t + 1)):
            continue
        s, c = screen(db, data, t, day if t == end else ds[-1])
        signals.paired(c,s,t,book or {})
        parts.append(s.assign(t=t).reset_index())
    a = pd.DataFrame.from_records([rec for r in parts for rec in r.to_dict("records")])
    f = a[a.usable].set_index(["industry", "t"])
    a["offset"] = offset
    for j in range(1, 5):
        a["lead" + str(j)] = f.delta.reindex(
            pd.MultiIndex.from_arrays([a.industry, a.t + j + offset])
        ).values
    leads = ["lead" + str(i) for i in range(1, 5)]
    a["lag"] = a[leads].apply(
        lambda r: event(r.tolist()) if r.notna().all() else np.nan, axis=1
    )
    return a, c


def predict(a, t):
    b = a[a.usable].dropna(subset=features)
    offset = int(a.offset.iloc[0]) if "offset" in a else 0
    train = b[(b.t + 4 + offset < t) & (b.delta <= 0) & b.lag.notna()]
    test = b[(b.t == t) & (b.delta <= 0)].copy()
    if len(train) < 50 or test.empty:
        return pd.DataFrame()
    dims = features + [k for k in ("sales_breadth","acceleration","inventory","investment") if k in b]
    # Standardize only on mature history. Compare like with like, backing off
    # one incomplete pair at a time, never imputing absent supply data as zero.
    groups = {}
    results = []
    for _,row in test.iterrows():
        keys=tuple(k for k in dims if pd.notna(row[k]))
        if keys not in groups:
            use=list(keys)
            while True:
                subset=train.dropna(subset=use)
                if len(subset)>=50 or len(use)==len(features):break
                use.pop()
            scale=subset[use].std().replace(0,1)
            groups[keys]=(subset,use,scale,(subset[use]/scale).to_numpy())
        subset,use,scale,x=groups[keys]
        v=(row[use].astype(float)/scale).to_numpy()
        near = subset.iloc[np.argsort(np.abs(x - v).sum(axis=1), kind="stable")[:50]]
        hits = near[near.lag > 0]
        results.append(
            [
                len(hits),
                len(near),
                hits.lag.median(),
                hits.lag.quantile(0.25),
                hits.lag.quantile(0.75),
                ",".join(use),
            ]
        )
    test[["hits", "neighbors", "median_q", "q25", "q75"]] = [v[:5] for v in results]
    test["inputs"]=[v[5] for v in results]
    test["prior_rate"] = (train.lag > 0).mean()
    test["freq"] = test.hits / test.neighbors
    return test.sort_values(["freq", "industry"], ascending=[False, True])


def evaluate(a, end, forecast=None):
    log = []
    out = []
    offset = int(a.offset.iloc[0]) if "offset" in a else 0
    for t in range(a.t.min(), end - 3 - offset):
        if t % 4 == 3:
            continue
        r = predict(a, t)
        if r.empty:
            continue
        valid = r.dropna(subset=["lag"])
        top = r.head(10).dropna(subset=["lag"])
        if valid.empty or top.empty:
            continue
        weight = fit_weight(log, t)
        log.append((t + offset, valid))
        y = valid.lag > 0
        out.append(
            dict(
                origin=stamp(t),
                eligible=len(r),
                scored=len(valid),
                top_n=len(top),
                hits=int((top.lag > 0).sum()),
                precision=(top.lag > 0).mean(),
                base=y.mean(),
                weight=weight,
                calibrated_brier=((blend(valid, weight) - y.astype(float)) ** 2).mean(),
                baseline_brier=((valid.prior_rate - y.astype(float)) ** 2).mean(),
                brier=((valid.freq - y.astype(float)) ** 2).mean(),
                mae_quarters=(top.median_q - top.lag).where(top.lag > 0).abs().mean(),
            )
        )
    if forecast is not None and not forecast.empty:
        forecast["weight"] = fit_weight(log, end)
        forecast["adjusted"] = blend(forecast, forecast.weight)
    return pd.DataFrame(out)


def shocks(s):
    cases = []
    for points, book, multiple in [(-2, -0.10, -0.20), (0, 0, 0), (2, 0.05, 0.20)]:
        x = s[["name", "margin0", "pb"]].copy()
        x["margin_change_pp"] = points
        x["profit_change_yi"] = s.sales_yi * points / 100
        x["profit_change_pct"] = 100 * points / s.margin0.where(s.margin0 > 0)
        x["book_change_pct"] = book * 100
        x["pb_change_pct"] = multiple * 100
        x["price_change_pct"] = 100 * ((1 + book) * (1 + multiple) - 1)
        x["book_flat_half_reversion_pct"] = s.pb_to_prior_median_pct / 2
        cases.append(x)
    return pd.concat(cases)


def technical(path, day):
    a = pd.read_csv(path, dtype={"code": str})
    out = {}
    for code, g in a[a.day <= day].groupby("code"):
        z = g.sort_values("day").set_index("day")
        z.index = pd.to_datetime(z.index)
        if not z.index.is_unique or z.volume.isna().any() or (z.volume<0).any():
            print("Rejected invalid weekly observations",code)
            continue
        weekly = z.resample("W-FRI").agg({"close": "last", "volume": "sum"})
        w = weekly[weekly.index <= pd.Timestamp(day)].dropna(subset=["close"]).tail(156)
        if (
            len(w) < 104 or (w.close<=0).any()
            or w.index.to_series().diff().max() > pd.Timedelta(days=21)
            or (pd.Timestamp(day) - w.index[-1]).days > 7
        ):
            continue
        price = w.close.iloc[-1]
        lows = w.close.resample("QE").min()
        base = lows[lows.index <= w.index[-1]].tail(8).min()
        dist = 100 * (price / base - 1)
        span = 100 * (w.close.tail(52).max() / w.close.tail(52).min() - 1)
        end = w.index[-1]
        begin = end - pd.DateOffset(years=10)
        full = weekly.dropna(subset=["close"])
        ref = full[(full.index>=begin) & (full.index<end)].volume
        vol = None
        if (len(ref)>=480 and ref.index[0]<=begin+pd.Timedelta(days=14)
                and ref.index[-1]>=end-pd.Timedelta(days=21)
                and ref.index.to_series().diff().max()<=pd.Timedelta(days=21)):
            vol = tenyear.percentile(ref.tolist(),w.volume.iloc[-1])
        dd = 100 * (price / w.close.max() - 1)
        out[code] = dict(
            basis=z.basis.iloc[-1] if "basis" in z else "unadjusted",
            week=str(w.index[-1].date()),
            drawdown=dd,
            range52=span,
            distance=dist,
            volume_rank=vol,
            base_ok=(-5 <= dist <= 10 and span <= 45 and dd <= -30),
            quiet=vol is not None and vol <= 20,
        )
    return pd.DataFrame.from_dict(out, orient="index")


def refresh(a):
    import subprocess, sys
    from panel import download

    base = Path(__file__).parent
    dest = a.refresh
    dest.mkdir(parents=True, exist_ok=False)

    def call(name, *parts):
        subprocess.run(
            [sys.executable, str(base / (name + ".py")), *map(str, parts)], check=True
        )

    if a.day != str(pd.Timestamp.now(tz="Asia/Shanghai").date()):
        raise ValueError("联网更新仅允许今日")
    a.fin = dest / "fin"
    download(a.fin, a.quarter, 32, a.day, False)
    signals.statements(dest/"statements",a.fin,a.quarter,a.day)
    a.classes = dest / "classes"
    call("bridge", "history", "sh", "sz", "--day", a.day, "--out", dest / "classes")
    call("universe", "--bridge", dest / "classes", "--out", dest / "market")
    a.db = dest / "market/universe.sqlite"
    call(
        "enrich",
        "--dir",
        a.fin,
        "--out",
        dest / "plus",
        "--as-of",
        a.day,
        "--quarter",
        a.quarter,
    )
    a.raw = dest / "plus/raw"
    call(
        "free_history",
        "--mode",
        "supply",
        "--db",
        dest / "supply.sqlite",
        "--out",
        dest / "supply",
    )
    a.supply = dest / "supply.sqlite"
    from watchdata import prepare

    a.watch = dest / "watch"
    prepare(a.watch, a.db, a.fin, a.quarter, a.day, a.map)
    a.production = dest / "public.sqlite"
    call(
        "warehouse", "build", "--public", "--db", a.production, "--out", dest / "public"
    )


def review(root, current, t):
    logs = []
    for f in sorted(root.glob("*/forecast.csv")):
        if not (f.parent / "done.json").exists():
            continue
        old = pd.read_csv(f, dtype={"industry": str})
        for r in old.itertuples():
            if r.t >= t:
                continue
            start = r.t + getattr(r,"offset",0)
            path = current[
                (current.industry == r.industry)
                & (current.t > start)
                & (current.t <= start + 4)
                & current.usable
            ].sort_values("t")
            if list(path.t) != list(range(int(start) + 1, int(start) + 5)):
                continue
            logs.append(
                dict(
                    snapshot=f.parent.name,
                    industry=r.industry,
                    frequency=r.freq,
                    observed_q=event(path.delta.tolist()),
                )
            )
    return pd.DataFrame(logs)


def portfolio(s, tech, mapping, limit):
    # One ETF per chain. Missing evidence never becomes an entry.
    used = set()
    chosen = {}
    for r in mapping.sort_values("priority").itertuples():
        if r.code not in tech.index or r.industry not in s.index or pd.isna(r.chain):
            chosen[r.code] = ("missing", 0)
            continue
        x = s.loc[r.industry]
        z = tech.loc[r.code]
        if x.pb_percentile >= 75 or (x.delta < 0 and x.qoq < 0):
            chosen.setdefault(r.code, ("exit", 0))
        elif (
            r.chain not in used
            and r.code not in chosen
            and x.robust
            and z.base_ok
            and z.quiet
        ):
            chosen[r.code] = ("candidate", 0)
            used.add(r.chain)
        else:
            chosen.setdefault(r.code, ("hold_out", 0))
    n = len(used)
    weight = min(0.30, 1 / n) if n >= 3 else 0
    plans = [
        dict(
            code=k,
            action=(
                ("watch" if not weight else "stage_6m")
                if v[0] == "candidate"
                else (
                    "exit_review"
                    if v[0] == "exit"
                    else v[0] if v[0] == "missing" else "no_entry"
                )
            ),
            target_pct=100 * weight if v[0] == "candidate" else 0,
            monthly_budget=limit * weight / 6 if v[0] == "candidate" else 0,
        )
        for k, v in chosen.items()
    ]
    plans.append(
        dict(
            code="CASH",
            action="unallocated",
            target_pct=100 * (1 - weight * n),
            monthly_budget=0,
        )
    )
    return pd.DataFrame(plans)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("db", "fin", "raw", "supply", "bars", "map", "refresh"):
        p.add_argument("--" + k, type=Path)
    p.add_argument("--budget", type=float, default=100000)
    p.add_argument("--archive", type=Path, default=Path("local/radar"))
    p.add_argument("--classes", type=Path)
    p.add_argument("--production", type=Path)
    p.add_argument("--watch", type=Path)
    p.add_argument("--quarter", required=True)
    p.add_argument(
        "--as-of",
        dest="day",
        required=True,
        type=lambda s: date.fromisoformat(s).isoformat(),
    )
    a = p.parse_args()
    if (a.archive / a.day).exists():
        p.error("归档已存在")
    if a.refresh:
        refresh(a)
    if not a.db or not a.fin or a.budget <= 0:
        p.error("need --db and --fin or --refresh")
    t = index(a.quarter)
    data = reports(a.fin, a.day)
    if t not in data or not all(j in data for j in range(t - 6, t + 1)):
        p.error("missing quarterly inputs")
    with sqlite3.connect(a.db.resolve().as_uri() + "?mode=ro", uri=True) as db:
        day = db.execute(
            "select max(day) from sector where day<=?", (a.day,)
        ).fetchone()[0]
        if (
            not day
            or day < a.quarter
            or (date.fromisoformat(a.day) - date.fromisoformat(day)).days > 40
        ):
            p.error("stale prices")
        offset = delay(t, a.day)
        frame, c = panel(db, data, t, day, offset, signals.load(a.fin))
        series = tenyear.history(db,day)
        current = frame.t == t
        for i,row in frame[current].iterrows():
            for key,v in tenyear.ranks(series.get(row.industry,[]),row).items():
                frame.loc[i,key]=v if v is not None else np.nan
        gate = frame.usable & (frame.pb_percentile<=20) & (frame.pb<=1.5) & (frame.negative_pe_pct>=25)
        frame["gate"] = gate
        frame["turn"] = gate & (frame.delta>0) & (frame.qoq>0) & (frame.breadth>=50)
        frame["robust"] = frame.turn & (frame.ex0>frame.ex1) & (frame.ex0>frame.ex4)
        coverage = (
            vintage_audit(db, a.fin, a.classes, a.day) if a.classes else pd.DataFrame()
        )
    s = (
        frame[frame.t == t]
        .set_index("industry")
        .drop(columns=["lead1", "lead2", "lead3", "lead4", "lag"])
    )
    if a.raw:
        extra=accounts(a.raw,c,t,a.day)
        s=s.join(extra.drop(columns=s.columns,errors="ignore"))
    s = s.sort_values(["robust", "turn", "gate", "delta"], ascending=False)
    out = a.archive / a.day
    if out.exists():
        raise ValueError("归档目录已存在，请另选 --archive")
    out.mkdir(parents=True, exist_ok=False)

    def save(name, x):
        if len(x.columns):
            x.round(5).to_csv(out / (name + ".csv"), encoding="utf-8-sig", index=False)

    save("screen", s.reset_index())
    docs=pd.read_csv(a.fin/f"ytd-{a.quarter}.csv",dtype=str)
    names=dict(zip(docs.code.str[:6],docs.company)) if "company" in docs else {}
    save("leaders",signals.leaders(c,names))
    if a.supply:
        balances = supply(a.supply, a.day)
        if balances.empty:
            raise ValueError("无可用供需快照")
        save("balance", balances)
    pred = predict(frame, t)
    audit = evaluate(frame, t, pred)
    legacy=evaluate(frame.drop(columns=["sales_breadth","acceleration","inventory","investment"],errors="ignore"),t)
    if not legacy.empty and not audit.empty:
        audit["legacy_brier"]=audit.origin.map(legacy.set_index("origin").calibrated_brier)
    if not pred.empty:
        pred["window_start"] = pred.q25.map(
            lambda x: stamp(t + offset + int(np.floor(x))) if pd.notna(x) else ""
        )
        pred["window_end"] = pred.q75.map(
            lambda x: stamp(t + offset + int(np.ceil(x))) if pd.notna(x) else ""
        )
        pred["lift_pp"] = 100*(pred.adjusted-pred.prior_rate)
        pred["candidate"] = (pred.adjusted.round(5)>pred.prior_rate.round(5)) & (pred.window_start>a.day)
        pred = pred.sort_values(["adjusted","freq","industry"],ascending=[False,False,True])
        save("forward",pred.loc[pred.candidate,["industry","name","adjusted","prior_rate","lift_pp",
             "hits","neighbors","window_start","window_end","pb_percentile","pe_percentile","gate"]])
        save(
            "forecast",
            pred[
                [
                    "industry",
                    "name",
                    "t",
                    "offset",
                    "hits",
                    "neighbors",
                    "window_start",
                    "window_end",
                    "freq",
                    "prior_rate",
                    "weight",
                    "adjusted",
                    "candidate",
                    "lift_pp",
                    "inputs",
                    "median_q",
                    "q25",
                    "q75",
                    "gate",
                ]
            ],
        )
    save("vintage", coverage)
    save("evaluation", audit)
    save("elasticity", shocks(s).reset_index())
    if a.watch:
        from watchdata import industry, rows_for_week

        receipts, prod = industry(a.watch / "receipts", a.day, a.production)
        save("receipts", receipts)
        save("production", prod)
        reps = rows_for_week(a.watch, a.day, out / "weekly.csv")
        a.bars = out / "weekly.csv"
    tech = technical(a.bars, a.day) if a.bars else pd.DataFrame()
    if a.watch:
        report = reps.join(tech.drop(columns="basis", errors="ignore"), on="code")
        report["eligible"] = report.code.isin(tech.index) & report.basis.eq("qfqweek")
        save("representatives", report)
    if not tech.empty:
        save("technical", tech.rename_axis("code").reset_index())
    save("review", review(a.archive, frame, t))
    from feeds import read, table
    import desk
    if a.raw and (a.raw.parent/"macro.csv").exists():
        output=[r for r in read(a.raw.parent/"macro.csv") if r["series"]=="output_yoy" and r["available_cn"][:10]<=a.day]
        if output:table(out/"macro.csv",output)
    def records(key):
        file=out/(key+".csv")
        return read(file) if file.exists() else []
    view=dict(updated=a.day,day=day,rows=records("screen"),**{k:records(k) for k in
                ("forecast","leaders","representatives","macro","receipts")})
    desk.build(view)
    results=[]
    for row in view["rows"]:
        key=row["industry"]
        item=view["desk"]["rows"][key]
        results.append(dict(industry=key,name=row["name"],grade=item["grade"],score=item["score"],
            quality=item["quality"],etf=item["etf"],leaders=" / ".join(x["code"] for x in item["leaders"]),
            **{k:" / ".join(item[k]) for k in ("why","risks","checks","veto","gaps")},
            **{"profit_"+str(i):c["profit"] for i,c in enumerate(item["scenario"]["cases"])}))
    table(out/"desk.csv",results)
    if a.map:
        if a.watch and "basis" in tech:
            tech = tech[tech.basis.isin(["qfqweek", "em_qfq", "total_return"])]
        if tech.empty:
            raise ValueError("missing technical evidence")
        save(
            "plan",
            portfolio(
                s,
                tech,
                pd.read_csv(a.map, dtype={"industry": str, "code": str}),
                a.budget,
            ),
        )
    # Future evaluations can reconstruct the information actually stored on this run.
    import shutil

    frozen = out / "frozen"
    frozen.mkdir()
    inputs = [a.db, *a.fin.glob("ytd-*.csv"), *a.fin.glob("physical-*.json")]
    if a.classes:
        inputs.extend(a.classes / k for k in ["history.csv", "sh.csv", "sz.csv"])
    for f in inputs:
        shutil.copyfile(f, frozen / f.name)
    info = dict(
        frozen_hashes={
            f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in frozen.iterdir()
        },
        captured_at=pd.Timestamp.now(tz="Asia/Shanghai").isoformat(),
        as_of=a.day,
        price_day=day,
        quarter=a.quarter,
        sectors=len(s),
        gate=int(s.gate.sum()),
        turn=int(s.turn.sum()),
        robust=int(s.robust.sum()),
        origins=len(audit),
        strict_backtest="disabled: original vintages not established",
        warning="revised historical samples, not a trading backtest",
        hashes={
            f.name: hashlib.sha256(f.read_bytes()).hexdigest()
            for f in out.glob("*.csv")
        },
    )
    info["inputs"] = {
        k: str(getattr(a, k))
        for k in (
            "db",
            "fin",
            "supply",
            "raw",
            "bars",
            "map",
            "watch",
            "classes",
            "production",
        )
        if getattr(a, k)
    }
    dump(out / "done.json", info)
    print(info)


if __name__ == "__main__":
    main()
