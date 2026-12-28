"""对同一截止时点、已核实的指标快照执行守拙号 V1 研究规则。"""
import json
import math
import sys
from datetime import date
from pathlib import Path

# 输入为百分点数，PB 为倍数。非对称区间按说明书处理。
def ladder(x, limits):
    return sum(x<=limit for limit in limits)

RULES = {
    "困境": (10, [
        ("loss_pct",5,lambda x:x>=40),("roe_rank",5,lambda x:x<=10),
        ("margin_rank",5,lambda x:x<=10),("crisis",5,lambda x:x==1)]),
    "供需": (12, [
        ("capacity_yoy",8,lambda x:x<=-5),("decline_months",5,lambda x:x>=3),
        ("capex_yoy",4,lambda x:x<=-20),("inventory_yoy",4,lambda x:x<=-10),
        ("demand_minus_supply",4,lambda x:x>=3)]),
    "长期价格": (7, [
        ("drawdown_pct",5,lambda x:sum(x>=i for i in [30,40,50,60,70])),
        ("support_gap",5,lambda x:ladder(x,[5,10,15,20,30]) if x>=-10 else 0),
        ("price_rank",5,lambda x:ladder(x,[5,10,15,20,30]))]),
    "横盘": (8, [
        ("range52_pct",5,lambda x:ladder(x,[25,35,45,55,65])),
        ("slope13_pct",5,lambda x:ladder(abs(x),[2,4,6,8,10])),
        ("position52_pct",5,lambda x:ladder(x,[15,30,40,50,60]))]),
    "估值": (8, [
        ("pb",5,lambda x:ladder(x,[.8,1,1.2,1.4,1.6]) if x>0 else 0),
        ("pb_rank",5,lambda x:ladder(x,[5,10,15,20,30])),
        ("upside_pct",5,lambda x:sum(x>=i for i in [20,40,60,80,100]))]),
    "情绪": (0, [
        ("fund_rank",3,lambda x:x<=20),("turnover_rank",2,lambda x:x<=20),
        ("reports_yoy",2,lambda x:x<=-30),("relative24_pp",3,lambda x:x<=-30)])}
CORE={"capacity_yoy","decline_months","demand_minus_supply","pb_rank","pb","support_gap"}

def evaluate(d):
    date.fromisoformat(d["as_of"])
    if not d.get("basis") or type(d.get("demo")) is not bool:
        raise ValueError("填写 basis 与 demo")
    m=d["metrics"]
    points={}; missing=[]; reasons=[]; known=0
    expected={k for _,rules in RULES.values() for k,_,_ in rules}
    if set(m)-expected: raise ValueError("未知字段 "+str(set(m)-expected))
    for section,(minimum,rules) in RULES.items():
        points[section]=0
        for key,weight,fn in rules:
            x=m.get(key)
            if x is None:
                missing.append(key)
                continue
            if type(x) not in (int,float) or not math.isfinite(x): raise ValueError(key)
            if (key.endswith("_rank") or key in ("drawdown_pct","loss_pct","position52_pct")) and not 0<=x<=100:
                raise ValueError(key)
            if key=="crisis" and x not in (0,1): raise ValueError(key)
            if key in ("decline_months","range52_pct") and x<0: raise ValueError(key)
            known+=weight
            raw=fn(x)
            points[section]+=int(raw)*weight if isinstance(raw,bool) else raw
        if points[section]<minimum: reasons.append(section+"未达最低分")
    total=sum(points.values())
    if CORE.intersection(missing): reasons.append("核心指标缺失")
    if known<95: reasons.append("覆盖率低于95%")
    if total<75: reasons.append("未达75分")
    if m.get("pb") is not None and m["pb"]<=0: reasons.append("PB不可用")
    if m.get("support_gap") is not None and m["support_gap"]<-10: reasons.append("跌破支撑超过10%")
    if d.get("risk_clear") is not True: reasons.append("尚未通过独立风险复核")
    if d.get("history_ok") is not True: reasons.append("历史窗口不足或未核验")
    if d.get("demo") is False and not d.get("evidence"): reasons.append("无证据索引")
    cap=0 if reasons else sum(total>=i for i in (75,80,85,90))*25
    return dict(as_of=d["as_of"],demo=d["demo"],basis=d["basis"],points=points,
                observed_points=total,coverage_pct=known,missing=missing,
                blocked=reasons,industry_budget_cap_pct=cap)

if __name__=="__main__":
    print(json.dumps(evaluate(json.loads(Path(sys.argv[1]).read_text("utf-8-sig"))),ensure_ascii=False,indent=2))
