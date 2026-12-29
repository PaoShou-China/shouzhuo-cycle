"""Normalise published indicators with explicit units and availability."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from calendar import monthrange
import hashlib, re
from feeds import NBS, CN, clean
from enrich import publication, numeric, links, parse_nbs

KIND = {
    "产能利用率": "capacity",
    "采购经理指数运行情况": "pmi",
    "房地产市场基本情况": "estate",
    "固定资产投资": "fixed",
    "规模以上工业增加值": "production",
    "工业生产者出厂价格": "ppi",
    "规模以上工业企业利润": "profit",
}
PMI1 = [
    "pmi",
    "pmi_production",
    "pmi_orders",
    "pmi_raw_inventory",
    "pmi_employment",
    "pmi_delivery",
]
PMI2 = [
    "pmi_export",
    "pmi_import",
    "pmi_purchase",
    "pmi_input_price",
    "pmi_output_price",
    "pmi_finished_inventory",
    "pmi_backlog",
    "pmi_expectation",
]
ESTATE = {
    "房地产开发投资": "property_investment",
    "房屋施工面积": "building_area",
    "房屋新开工面积": "starts",
    "房屋竣工面积": "completions",
    "新建商品房销售面积": "property_sales_area",
    "新建商品房销售额": "property_sales",
    "商品房待售面积": "unsold_area",
    "房地产开发企业本年到位资金": "developer_funding",
    "二手房交易网签面积": "resale_area",
}


def period(title):
    year = int(re.match(r"(\d{4})年", title)[1])
    m = re.search(r"(\d+)月", title)
    q = re.search(r"([一二三四])季度", title)
    if m:
        mo = int(m[1])
    elif q:
        mo = ("一二三四".index(q[1]) + 1) * 3
    elif "上半年" in title:
        mo = 6
    elif "年全国" in title:
        mo = 12
    else:
        raise ValueError("无法识别统计期 " + title)
    return date(year, mo, monthrange(year, mo)[1]).isoformat()


def parse(doc, url, kind):
    if kind in ("production", "ppi", "profit"):
        return parse_nbs(doc, url, kind)
    title = clean(re.search("<title>(.*?)</title>", doc, re.S)[1])
    end = period(title)
    known = publication(doc)
    if end > known[:10] and kind != "pmi":
        raise ValueError("期末不符")
    # PMI surveys can be published before the last calendar day.
    out = {}

    def add(scope, key, s, unit):
        v = numeric(s)
        if v is None:
            return
        k = scope, key
        if k in out and out[k]["value"] != v:
            raise ValueError("重复表格冲突")
        out[k] = dict(
            period=end, available_cn=known, series=key, industry=scope, value=v, unit=unit, url=url
        )

    for t in re.findall(r"<table\b.*?</table>", doc, re.S | re.I):
        rows = [
            [clean(c) for c in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", tr, re.S | re.I)]
            for tr in re.findall(r"<tr\b.*?</tr>", t, re.S | re.I)
        ]
        if not rows:
            continue
        header = "".join("".join(x) for x in rows[:3])
        if kind == "capacity" and "产能利用率" in header and "百分点" in header:
            for r in rows:
                if len(r) not in (3, 5) or not r[0]:
                    continue
                target = r[0].removeprefix("其中：")
                add(target, "utilization", r[1], "%")
                add(target, "utilization_delta", r[2], "百分点")
        if kind == "fixed" and rows[0] == ["指标", "同比增长（%）"]:
            for r in rows[1:]:
                if len(r) == 2 and r[0]:
                    add(r[0].removeprefix("其中："), "fixed_ytd_yoy", r[1], "%")
        if kind == "estate" and rows[0] == ["指标", "绝对量", "同比增长（%）"]:
            for r in rows[1:]:
                if len(r) != 3:
                    continue
                m = re.fullmatch("(.+)（(万平方米|亿元)）", r[0])
                if not m or m[1] not in ESTATE:
                    continue
                key = ESTATE[m[1]]
                add("全国房地产", key, r[1], m[2])
                add("全国房地产", key + "_yoy", r[2], "%")
        if kind == "pmi":
            if "PMI" in header and "原材料库存" in header and "新订单" in header:
                keys = PMI1
            elif "产成品库存" in header and "在手订单" in header and "主要原材料购进价格" in header:
                keys = PMI2
            else:
                continue
            for r in rows:
                if len(r) != len(keys) + 1 or r[0] != f"{end[:4]}年{int(end[5:7])}月":
                    continue
                for k, x in zip(keys, r[1:]):
                    add("制造业", k, x, "%")
    if not out or (kind == "pmi" and len(out) != 14):
        raise ValueError("表格不完整或字段变化 " + title)
    return list(out.values())


def collect(client, cut, pages):
    urls = [NBS] + [NBS + f"index_{i}.html" for i in range(1, pages)]

    def listing(c, u):
        return links(c.get(u), u)

    jobs = {}
    with ThreadPoolExecutor(3) as pool:
        for batch in pool.map(lambda u: client.attempt(u, listing, u), urls):
            for url, title in batch:
                if not re.match(r"^\d{4}年", title) or url.split("/")[-1][1:9] > cut[:10].replace(
                    "-", ""
                ):
                    continue
                for word, kind in KIND.items():
                    if word in title:
                        jobs[url] = kind

    def one(c, u):
        return parse(c.get(u), u, jobs[u])

    with ThreadPoolExecutor(3) as pool:
        for u, rows in zip(jobs, pool.map(lambda u: client.attempt(u, one, u), jobs)):
            for r in rows:
                if r["available_cn"] <= cut:
                    yield jobs[u], r


def csi_url(code):
    if not re.fullmatch("[A-Z0-9]{6}", code):
        raise ValueError("中证代码应为六位")
    return f"https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/autofile/indicator/{code}indicator.xls"


def csi(c, code):
    try:
        import xlrd
    except ImportError:
        raise ValueError("读取中证 XLS 需安装 xlrd>=2.0.1")
    url = csi_url(code)
    data = c.payload(url)
    if data[:8] != bytes.fromhex("d0cf11e0a1b11ae1"):
        raise ValueError("非预期 XLS")
    sheet = xlrd.open_workbook(file_contents=data).sheet_by_index(0)
    h = sheet.row_values(0)
    if len(h) != 10 or not all(
        x in h[j]
        for j, x in enumerate(
            [
                "日期",
                "指数代码",
                "指数中文全称",
                "指数中文简称",
                "指数英文全称",
                "指数英文简称",
                "市盈率1（总股本）",
                "市盈率2（计算用股本）",
                "股息率1（总股本）",
                "股息率2（计算用股本）",
            ]
        )
    ):
        raise ValueError("中证估值表头变化")
    fetched = datetime.fromtimestamp(
        (c.cache / hashlib.sha256(url.encode()).hexdigest()).stat().st_mtime, CN
    ).strftime("%Y-%m-%d %H:%M")
    seen = set()
    out = []
    for i in range(1, sheet.nrows):
        r = sheet.row_values(i)
        day = datetime.strptime(str(r[0]), "%Y%m%d").date().isoformat()
        if str(r[1]) != code or day in seen or day > fetched[:10]:
            raise ValueError("代码或日期不符")
        seen.add(day)
        for k, x in zip(("pe_total", "pe_index", "yield_total", "yield_index"), r[6:]):
            v = numeric(str(x))
            if v is None:
                continue
            out.append(
                dict(
                    period=day,
                    available_cn=fetched,
                    industry=code + " " + r[2],
                    series=k,
                    value=v,
                    unit="倍" if k.startswith("pe") else "%",
                    url=url,
                )
            )
    if not out:
        raise ValueError("中证估值为空")
    return out
