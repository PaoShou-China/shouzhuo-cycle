"""Attach timestamp-compliant supplementary facts without changing screen scores."""

from contextlib import closing
from datetime import date
import sqlite3
from feeds import table
from warehouse import visible
from enrich import MAP, PRODUCT

INDEX = {"养殖业": ("931946", "930707"), "中药Ⅱ": ("930641",)}
BUILDING = {
    "房地产开发",
    "房地产服务",
    "普钢",
    "水泥",
    "玻璃玻纤",
    "装修建材",
    "房屋建设Ⅱ",
    "工程机械",
    "化学原料",
}


def applicable(name, x):
    ds, e, k = x["dataset"], x["entity"], x["metric"]
    if ds == "accounts":
        return e == name and k.endswith("_yoy")
    if ds == "estate":
        return name in BUILDING and k in (
            "starts_yoy",
            "completions_yoy",
            "property_sales_area_yoy",
            "unsold_area_yoy",
        )
    if ds == "hog_month":
        return name == "养殖业"
    if ds == "livestock":
        return name == "养殖业" and k in ("hog", "piglet", "feed", "hog_corn_ratio")
    if ds == "casde":
        return name == "种植业" and k in ("播种面积", "种子用量", "单产")
    if ds == "herb":
        return name == "中药Ⅱ" and e == "亳州·大盘"
    if ds == "csi":
        return e.split()[0] in INDEX.get(name, ()) and k in ("pe_index", "yield_index")
    if ds == "production" and k == "output_yoy":
        return PRODUCT.get(name) == e
    return (
        ds in ("production", "profit", "fixed", "capacity", "ppi")
        and MAP.get(name) == e
        and k
        in (
            "va_yoy",
            "profit_ytd_yoy",
            "fixed_ytd_yoy",
            "utilization",
            "utilization_delta",
            "ppi_yoy",
        )
    )


def link(dbpath, cut, result, out):
    with closing(sqlite3.connect(dbpath.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = [x for x in visible(db, cut) if x["dataset"] not in ("financial", "quotes")]
    facts = []
    lines = [
        "",
        "## 截止当日可见的补充数据",
        "",
        "统计口径和证券行业可能不同。产能利用率、账面存货与市盈率仅供交叉核对。新证据未改变反转判定。",
    ]
    for a in result:
        industry = a["industry"]
        selected = {}
        for x in rows:
            if not applicable(industry, x):
                continue
            key = (
                x["dataset"],
                x["entity"],
                x["metric"],
                x["basis"] if x["dataset"] == "casde" else "",
            )
            age = (date.fromisoformat(cut) - date.fromisoformat(x["period"])).days
            max_age = {
                "csi": 14,
                "livestock": 21,
                "herb": 21,
                "capacity": 155,
                "accounts": 155,
            }.get(x["dataset"], 75)
            if age > max_age:
                continue
            if x["dataset"] == "casde" and (
                x["period"] != max(z["period"] for z in rows if z["dataset"] == "casde")
                or x["status"] != "forecast"
                or "（" + str(int(x["period"][5:7])) + "月预测" not in x["basis"]
            ):
                continue
            selected.setdefault(key, x)
        facts.extend(dict(sector=industry, **x) for x in selected.values())
        if len(result) > 1 and a["status"] != "优先复核":
            continue
        lines += ["", f"### {industry}", ""]
        if not selected:
            lines += ["缺少可匹配的近期记录，需核对产品和行业定义。"]
            continue
        lines += ["|来源口径|指标|所属期或版本|数值|公开或可见时间|", "|---|---|---|---:|---|"]
        for x in selected.values():
            basis = x["basis"] or x["period"]
            lines.append(
                f"|{x['entity']}|{x['name']}|{basis}|{x['value']:g} {x['unit']}|[{x['known_at']}]({x['source']})|"
            )
    if facts:
        table(out / "linked.csv", facts)
    return "\n".join(lines) + "\n"
