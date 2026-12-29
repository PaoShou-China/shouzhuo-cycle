"""Independent research snapshots. Never inject into a historical score."""

import argparse, re, importlib
from datetime import date, datetime
from pathlib import Path
from urllib.request import urlopen
from feeds import CN, dump, table

EVENTS = {
    "项目": "投产|扩产|扩建|新建|产能|投资建设|试生产",
    "运行": "开工率|停工|复工|停产|复产|检修|减产",
    "退出": "重整|清算|破产|退市|注销|关停",
}


def curve(raw, day):
    lines = raw.decode("utf-8-sig").splitlines()
    if day.isoformat() not in lines[0] or "今结算" not in lines[1]:
        raise ValueError("郑商所日期或列不符")
    out = []
    for line in lines[2:]:
        row = dict(
            zip(
                lines[1].replace(" ", "").split("|"),
                line.replace(",", "").replace(" ", "").split("|"),
            )
        )
        m = re.fullmatch(r"([A-Z]+)(\d)(0[1-9]|1[012])", row.get("合约代码", ""))
        if not m:
            continue
        sym, y, month = m.groups()
        year = day.year + (int(y) - day.year) % 10
        if not 0 <= (year - day.year) * 12 + int(month) - day.month <= 60:
            raise ValueError("合约年月异常")
        out.append(
            dict(
                day=day.isoformat(),
                symbol=sym,
                contract=m[0],
                delivery=f"{year}-{month}",
                settle=float(row["今结算"]),
                volume=int(row["成交量(手)"]),
            )
        )
    return sorted(out, key=lambda r: (r["symbol"], r["delivery"]))


def process(key, rows):
    if key == "history":
        rows.sort(key=lambda r: (r["symbol"], r["start_date"]))
        for i, r in enumerate(rows):
            nxt = rows[i + 1] if i + 1 < len(rows) else None
            end = nxt["start_date"] if nxt and nxt["symbol"] == r["symbol"] else None
            if end and end <= r["start_date"]:
                raise ValueError("归属记录冲突")
            r["next_classification_date"] = end
    for r in rows:
        if key == "basis":
            for term in ["near", "dominant"]:
                p = float(r[term + "_contract_price"])
                s = float(r["spot_price"])
                r["spot_minus_" + term] = round(s - p, 6) if p > 0 and s > 0 else None
        if key == "capacity":
            t = str(r["周期"])
            r["频率"] = (
                "季"
                if "季度" in t
                else (
                    "月" if "月" in t else "年" if re.fullmatch(r"\d{4}", t) else "待核"
                )
            )
            for k in ["生猪出栏", "生猪存栏", "猪肉产量", "能繁母猪存栏"]:
                if str(r[k]) in ("0", "0.0"):
                    r[k] = None
        if key in ("risk", "news", "allnews", "company"):
            r["待核线索"] = "|".join(
                k for k, v in EVENTS.items() if re.search(v, r["公告标题"])
            )
    return rows


def specs(day, start, symbol, commodity, quarter, market, level):
    d = day.strftime("%Y%m%d")
    return {
        "valuation": ("index_analysis_daily_sw", level, start.strftime("%Y%m%d"), d),
        "history": ("stock_industry_clf_hist_sw",),
        "sh": ("stock_info_sh_delist",),
        "sz": ("stock_info_sz_delist",),
        "capacity": ("futures_hog_supply", "生猪产能"),
        "hog": ("futures_hog_core",),
        "corn": ("futures_hog_cost", "玉米"),
        "meal": ("futures_hog_cost", "豆粕"),
        "piglet": ("futures_hog_cost", "仔猪价格"),
        "sow": ("futures_hog_cost", "二元母猪价格"),
        "inventory": ("futures_inventory_em", commodity),
        "basis": ("futures_spot_price", d),
        "daily": ("futures_daily", d, d, market),
        "czce": ("CZCE", d),
        "hold": ("stock_institute_hold", quarter),
        "reports": ("stock_research_report_em", symbol),
        "company": (
            "stock_individual_notice_report",
            symbol,
            "全部",
            start.strftime("%Y%m%d"),
            d,
        ),
        "fund": ("stock_report_fund_hold", "基金持仓", d),
        "social": ("stock_report_fund_hold", "社保持仓", d),
        "risk": ("stock_notice_report", "风险提示", d),
        "news": ("stock_notice_report", "重大事项", d),
        "allnews": ("stock_notice_report", "全部", d),
    }


def fetch(key, spec, day):
    if key == "czce":
        d = spec[1]
        url = f"https://www.czce.com.cn/cn/DFSStaticFiles/Future/{d[:4]}/{d}/FutureDataDaily.txt"
        with urlopen(url, timeout=25) as response:
            return curve(response.read(), day)
    frame = getattr(importlib.import_module("akshare"), spec[0])(*spec[1:])
    if key == "valuation" and not {"市盈率", "市净率", "发布日期"} <= set(
        frame.columns
    ):
        raise ValueError("估值字段异常")
    return process(key, frame.to_dict("records"))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--day", type=date.fromisoformat, required=True)
    p.add_argument("--start", type=date.fromisoformat)
    p.add_argument("--symbol", default="002714")
    p.add_argument("--commodity", default="V")
    p.add_argument("--market", default="DCE")
    p.add_argument("--level", choices=["一级行业", "二级行业"], default="一级行业")
    p.add_argument("--quarter", help="如 20263，hold 必填")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "keys",
        nargs="+",
        choices=list(specs(date.today(), date.today(), "", "", "", "", "")),
    )
    a = p.parse_args()
    if (a.start or a.day) > a.day or (
        "hold" in a.keys and not re.fullmatch(r"\d{4}[1-4]", a.quarter or "")
    ):
        p.error("检查开始日期或季度")
    jobs = specs(
        a.day, a.start or a.day, a.symbol, a.commodity, a.quarter, a.market, a.level
    )
    a.out.mkdir(parents=True, exist_ok=False)
    log = {}
    for key in dict.fromkeys(a.keys):
        entry = log[key] = dict(request=jobs[key])
        try:
            rows = fetch(key, jobs[key], a.day)
            table(a.out / (key + ".csv"), rows)
            entry["rows"] = len(rows)
        except Exception as e:
            entry["error"] = str(e)[:300]
        entry["retrieved"] = datetime.now(CN).isoformat()
        dump(a.out / "manifest.json", log)
        print(key, entry, flush=True)
    return int(any("error" in v for v in log.values()))


if __name__ == "__main__":
    raise SystemExit(main())
