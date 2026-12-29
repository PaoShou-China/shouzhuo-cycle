"""Preserve the commodity, crop year, forecast vintage and regional market."""

import re
from feeds import clean, MOA, YT
from enrich import links, publication, numeric


def tables(doc):
    for t in re.findall(r"<table\b.*?</table>", doc, re.S | re.I):
        yield [
            [clean(x) for x in re.findall(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", tr, re.S | re.I)]
            for tr in re.findall(r"<tr\b.*?</tr>", t, re.S | re.I)
        ]


def crops(doc, url):
    known = publication(doc)
    out = []
    names = [
        "播种面积",
        "收获面积",
        "单产",
        "产量",
        "进口",
        "消费",
        "食用消费",
        "工业消费",
        "饲用消费",
        "压榨消费",
        "种子用量",
        "损耗及其它",
        "出口",
        "结余变化",
    ]
    for crop in ("玉米", "大豆"):
        marker = "中国" + crop + "供需平衡表"
        if marker not in doc:
            continue
        rows = next(tables(doc.split(marker, 1)[1]), [])
        if not rows or not any("预测" in h for h in rows[0]):
            raise ValueError("缺少预测列")
        header = rows[0][1:]
        if not all(re.match(r"\d{4}/\d{2}", h) for h in header) or len(set(header)) != len(header):
            raise ValueError("年度列异常")
        unit = None
        for cells in rows[1:]:
            if not cells:
                continue
            if len(cells) == 1:
                unit = next(
                    (s for s in ("公斤/公顷", "千公顷", "万吨") if cells[0].startswith(s)), None
                )
                continue
            name = cells[0]
            if name not in names:
                continue
            expected = (
                "千公顷" if name.endswith("面积") else "公斤/公顷" if name == "单产" else "万吨"
            )
            if unit != expected or len(cells) != len(header) + 1:
                raise ValueError("单位或列变化 " + name)
            for basis, x in zip(header, cells[1:]):
                if numeric(x) is None:
                    continue
                status = (
                    "forecast" if "预测" in basis else "estimate" if "估计" in basis else "reported"
                )
                out.append(
                    dict(
                        period=known[:10],
                        available_cn=known,
                        industry=crop,
                        series=name,
                        value=numeric(x),
                        unit=unit,
                        basis=basis,
                        status=status,
                        url=url,
                    )
                )
    if not any(x["series"] == "种子用量" for x in out):
        raise ValueError("无种子用量")
    return out


def herbs(doc, url):
    s = clean(doc)
    pub = re.search(r"时间：(\d{4}-\d\d-\d\d \d\d:\d\d)", doc)
    known = pub[1] if pub else publication(doc)
    m = re.search(r"(\d{4}年\d+月份?第.{1,3}期)亳州中药材价格大盘指数为([\d.]+)点", s)
    if not m:
        raise ValueError("缺少亳州期次")
    rows = next((t for t in tables(doc) if t and t[0] == ["序号", "类别", "本期指数", "幅度"]), [])
    out = []
    for r in rows[1:]:
        if len(r) != 4 or not r[3].endswith("%"):
            raise ValueError("分类指数结构变化")
        if r[1] == "大盘" and numeric(r[2]) != float(m[2]):
            raise ValueError("大盘指数不一致")
        for k, x, u in [("亳州中药材价格指数", r[2], "点"), ("亳州中药材周涨跌幅", r[3][:-1], "%")]:
            if numeric(x) is None:
                raise ValueError("无效分类指数")
            out.append(
                dict(
                    period=known[:10],
                    available_cn=known,
                    industry="亳州·" + r[1],
                    series=k,
                    value=numeric(x),
                    unit=u,
                    basis=m[1],
                    status="regional",
                    url=url,
                )
            )
    if len({r["industry"] for r in out}) != 13 or len(out) != 26:
        raise ValueError("分类数异常")
    return out


def collect(c, cut):
    def get(c, u):
        return c.get(u)

    reports = {}
    for u, t in links(c.attempt(MOA, get, MOA) or "", MOA):
        if "CASDE" in t and u.startswith(MOA):
            reports.setdefault(t, []).append(u)
    for title, urls in reports.items():
        errors = []
        for u in sorted(urls):
            try:
                rows = crops(c.get(u), u)
            except (OSError, ValueError, IndexError) as exc:
                errors.append(str(exc))
                continue
            for x in rows:
                if x["available_cn"] <= cut:
                    yield "casde", x
            break
        else:
            c.errors.append(dict(task=title, error=str(errors)))
    doc = c.attempt(YT, get, YT) or ""
    pages = dict.fromkeys(
        re.findall(r'href="(/cybg/\w+\.html)"[^>]*>\d+年\d+月第[^<]*亳州中药材', doc)
    )
    if not pages:
        c.errors.append(dict(task="亳州", error="未发现周报"))
    if not reports:
        c.errors.append(dict(task="CASDE", error="未发现供需表"))
    for url in pages:
        u = YT.rstrip("/") + url
        for x in c.attempt(u, lambda c: herbs(c.get(u), u)):
            if x["available_cn"] <= cut:
                yield "herb", x
