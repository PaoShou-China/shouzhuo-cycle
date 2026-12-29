"""Optional authorised Shenwan valuation and membership downloads."""

import argparse, json, os, re, math
from datetime import date, datetime
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler
from feeds import CN, table, dump
from replay import Evidence


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def query(api, params, fields):
    token = os.environ.get("TUSHARE_TOKEN", "").strip()
    if not token:
        raise ValueError("尚未设置本地 TUSHARE_TOKEN，未请求付费数据")
    payload = json.dumps(
        dict(api_name=api, params=params, fields=",".join(fields), token=token)
    ).encode()
    req = Request(
        "https://api.tushare.pro", data=payload, headers={"Content-Type": "application/json"}
    )
    with build_opener(NoRedirect()).open(req, timeout=30) as r:
        doc = json.load(r)
    if doc.get("code") != 0:
        raise ValueError(f"{api} 请求失败，检查账户权限及频率。返回码 {doc.get('code')}")
    data = doc["data"]
    if set(data["fields"]) != set(fields):
        raise ValueError("供应商字段变化")
    return [dict(zip(data["fields"], x, strict=True)) for x in data["items"]]


def parse_date(s):
    return datetime.strptime(s, "%Y%m%d").date().isoformat()


def valuations(code, start, end):
    if not re.fullmatch(r"\d{6}\.SI", code) or start > end:
        raise ValueError("需要申万指数代码和正确日期")
    rows = {}
    for year in range(start.year, end.year + 1):
        first = max(start, date(year, 1, 1))
        last = min(end, date(year, 12, 31))
        params = dict(
            ts_code=code, start_date=first.strftime("%Y%m%d"), end_date=last.strftime("%Y%m%d")
        )
        batch = query(
            "sw_daily",
            params,
            ["ts_code", "trade_date", "name", "close", "pe", "pb", "amount", "total_mv"],
        )
        for r in batch:
            day = parse_date(r["trade_date"])
            if (
                r["ts_code"] != code
                or day in rows
                or not first.isoformat() <= day <= last.isoformat()
            ):
                raise ValueError("代码日期不符或重复")
            if not math.isfinite(float(r["close"])) or float(r["close"]) <= 0:
                raise ValueError("指数收盘价异常")
            rows[day] = r
    if not rows:
        raise ValueError("没有获取到估值日线")
    return [rows[d] for d in sorted(rows)]


def monthly(rows, proxy, end):
    if not re.fullmatch("[015][0-9]{5}", proxy):
        raise ValueError("明确指定研究用 ETF 代理代码")
    by = {}
    for r in rows:
        d = parse_date(r["trade_date"])
        if d[:7] >= end.isoformat()[:7]:
            continue
        if d[:7] not in by or d > by[d[:7]][0]:
            by[d[:7]] = (d, r)
    out = []
    for d, r in sorted(by.values()):
        if r["pb"] is None or not math.isfinite(float(r["pb"])) or float(r["pb"]) <= 0:
            continue
        out.append(
            dict(
                code=proxy,
                period=d,
                known_at=d + " 23:59",
                field="pb",
                value=float(r["pb"]),
                source="Tushare/sw_daily/" + r["ts_code"] + "/close_proxy",
            )
        )
    if not out:
        raise ValueError("没有已结束月份的有效 PB")
    Evidence(out)
    return out


def membership(code, level):
    out = []
    fields = ["l1_code", "l2_code", "l3_code", "ts_code", "in_date", "out_date", "is_new"]
    for flag in ("Y", "N"):
        key = level + "_code"
        rows = query("index_member_all", {key: code, "is_new": flag}, fields)
        if len(rows) >= 2000:
            raise ValueError("成分可能截断，须按更细行业拆分")
        for r in rows:
            if r[key] != code or r["is_new"] != flag or not r["in_date"]:
                raise ValueError("成分范围不符")
            if r["out_date"] and parse_date(r["out_date"]) < parse_date(r["in_date"]):
                raise ValueError("进出日期冲突")
            parse_date(r["in_date"])
            out.append(r)
    if not out:
        raise ValueError("无可用成分区间")
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("code")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--start", type=date.fromisoformat, required=True)
    p.add_argument("--end", type=date.fromisoformat, default=datetime.now(CN).date())
    p.add_argument("--members", choices=["l1", "l2", "l3"])
    p.add_argument("--proxy", help="明确选择将指数 PB 作为某 ETF 的研究代理，不自动参与交易")
    args = p.parse_args()
    if args.out.exists() and any(args.out.iterdir()):
        p.error("请使用空目录")
    try:
        rows = valuations(args.code, args.start, args.end)
        members = membership(args.code, args.members) if args.members else []
        pb = monthly(rows, args.proxy, args.end) if args.proxy else []
    except (OSError, ValueError, KeyError) as exc:
        p.error(str(exc))
    table(args.out / "sw_daily.csv", rows)
    if members:
        table(args.out / "members.csv", members)
    if pb:
        table(args.out / "pb_proxy.csv", pb)
    dump(
        args.out / "coverage.json",
        dict(
            code=args.code,
            first=rows[0]["trade_date"],
            last=rows[-1]["trade_date"],
            days=len(rows),
            pb_months=len(pb),
            members=len(members),
            proxy=args.proxy,
            downloaded=datetime.now(CN).isoformat(),
            caveat="成分为供应商返回的全区间，须按研究日过滤。代理 PB 以交易日末作为假定可用时间，需独立核对完整性和历史版本。",
        ),
    )


if __name__ == "__main__":
    main()
