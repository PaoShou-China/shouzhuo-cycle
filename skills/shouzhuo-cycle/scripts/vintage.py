"""Conservative historical coverage gate. Never impute unavailable filings."""

from panel import stamp, index
from pathlib import Path
import pandas as pd
import numpy as np


def vintage_audit(db, folder, classes, cut):
    known = {}
    for path in folder.glob("ytd-*.csv"):
        a = pd.read_csv(path, dtype=str)
        known[index(path.stem[4:])] = pd.Series(
            a.known.values, index=a.code.str[:6]
        ).dropna()
    history = pd.read_csv(classes / "history.csv", dtype=str)
    exits = []
    for f in ["sh", "sz"]:
        e = pd.read_csv(classes / (f + ".csv"), dtype=str)
        e.columns = ["code", "name", "first", "last"]
        e["exchange"] = f
        exits.append(e)
    exits = pd.concat(exits)
    results = []
    dates = [
        x[0]
        for x in db.execute(
            "SELECT DISTINCT day FROM stock WHERE day<=? ORDER BY day", (cut,)
        )
    ]
    for t in sorted(known):
        if t % 4 == 3:
            continue
        end = (
            pd.Timestamp(stamp(t)) + pd.offsets.MonthEnd([1, 2, 1, 4][t % 4])
        ).strftime("%Y-%m-%d")
        dates_t = [d for d in dates if d[:7] == end[:7]]
        if not dates_t or end > cut:
            continue
        d = dates_t[-1]
        need = {i for i in (t, t - 1, t - 4, t - 5)}
        need |= {i - 1 for i in need if i % 4}
        if not need <= known.keys():
            continue
        # End-of-month cutoff for filings; trading close is a separate timestamp.
        eligible = set.intersection(
            *[set(known[j].index[known[j] <= end]) for j in need]
        )
        stocks = pd.read_sql(
            "SELECT code,industry,retrieved FROM stock WHERE day=?", db, params=[d]
        )
        then = (
            history[(history.start_date <= d) & (history.update_time <= end)]
            .sort_values("start_date")
            .drop_duplicates("symbol", keep="last")
            .set_index("symbol")
        )
        classified = stocks.code.map(then.industry_code) == stocks.industry
        visible = stocks.code.isin(eligible) & classified
        strict = visible & (stocks.retrieved.str[:10] <= end)
        item = dict(
            quarter=stamp(t),
            cut=end,
            market_day=d,
            universe=len(stocks),
            filed=int(stocks.code.isin(eligible).sum()),
            matched=int(visible.sum()),
            strict=int(strict.sum()),
        )
        for f in ["sh", "sz"]:
            # SH suspension dates flag potentially missing rows, never infer formal delisting.
            expected = set(
                exits[
                    (exits.exchange == f) & (exits["first"] <= d) & (exits["last"] > d)
                ].code
            )
            item[f + "_expected"] = len(expected)
            item[f + "_missing"] = len(expected - set(stocks.code))
        item["status"] = (
            "blocked"
            if item["strict"] < 0.95 * len(stocks)
            or item["sh_missing"]
            or item["sz_missing"]
            else "review"
        )
        results.append(item)
    return pd.DataFrame(results)


def fit_weight(log, t):
    # Blend only from completed earlier forecast cohorts, with a ridge penalty.
    prior = [r for origin, r in log if origin + 4 < t and len(r)]
    if not prior:
        return 0.0
    past = pd.concat(prior)
    x = past.freq - past.prior_rate
    y = (past.lag > 0).astype(float) - past.prior_rate
    return float(np.clip((x * y).sum() / ((x * x).sum() + 10), 0, 1))


def blend(x, w):
    return x.prior_rate + w * (x.freq - x.prior_rate)
