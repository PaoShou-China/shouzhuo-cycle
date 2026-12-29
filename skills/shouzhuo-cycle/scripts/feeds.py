"""Public data adapters and durable, source-labelled snapshots. Python 3.10+."""

import csv
import json
import re
import html
import gzip
import hashlib
import time
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urljoin
from urllib.request import urlopen

CN = timezone(timedelta(hours=8))
HOME = Path(__file__).resolve().parents[1]
EM = "https://datacenter-web.eastmoney.com/api/data/v1/get"
SINA = "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/CN_MarketData.getKLineData"
MOA = "https://scs.moa.gov.cn/jcyj/"
YT = "https://www.yt1998.com/"
NBS = "https://www.stats.gov.cn/sj/zxfbhjd/"


def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf8"
    )
    tmp.replace(path)


def table(path, rows, cols=None):
    if not rows and not cols:
        raise ValueError("no data " + str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    with tmp.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, lineterminator="\n", fieldnames=cols or list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    tmp.replace(path)


def read(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


class Client:
    def __init__(self, root, refresh=False):
        self.root = root
        self.cache = root / "raw"
        self.cache.mkdir(parents=True, exist_ok=True)
        self.refresh = refresh
        self.log = []
        self.errors = []

    def payload(self, url):
        dest = self.cache / hashlib.sha256(url.encode()).hexdigest()
        if dest.exists() and not self.refresh:
            content = dest.read_bytes()
        else:
            for attempt in range(2):
                try:
                    time.sleep(0.25 + attempt)
                    with urlopen(url, timeout=22) as f:
                        content = f.read(16000001)
                    if (
                        not content
                        or len(content) > 16000000
                        or b"Please enable JavaScript" in content
                    ):
                        raise ValueError("empty/oversize/interactive page")
                    if content[:2] == b"\x1f\x8b":
                        content = gzip.decompress(content)
                    dest.write_bytes(content)
                    break
                except (OSError, ValueError):
                    if attempt:
                        raise
        self.log.append(
            dict(
                url=url,
                sha256=hashlib.sha256(content).hexdigest(),
                fetched=datetime.fromtimestamp(dest.stat().st_mtime, CN).isoformat(),
            )
        )
        return content

    def get(self, url):
        return self.payload(url).decode("utf-8-sig")

    def attempt(self, label, fn, *args):
        try:
            return fn(self, *args)
        except Exception as exc:
            self.errors.append(dict(task=label, error=str(exc)))
            return []

    def save(self):
        dump(self.root / "manifest.json", dict(sources=self.log, errors=self.errors))


def report(client, name, expr, sort=""):
    def page(i):
        url = (
            f"{EM}?reportName={name}&columns=ALL&pageSize=500&pageNumber={i}&filter={quote(expr,safe='')}"
            + sort
        )
        a = json.loads(client.get(url))
        if not a.get("result"):
            raise ValueError(str(a)[:200])
        return a["result"]

    first = page(1)
    if not 1 <= int(first["pages"]) <= 80:
        raise ValueError("unexpected page count")
    rows = first["data"][:]
    with ThreadPoolExecutor(3) as pool:
        for p in pool.map(page, range(2, int(first["pages"]) + 1)):
            if p["count"] != first["count"] or p["pages"] != first["pages"]:
                raise ValueError("pagination changed")
            rows.extend(p["data"])
    if len(rows) != int(first["count"]):
        raise ValueError("pagination incomplete")
    return rows


def ttm(panel, quarter, key):
    y = int(quarter[:4])
    terms = (
        [(quarter, 1)]
        if quarter.endswith("12-31")
        else [(quarter, 1), (f"{y-1}-12-31", 1), (str(y - 1) + quarter[4:], -1)]
    )
    if any(panel.get(q, {}).get(key) is None for q, _ in terms):
        return None
    return sum(panel[q][key] * k for q, k in terms)


def census(client, quarter, cut):
    """Current cross-section only. Never silently use today's constituents in past trading."""
    from collections import defaultdict

    date.fromisoformat(quarter)
    if quarter[4:] not in ("-03-31", "-06-30", "-09-30", "-12-31"):
        raise ValueError(quarter)
    year = int(quarter[:4])
    dates = (
        [quarter]
        if quarter.endswith("12-31")
        else [quarter, f"{year-1}-12-31", str(year - 1) + quarter[4:]]
    )
    firms = defaultdict(dict)
    counts = {}
    for q in dates:
        rows = report(
            client,
            "RPT_LICO_FN_CPD",
            f"(REPORTDATE='{q}')",
            "&sortColumns=SECURITY_CODE&sortTypes=1",
        )
        ids = set()
        for r in rows:
            code = r["SECUCODE"]
            if code in ids or r["REPORTDATE"][:10] != q:
                raise ValueError("duplicated record or wrong date " + code)
            ids.add(code)
            if not code.endswith((".SH", ".SZ", ".BJ")) or r["SECURITY_TYPE"] != "A股":
                continue
            if (
                not r.get("NOTICE_DATE")
                or max(r["NOTICE_DATE"], r.get("UPDATE_DATE") or "")[:10] > cut
            ):
                continue
            firms[code][q] = r
        counts[q] = len(ids)
    result = []
    groups = defaultdict(list)
    for code, p in sorted(firms.items()):
        if quarter not in p:
            continue
        r = p[quarter]
        industry = r.get("PUBLISHNAME") or "未分类"
        a = dict(
            industry=industry,
            code=code,
            name=r["SECURITY_NAME_ABBR"],
            quarter=quarter,
            latest_available=max(
                max(i["NOTICE_DATE"], i.get("UPDATE_DATE") or "")[:10] for i in p.values()
            ),
            profit_ttm=ttm(p, quarter, "PARENT_NETPROFIT"),
            sales_ttm=ttm(p, quarter, "TOTAL_OPERATE_INCOME"),
            bps=r.get("BPS"),
            roe_ytd=r.get("WEIGHTAVG_ROE"),
        )
        result.append(a)
        groups[industry].append(a)
    summaries = []
    for industry, g in sorted(groups.items()):
        profits = [x["profit_ttm"] for x in g if x["profit_ttm"] is not None]
        pair = [x for x in g if x["profit_ttm"] is not None and x["sales_ttm"] is not None]
        sales = sum(x["sales_ttm"] for x in pair)
        summaries.append(
            dict(
                industry=industry,
                quarter=quarter,
                companies=len(g),
                valid=len(profits),
                losses=sum(v < 0 for v in profits),
                loss_pct=(
                    round(100 * sum(v < 0 for v in profits) / len(profits), 3) if profits else None
                ),
                parent_margin_pct=(
                    round(100 * sum(x["profit_ttm"] for x in pair) / sales, 3)
                    if sales > 0
                    else None
                ),
            )
        )
    table(client.root / f"companies-{quarter}.csv", result)
    table(client.root / f"sectors-{quarter}.csv", summaries)
    return dict(
        records=counts,
        companies=len(result),
        groups=len(summaries),
        valid=sum(i["valid"] for i in summaries),
    )


def bars(client, code):
    if not re.fullmatch("[015][0-9]{5}", code):
        raise ValueError("只接入六位沪深 ETF 代码")
    ticker = ("sh" if code.startswith("5") else "sz") + code
    url = f"{SINA}?symbol={ticker}&scale=240&ma=no&datalen=5000"
    rows = json.loads(client.get(url))
    src = f"https://fund.eastmoney.com/pingzhongdata/{code}.js"
    js = client.get(src)
    nav = json.loads(re.search(r"Data_netWorthTrend\s*=\s*(\[.*?\]);", js, re.S)[1])
    if not rows or not nav or not re.search(r'fS_code\s*=\s*["\x27]' + code, js):
        raise ValueError("基金代码不符或行情为空")
    exdates = {
        datetime.fromtimestamp(x["x"] / 1000, CN).date().isoformat()
        for x in nav
        if x.get("unitMoney")
        and rows[0]["day"]
        <= datetime.fromtimestamp(x["x"] / 1000, CN).date().isoformat()
        <= rows[-1]["day"]
    }
    events = {}
    if exdates:
        docs = client.get(f"https://fundf10.eastmoney.com/fhsp_{code}.html")
        for tr in re.findall(r"<tr.*?</tr>", docs, re.S | re.I):
            cells = [clean(v) for v in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S | re.I)]
            if len(cells) < 5 or cells[2] not in exdates:
                continue
            amounts = re.fullmatch(r"每([0-9.]+)份派现金([0-9.]+)元", cells[3])
            if not amounts:
                raise ValueError(f"{code} 拆分或分红格式待复核")
            events[cells[2]] = round(float(amounts[2]) / float(amounts[1]), 7)
        if set(events) != exdates:
            raise ValueError(code + " 历史分红/拆分需复核")
    out = []
    for x in rows:
        day = date.fromisoformat(x["day"]).isoformat()
        if out and day <= out[-1]["day"]:
            raise ValueError("行情日期冲突")
        close = float(x["close"])
        if not math.isfinite(close) or close <= 0:
            raise ValueError("收盘价异常")
        out.append(
            dict(
                code=code,
                day=day,
                close=close,
                volume=int(x["volume"]),
                dividend=events.pop(day, 0),
            )
        )
    if not out or any(out[0]["day"] <= d <= out[-1]["day"] for d in events):
        raise ValueError("缺失除息日")
    nav_end = datetime.fromtimestamp(nav[-1]["x"] / 1000, CN).date().isoformat()
    if nav_end < out[-1]["day"]:
        out = [r for r in out if r["day"] <= nav_end]
    if not out:
        raise ValueError(code + " 无净值交集")
    return out


def statements(client, code):
    tables = {}
    fields = {
        "INCOME": ["PARENT_NETPROFIT", "TOTAL_OPERATE_INCOME", "OPERATE_COST", "FINANCE_EXPENSE"],
        "CASHFLOW": ["NETCASH_OPERATE", "CONSTRUCT_LONG_ASSET"],
        "BALANCE": [
            "TOTAL_ASSETS",
            "TOTAL_LIABILITIES",
            "TOTAL_EQUITY",
            "INVENTORY",
            "FIXED_ASSET",
            "MONETARYFUNDS",
            "SHORT_LOAN",
        ],
    }
    for group, keys in fields.items():
        rows = report(client, "RPT_DMSK_FN_" + group, f'(SECURITY_CODE="{code}")')
        panel = {}
        for r in rows:
            if r["SECURITY_CODE"] != code:
                raise ValueError("wrong code")
            q = r["REPORT_DATE"][:10]
            if not r.get("NOTICE_DATE"):
                continue
            if q in panel:
                raise ValueError("报告期重复，需核实合并口径")
            panel[q] = {
                **{k: r.get(k) for k in keys},
                "notice": max(r["NOTICE_DATE"], r.get("UPDATE_DATE") or "")[:10],
                "name": r["SECURITY_NAME_ABBR"],
            }
        tables[group] = panel
    out = []
    for q in sorted(set.intersection(*(set(t) for t in tables.values()))):
        r = dict(code=code, name=tables["INCOME"][q]["name"], quarter=q)
        terms = (
            [q]
            if q.endswith("12-31")
            else [q, str(int(q[:4]) - 1) + "-12-31", str(int(q[:4]) - 1) + q[4:]]
        )
        r["known_after"] = max(
            p[t]["notice"]
            for g, p in tables.items()
            for t in ([q] if g == "BALANCE" else terms)
            if t in p
        )
        for g, keys in fields.items():
            for k in keys:
                if g == "BALANCE":
                    r[k] = tables[g][q][k]
                else:
                    r[k + "_TTM"] = ttm(tables[g], q, k)
        out.append(r)
    if not out:
        raise ValueError("财报交集为空")
    return out


def download_market(client, universe, cut, mode):
    jobs = []
    for code, item in universe.items():
        if mode != "financials":
            jobs.append((bars, code))
        if mode != "market":
            jobs.extend((statements, s) for s in item["stocks"])

    def run(job):
        fn, code = job
        return fn.__name__, client.attempt(code, fn, code)

    result = {"bars": [], "statements": []}
    with ThreadPoolExecutor(3) as pool:
        for task, rows in pool.map(run, dict.fromkeys(jobs)):
            result[task].extend(r for r in rows if r.get("day", r.get("known_after")) <= cut)
    for name, rows in result.items():
        if rows:
            table(client.root / (name + ".csv"), rows)
        if name == "bars" and rows:
            for code in universe:
                ds = [r["day"] for r in rows if r["code"] == code]
                if not ds or (date.fromisoformat(cut) - date.fromisoformat(max(ds))).days > 12:
                    client.errors.append(dict(task=code, error="缺少近期行情"))
    return {k: len(v) for k, v in result.items()}


def clean(s):
    return re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]+>", "", s)))


def industry_page(client, kind, url):
    s = client.get(url)
    plain = clean(s)
    found = re.search('name="PubDate" content="([^"]+)"', s) or re.search(
        r"时间：(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)", s
    )
    stamp = found[1].replace("/", "-")[:16] if found else ""
    datetime.strptime(stamp, "%Y-%m-%d %H:%M")

    def make(key, value, unit, basis):
        return dict(
            sector=kind,
            available_cn=stamp,
            indicator=key,
            value=float(value),
            unit=unit,
            basis=basis,
            url=url,
        )

    if kind == "生猪养殖":
        match = re.search(r"能繁母猪存栏(\d+(?:\.\d+)?)万头", plain)
        if not match:
            raise ValueError("无能繁母猪存栏")
        title = clean(re.search(r"<title>(.*?)</title>", s, re.S)[1])
        result = [make("能繁母猪", match[1], "万头", title)]
        for name, unit in [
            ("全国生猪出栏", "万头"),
            ("猪肉产量", "万吨"),
            ("全国生猪存栏", "万头"),
        ]:
            m = re.search(name + r"(\d+(?:\.\d+)?)" + unit, plain)
            if m:
                result.append(make(name, m[1], unit, title))
        return result
    if kind == "粮食种子":
        if "中国玉米供需平衡表" not in plain:
            raise ValueError("缺少玉米平衡表")
        raw = s.split("中国玉米供需平衡表", 1)[-1]
        rows = [
            [clean(x) for x in re.findall(r"<td\b[^>]*>(.*?)</td>", tr, re.S | re.I)]
            for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", raw, re.S | re.I)
        ]
        header = next(r for r in rows if any("预测" in x or "估计" in x for x in r))
        seed = next(r for r in rows if r and r[0] == "种子用量")
        if len(header) != len(seed) or "万吨" not in "".join("".join(r) for r in rows[:12]):
            raise ValueError("玉米表头或单位发生变化")
        return [make("玉米种子用量", v, "万吨", k) for k, v in zip(header[1:], seed[1:]) if k and v]
    m = re.search(r"(\d{4}年\d+月份?第.{1,3}期)亳州中药材价格大盘指数为([\d.]+)点", plain)
    if not m:
        raise ValueError("无本期亳州大盘指数")
    return [make("亳州中药材价格大盘指数", m[2], "点", m[1])]


def industries(client, cut):
    # Fixed anchors ensure an older reproducible observation when the index rolls forward.
    links = {
        "生猪养殖": ["https://www.stats.gov.cn/sj/zxfbhjd/202610/t20261019_1965646.html"],
        "粮食种子": [MOA + "202612/t20261210_6490149.htm"],
        "中药材": [YT + "cybg/7zE0NF4j.html", YT + "cybg/kEedhFzq.html"],
    }

    def discover(c, kind):
        if kind == "生猪养殖":
            pages = [
                NBS + f
                for f in ("", "index_1.html", "index_2.html", "index_3.html", "index_4.html")
            ]
            for page in pages:
                doc = c.get(page)
                links[kind].extend(
                    urljoin(page, p)
                    for p in re.findall(
                        r"""href="(\./\d+/t\d+_\d+\.html)"[^>]*title=['"][^'"]*(?:农业经济|农业生产形势|农业生产稳)""",
                        doc,
                    )
                )
        elif kind == "粮食种子":
            doc = c.get(MOA)
            links[kind].extend(
                urljoin(MOA, p)
                for p in re.findall(
                    r"""href="(\./\d+/t\d+_\d+\.htm)"[^>]*title=['"][^'"]*CASDE""", doc
                )
            )
        else:
            links[kind].extend(
                urljoin(YT, p)
                for p in re.findall(
                    r'href="(/cybg/\w+\.html)"[^>]*>\d+年\d+月第[^<]*亳州中药材', c.get(YT)
                )
            )

    def collect_kind(kind):
        client.attempt(kind + "目录", discover, kind)
        results = {}
        for url in dict.fromkeys(links[kind]):
            records = client.attempt(url, industry_page, kind, url)
            for r in records:
                if r["available_cn"][:10] <= cut:
                    key = (kind, r["available_cn"][:10], r["indicator"], r["basis"])
                    if key in results and results[key]["value"] != r["value"]:
                        raise ValueError(f"conflicting values {key}")
                    if key not in results or r["available_cn"] < results[key]["available_cn"]:
                        results[key] = r
        if not results:
            client.errors.append(dict(task=kind, error="未取得可用期间"))
        return list(results.values())

    with ThreadPoolExecutor(3) as pool:
        observations = [r for rows in pool.map(collect_kind, links) for r in rows]
    if observations:
        table(client.root / "industry.csv", sorted(observations, key=lambda x: x["available_cn"]))
    return len(observations)
