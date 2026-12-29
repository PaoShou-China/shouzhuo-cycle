"""Snapshot weekly quotes and exchange inventory, retaining coverage failures."""

import json, argparse, sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pandas as pd
import requests


def weekly(code):
    ticker = (
        "sh"
        if code.startswith(("5", "6"))
        else "sz" if code.startswith(("0", "1", "3")) else "bj"
    ) + code
    url = (
        "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param="
        + ticker
        + ",week,,,240,qfq"
    )
    r = requests.get(url, timeout=18)
    r.raise_for_status()
    data = r.json()["data"][ticker]
    key = "qfqweek" if data.get("qfqweek") else "week"
    return [
        dict(code=code, day=x[0], close=float(x[2]), volume=float(x[5]), basis=key)
        for x in data[key]
    ]


def representatives(db, fin, q, day):
    with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as conn:
        codes = pd.read_sql(
            "select code,industry from stock where day=(select max(day) from stock where day<=?)",
            conn,
            params=[day],
        )
    a = pd.read_csv(fin / f"ytd-{q}.csv")
    a = a[a.known <= day].copy()
    a["code"] = a.code.str[:6]
    return (
        codes.merge(a[["code", "sales"]])
        .sort_values(["sales", "code"], ascending=[False, True])
        .drop_duplicates("industry")[["industry", "code"]]
        .dropna()
    )


def quotes(codes, folder):
    folder.mkdir(parents=True, exist_ok=True)

    def one(code):
        f = folder / (code + ".json")
        if f.exists():
            return
        try:
            rows = weekly(code)
            if not rows:
                raise ValueError("empty")
            f.write_text(json.dumps(rows))
        except Exception as e:
            print(code, str(e)[:100], flush=True)

    with ThreadPoolExecutor(7) as pool:
        list(pool.map(one, codes))


SYMBOLS = "V JM J SA FG RB HC CU AL ZN NI SN PB SS RU PP L MA TA EG BU FU SP I SF SM UR".split()


def receipts(folder, day):
    from feeds import EM

    folder.mkdir(exist_ok=True, parents=True)

    def one(k):
        path = folder / (k + ".csv")
        if path.exists():
            return
        params = dict(
            reportName="RPT_FUTU_STOCKDATA",
            columns="SECURITY_CODE,TRADE_DATE,ON_WARRANT_NUM,ADDCHANGE",
            filter=f"""(SECURITY_CODE="{k}")(TRADE_DATE<='{day}')""",
            pageNumber=1,
            pageSize=500,
            sortTypes="-1",
            sortColumns="TRADE_DATE",
            source="WEB",
            client="WEB",
        )
        try:
            rows = requests.get(EM, params=params, timeout=30).json()["result"]["data"]
            if not rows or any(r["SECURITY_CODE"] != k for r in rows):
                raise ValueError(k)
            a = pd.DataFrame(rows)
            pd.DataFrame(
                {
                    "日期": a.TRADE_DATE.str[:10],
                    "库存": a.ON_WARRANT_NUM,
                    "增减": a.ADDCHANGE,
                }
            ).sort_values("日期").to_csv(path, index=False)
        except Exception as e:
            print(k, str(e)[:80], flush=True)

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one, SYMBOLS))


def industry(folder, day, db=None):
    result = []
    for k in SYMBOLS:
        f = folder / (k + ".csv")
        item = {"symbol": k, "status": "missing"}
        result.append(item)
        if not f.exists():
            continue
        a = pd.read_csv(f).rename(columns={"日期": "day", "库存": "quantity"})
        a = a[a.day <= day].sort_values("day").dropna(subset=["quantity"])
        if a.empty:
            continue
        if a.day.duplicated().any() or (a.quantity < 0).any():
            raise ValueError(f)
        last = a.iloc[-1]
        age = (pd.Timestamp(day) - pd.Timestamp(last.day)).days
        item.update(
            day=last.day,
            quantity=last.quantity,
            observations=len(a),
            age_days=age,
            status="stale" if age > 5 else "zero_check" if last.quantity == 0 else "ok",
        )
        for lag in (5, 20):
            if (
                len(a) > lag
                and a.quantity.iloc[-lag - 1] > 0
                and item["status"] == "ok"
            ):
                item[f"change_{lag}_pct"] = 100 * (
                    last.quantity / a.quantity.iloc[-lag - 1] - 1
                )
    products = pd.DataFrame()
    if db:
        from warehouse import visible

        with sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True) as c:
            rows = [
                x
                for x in visible(c, day)
                if x["dataset"] == "production"
                and x["metric"] in ("output", "output_yoy")
            ]
        if rows:
            products = pd.DataFrame(rows)
    return pd.DataFrame(result), products


def prepare(dest, db, fin, quarter, day, mapping):
    reps = representatives(db, fin, quarter, day)
    dest.mkdir(parents=True, exist_ok=True)
    reps.to_csv(dest / "reps.csv", index=False)
    etfs = list(pd.read_csv(mapping, dtype=str).code) if mapping else []
    receipts(dest / "receipts", day)
    quotes(etfs + list(reps.code), dest / "qweek")
    fallback(dest, etfs, day)


def rows_for_week(dest, day, out):
    files = sorted((dest / "qweek").glob("*.json"))
    rows = [x for f in files for x in json.loads(f.read_text()) if x["day"] <= day]
    if not rows:
        raise ValueError("No weekly observations")
    data = pd.DataFrame(rows)
    data.to_csv(out, index=False)
    reps = pd.read_csv(dest / "reps.csv", dtype=str)
    return reps.merge(data.groupby("code").basis.first().reset_index(), how="left")


def adjusted(code, a, kind):
    a = a.rename(columns={"日期": "day", "收盘": "close", "成交量": "volume"}).copy()
    a.index = pd.to_datetime(a.day)
    a = a.sort_index()
    if not a.index.is_unique or (a.close <= 0).any():
        raise ValueError(code)
    if kind == "total_return":
        a["close"] = ((a.close + a.dividend) / a.close.shift()).fillna(1).cumprod()
    w = (
        a.resample("W-FRI")
        .agg({"close": "last", "volume": "sum", "day": "last"})
        .dropna()
    )
    return [
        dict(code=code, day=str(x.day)[:10], close=x.close, volume=x.volume, basis=kind)
        for x in w.itertuples()
    ]


def fallback(dest, codes, day):
    import akshare as ak
    from feeds import Client, bars

    client = Client(dest / "fund_daily", True)
    for code in codes:
        f = dest / "qweek" / (code + ".json")
        rows = json.loads(f.read_text()) if f.exists() else []
        if rows and rows[0]["basis"] == "qfqweek":
            continue
        try:
            rows = adjusted(code, pd.DataFrame(bars(client, code)), "total_return")
        except Exception:
            try:
                a = ak.fund_etf_hist_em(
                    symbol=code,
                    period="daily",
                    start_date="20170101",
                    end_date=day.replace("-", ""),
                    adjust="qfq",
                )
                rows = adjusted(code, a, "em_qfq")
            except Exception:
                continue
        if rows:
            f.write_text(json.dumps(rows))
