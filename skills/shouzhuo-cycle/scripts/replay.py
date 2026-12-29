"""Point-in-time monthly simulations on unadjusted ETF bars."""

from collections import defaultdict
from datetime import date, datetime, timedelta
import math
from statistics import mean, median
from score import evaluate, RULES

FIELDS = {k for _, rules in RULES.values() for k, _, _ in rules}
EXTRA = {
    "risk_clear",
    "history_ok",
    "exit_now",
    "product_rank",
    "product_dd",
    "inventory_hot",
    "capacity_rising",
    "thesis_broken",
}
RAW = {
    "roe",
    "margin",
    "fund_share",
    "turnover_share",
    "capacity",
    "demand",
    "supply",
    "inventory",
    "capex",
    "reports",
    "product",
}


def pct(v, base):
    return 100 * (v / base - 1)


def rank(seq):
    if len(seq)<121:
        raise ValueError("need current value and prior 120 months")
    v=seq[-121:-1]
    return 100 * (sum(x<seq[-1] for x in v)+.5*v.count(seq[-1]))/120


def month(s):
    return int(s[:4]) * 12 + int(s[5:7]) - 1


class Evidence:
    """CSV rows have code, period (end date), known_at, field, value, source."""

    def __init__(self, rows):
        self.data = defaultdict(list)
        seen = {}
        for row in rows:
            code, period, field = row["code"], row["period"], row["field"]
            date.fromisoformat(period)
            ts = datetime.strptime(row["known_at"], "%Y-%m-%d %H:%M").strftime("%Y-%m-%d %H:%M")
            val = float(row["value"])
            if (
                not math.isfinite(val)
                or ts[:10] < period
                or not row["source"].strip()
                or field not in FIELDS | EXTRA | RAW
            ):
                raise ValueError(f"invalid evidence {row}")
            if (
                field.endswith("_rank")
                or field in ("loss_pct", "drawdown_pct", "position52_pct", "product_dd")
            ) and not 0 <= val <= 100:
                raise ValueError(field)
            if field == "crisis" and val not in (0, 1):
                raise ValueError(field)
            if field in EXTRA - {"product_rank", "product_dd"} and val not in (0, 1):
                raise ValueError(field)
            key = code, period, ts, field
            if key in seen and seen[key] != val:
                raise ValueError("conflicting evidence")
            seen[key] = val
            self.data[code].append((ts, period, field, val))
        for series in self.data.values():
            series.sort()

    def snapshot(self, code, day):
        by = defaultdict(dict)
        for ts, period, k, v in self.data[code]:
            if ts > day + " 15:00":
                break
            by[k][period] = v
        m = {}
        for k, obs in by.items():
            last = max(obs)
            ttl = (
                135
                if k in ("capex_yoy", "margin_rank", "loss_pct", "roe_rank", "fund_rank")
                else 45
            )
            if (date.fromisoformat(day) - date.fromisoformat(last)).days <= ttl:
                m[k] = obs[last]

        def seq(k, n):
            vals = {month(t): x for t, x in sorted(by[k].items())}
            if not vals or month(day) - max(vals) > 1:
                return []
            keys = range(max(vals) - n + 1, max(vals) + 1)
            return [vals[i] for i in keys] if all(i in vals for i in keys) else []

        for k, n, out in [
            ("roe", 120, "roe_rank"),
            ("margin", 120, "margin_rank"),
            ("fund_share", 120, "fund_rank"),
            ("turnover_share", 120, "turnover_rank"),
            ("pb", 120, "pb_rank"),
            ("product", 120, "product_rank"),
        ]:
            a = seq(k, n+1)
            if a:
                m.setdefault(out, rank(a))
                if k == "pb" and min(a) > 0:
                    m.setdefault("upside_pct", pct(median(a[:-1]), a[-1]))
        for k in ["capacity", "inventory", "capex", "demand", "supply", "reports"]:
            a = seq(k, 13)
            if a and a[0] > 0:
                m.setdefault(k + "_yoy", pct(a[-1], a[0]))
        if (
            "demand_yoy" in m
            and "supply_yoy" in m
            and month(max(by["demand"])) == month(max(by["supply"]))
        ):
            m.setdefault("demand_minus_supply", m["demand_yoy"] - m["supply_yoy"])
        a = seq("capacity", 13)
        if a:
            n = 0
            for i in range(1, len(a)):
                if a[-i] >= a[-i - 1]:
                    break
                n += 1
            m.setdefault("decline_months", n)
            m.setdefault("capacity_rising", int(all(a[-i] > a[-i - 1] for i in (1, 2, 3))))
        a = seq("inventory", 15)
        if a and min(a) > 0:
            m.setdefault("inventory_hot", int(all(pct(a[-i], a[-i - 12]) > 15 for i in (1, 2, 3))))
        a = seq("product", 12)
        if a and min(a) > 0:
            m.setdefault("product_dd", -pct(a[-1], max(a)))
        return m


def load_bars(rows):
    by = defaultdict(dict)
    for r in rows:
        c, t = r["code"], r["day"]
        date.fromisoformat(t)
        price, vol, div = [float(r[k]) for k in ("close", "volume", "dividend")]
        if (
            not all(math.isfinite(x) for x in (price, vol, div))
            or price <= 0
            or min(vol, div) < 0
            or t in by[c]
        ):
            raise ValueError("invalid or duplicate bar " + c + " " + t)
        by[c][t] = (price, vol, div)
    return by


def features(by):
    # Trailing total-return series; no use of later distributions.
    history = {}
    for code, bars in by.items():
        series = {}
        weeks = {}
        months = {}
        quarters = {}
        total = 1
        prev = None
        for t, (p, _, div) in sorted(bars.items()):
            if prev is not None:
                total *= (p + div) / prev
            prev = p
            series[t] = total
            weeks[date.fromisoformat(t).isocalendar()[:2]] = (t, total)
            months[month(t)] = (t, total)
            quarters[month(t) // 3] = (t, total)
        history[code] = (series, weeks, months, quarters)
    return history


def technical(history, code, day, benchmark):
    series, weeks, months, quarters = history[code]
    today = date.fromisoformat(day)
    # Never take a partial current week or quarter as a finished observation.
    monday = today - timedelta(days=today.weekday())
    w = [
        x
        for t, x in weeks.values()
        if t <= day and (t < monday.isoformat() or today.weekday() >= 4)
    ]
    m = [x for t, x in months.values() if t <= day]
    q = [x for t, x in quarters.values() if t <= day and month(t) % 3 == 2]
    r = {}
    if len(w) >= 65:
        a = w[-52:]
        lo, hi = min(a), max(a)
        if hi > lo:
            r.update(
                range52_pct=pct(hi, lo),
                slope13_pct=pct(mean(a), mean(w[-65:-13])),
                position52_pct=100 * ((a[-1] - lo) / (hi - lo)),
            )
    if len(m) >= 120 and all(i in months for i in range(month(day) - 119, month(day) + 1)):
        r.update(drawdown_pct=-pct(m[-1], max(m[-120:])))
        if len(m)>=121 and month(day)-120 in months:
            r["price_rank"]=rank(m[-121:])
    if len(q) >= 40 and all(
        i in quarters for i in range((month(day) + 1) // 3 - 40, (month(day) + 1) // 3)
    ):
        r["support_gap"] = pct(series[day], median(sorted(q[-40:])[:5]))
    if len(m) >= 25 and benchmark:
        b = history[benchmark][2]
        j = month(day)
        if j in b and j - 24 in b and j - 24 in months and b[j][0] <= day:
            r["relative24_pp"] = pct(series[day], months[j - 24][1]) - pct(b[j][1], b[j - 24][1])
    return r


def corr(history, c, k, day):
    left, right = history[c][1], history[k][1]
    now = date.fromisoformat(day)
    cutoff = day if now.weekday() >= 4 else (now - timedelta(days=now.weekday() + 1)).isoformat()
    common = sorted(t for t in left.keys() & right.keys() if left[t][0] == right[t][0] <= cutoff)[
        -157:
    ]
    if len(common) < 157:
        return None

    def deviations(series):
        r = [series[j][1] / series[i][1] - 1 for i, j in zip(common, common[1:])]
        avg = mean(r)
        return [x - avg for x in r]

    a, b = map(deviations, (left, right))
    denom = (sum(x * x for x in a) * sum(x * x for x in b)) ** 0.5
    return sum(x * y for x, y in zip(a, b)) / denom if denom else None


def stage(m, gain):
    v = m.get("pb_rank", -1)
    r = m.get("margin_rank", -1)
    if (
        sum(
            [
                v >= 90,
                r >= 90,
                m.get("capacity_yoy", 0) > 10,
                m.get("product_dd", 0) >= 20,
                m.get("inventory_hot", 0),
            ]
        )
        >= 2
    ):
        return 1
    if sum([gain >= 80, v >= 75, r >= 80, m.get("capex_yoy", 0) > 20]) >= 2:
        return 0.7
    if sum([gain >= 40, v >= 50, m.get("product_rank", -1) >= 60]) >= 2:
        return 0.3
    return 0


def simulate(
    by, config, evidence, start, end, mode, initial=100000, fee=3, slip=5, lot=100, demo=False
):
    if (
        not all(math.isfinite(x) for x in (fee, slip, initial))
        or min(fee, slip) < 0
        or max(fee, slip) > 500
        or initial <= 0
        or lot < 1
    ):
        raise ValueError("costs or budget")
    if mode not in ("strict", "dip", "dca", "hold", "benchmark"):
        raise ValueError(mode)
    base = next((c for c, r in config.items() if r["sector"] == "基准"), None)
    codes = [base] if mode == "benchmark" else [c for c in config if c != base]
    if not codes or any(c not in by for c in config):
        raise ValueError("缺少指定标的的行情")
    calendar = sorted(t for t in by[base or codes[0]] if start <= t <= end)
    if (
        not calendar
        or (date.fromisoformat(end) - date.fromisoformat(calendar[-1])).days > 10
        or (date.fromisoformat(calendar[0]) - date.fromisoformat(start)).days > 10
    ):
        raise ValueError("指定窗口超出行情覆盖范围")
    if any(set(t for t in by[c] if start <= t <= end) != set(calendar) for c in codes):
        raise ValueError("交易日历不完整，检查上市日期、停牌和缺数")
    if any(
        (date.fromisoformat(b) - date.fromisoformat(a)).days > 15
        for a, b in zip(calendar, calendar[1:])
    ):
        raise ValueError("交易日历有长缺口")
    hist = features({c: {d: r for d, r in obs.items() if d <= end} for c, obs in by.items()})
    cash = peak = initial
    div_cash = {c: 0.0 for c in codes}
    lots = {c: 0 for c in codes}
    paid = dict(lots)
    sold = dict(lots)
    age = dict(lots)
    frozen = dict(lots)
    curve = []
    trades = []
    checks = []
    pending = []
    sequence = 0
    budget = initial * (1 if mode == "benchmark" else min(0.3, 1 / len(codes)))

    def annotate(c, signal, result):
        for row in reversed(checks):
            if row["day"] == signal and row["code"] == c:
                row["execution"] = result
                return

    for i, t in enumerate(calendar):
        prices = {c: by[c][t][0] for c in codes}
        for c in codes:
            payout = lots[c] * by[c][t][2]
            div_cash[c] += payout
            cash += payout

        def nav():
            return cash + sum(lots[c] * prices[c] for c in codes)

        for side, c, amount, reason, signal in sorted(pending, key=lambda x: x[0]):
            if by[c][t][1] <= 0:
                annotate(c, signal, "零成交量")
                continue
            p = prices[c] * (1 + side * slip / 10000)
            if side == 1:
                cap = min(cash, amount)
                if mode == "strict":
                    group = config[c]["group"]
                    equity = nav()
                    cap = min(
                        cap,
                        0.3 * equity - lots[c] * prices[c],
                        0.4 * equity
                        - sum(lots[k] * prices[k] for k in codes if config[k]["group"] == group),
                    )
                    for k in codes:
                        if k == c or not lots[k]:
                            continue
                        rho = corr(hist, c, k, signal)
                        if rho is None or rho > 0.7:
                            cap = 0
                        elif rho >= 0.5:
                            cap = min(cap, 0.3 * equity - lots[k] * prices[k] - lots[c] * prices[c])
                qty = int(max(0, cap) / (p * (1 + fee / 10000)) // lot) * lot
            else:
                qty = min(lots[c], int(amount // lot) * lot)
            if qty <= 0:
                annotate(c, signal, "余额、仓位、相关性或整手限制")
                continue
            annotate(c, signal, "已成交")
            cost = qty * p * fee / 10000
            cash -= side * qty * p + cost
            lots[c] += side * qty
            if side == 1:
                if paid[c] == 0:
                    age[c] = month(t)
                paid[c] += qty * p + cost
            else:
                frozen[c] = 1
                sold[c] += qty
                if lots[c] == 0:
                    div_cash[c] = paid[c] = sold[c] = age[c] = frozen[c] = 0
            trades.append(
                dict(
                    signal=signal,
                    day=t,
                    code=c,
                    side=side,
                    qty=qty,
                    fill=p,
                    fee=cost,
                    reason=reason,
                )
            )
        pending = []
        equity = nav()
        peak = max(equity, peak)
        dd = 100 * (1 - equity / peak)
        if cash < -0.00001:
            raise ArithmeticError("cash deficit")
        curve.append(dict(day=t, nav=equity, cash=cash, drawdown_pct=dd))
        if i + 1 == len(calendar) or calendar[i + 1][:7] == t[:7]:
            continue
        sequence += 1
        for c in codes:
            if mode in ("benchmark", "hold", "dca", "dip"):
                size = (
                    budget
                    if sequence == 1 and mode != "dca" and mode != "dip"
                    else (budget / 10 if mode == "dca" and sequence <= 10 else 0)
                )
                if mode == "dip":
                    seq = [x for d, x in hist[c][2].values() if d <= t][-12:]
                    if len(seq) == 12 and seq[-1] <= 0.9 * max(seq):
                        size = budget / 10
                if size:
                    pending.append((1, c, min(size, budget - paid[c]), mode, t))
                continue
            m = evidence.snapshot(c, t)
            for k, v in technical(hist, c, t, base).items():
                m.setdefault(k, v)
            decision = evaluate(
                dict(
                    as_of=t,
                    basis=c,
                    demo=demo,
                    metrics={k: v for k, v in m.items() if k in FIELDS},
                    evidence=bool(set(m) & {"history_ok", "risk_clear"}),
                    risk_clear=m.get("risk_clear") == 1,
                    history_ok=m.get("history_ok") == 1,
                )
            )
            cap = decision["industry_budget_cap_pct"]
            gain = pct(prices[c] * (lots[c] + sold[c]) + div_cash[c], paid[c]) if paid[c] else 0
            months = month(t) - age[c] if lots[c] else 0
            fraction = stage(m, gain)
            if m.get("exit_now") or (months >= 36 and m.get("thesis_broken")):
                fraction = 1
            elif months >= 24 and m.get("thesis_broken"):
                fraction = max(fraction, 0.5)
            qty = max(0, math.ceil((fraction * (lots[c] + sold[c]) - sold[c]) / lot) * lot)
            if dd >= 15 and equity > cash:
                target = (0.15 if dd >= 18 else 0.30) * equity
                qty = max(
                    qty, math.ceil(lots[c] * max(0, 1 - target / (equity - cash)) / lot) * lot
                )
            reason = list(decision["blocked"])
            if (
                dd >= 12
                or gain <= -25
                or frozen[c]
                or m.get("capacity_rising")
                or m.get("inventory_hot")
                or m.get("exit_now")
                or m.get("thesis_broken")
            ):
                reason.append("持仓或风险条件暂停")
            if not demo and not 3 <= len(codes) <= 5:
                reason.append("候选行业数须为3至5")
            if not demo and len({config[x]["sector"] for x in codes}) != len(codes):
                reason.append("重复行业代理")
            v = m.get("pb_rank", 101)
            k = 1.5 if v <= 5 else 1.25 if v <= 10 else 1 if v <= 20 else 0.5 if v <= 30 else 0
            size = (
                0
                if reason
                else max(
                    0, min(budget * cap / 100 - paid[c], budget * k / 10 * (0.5 if dd >= 8 else 1))
                )
            )
            if qty and lots[c]:
                size = 0
                pending.append((-1, c, qty, "exit/risk", t))
            elif size:
                pending.append((1, c, size, "strict", t))
            checks.append(
                dict(
                    day=t,
                    code=c,
                    score=decision["observed_points"],
                    coverage=decision["coverage_pct"],
                    cap=cap,
                    missing="|".join(decision["missing"]),
                    blocks="|".join(reason),
                    requested=size,
                    sell_qty=qty,
                    execution="无委托",
                    review=months if months in (12, 18, 24, 36) else "",
                )
            )
    days = (date.fromisoformat(calendar[-1]) - date.fromisoformat(calendar[0])).days
    summary = dict(
        mode=mode,
        start=calendar[0],
        end=calendar[-1],
        days=len(curve),
        orders=len(trades),
        return_pct=round(pct(curve[-1]["nav"], initial), 4),
        max_dd_pct=round(max(x["drawdown_pct"] for x in curve), 4),
        annual_pct=(
            round(100 * ((curve[-1]["nav"] / initial) ** (365.25 / days) - 1), 4)
            if days >= 365
            else None
        ),
        exposure_pct=round(mean(100 * (1 - x["cash"] / x["nav"]) for x in curve), 3),
        fees=round(sum(x["fee"] for x in trades), 2),
        status="有成交" if trades else "无成交，无法评价策略收益",
    )
    if not trades:
        for key in ("return_pct", "annual_pct", "max_dd_pct"):
            summary[key] = None
    return summary, curve, trades, checks
