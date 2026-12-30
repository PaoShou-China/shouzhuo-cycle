"""Explainable research triage. Scores are not probabilities or orders."""
from datetime import date
from pathlib import Path
from statistics import median
from signals import context,number
from feeds import read

def scenarios(r):
    sales,margin,price,gap=[number(r.get(k)) for k in ("sales_yi","margin0","pb","pb_to_prior_median_pct")]
    out=[]
    for name,revenue,shift,book,mult in [('承压',-5,-2,-5,-20),('企稳',0,0,0,0),('修复',5,2,5,20)]:
        change=None
        if sales and sales>0 and margin is not None:
            change=round(sales*((1+revenue/100)*(margin+shift)-margin)/100,3)
        out.append(dict(label=name,sales=revenue,margin=shift,book=book,multiple=mult,
                        profit=change,price=round(100*((1+book/100)*(1+mult/100)-1),2) if price else None))
    return dict(cases=out,half=round(gap/2,2) if gap is not None else None)

def flag(r,key):
    v=number(r.get(key+'_yoy'))
    n=number(r.get(key+'_n')) or 0
    return v if n>=max(5,.8*float(r['n'])) else None

def triage(r,f,tech,physical,stale=False):
    metrics={}; why=[]; risks=[]; checks=[]
    def measure(name, value, threshold, reverse, unit, note):
        if value is None:return
        ok=value<=threshold if reverse else value>=threshold
        metrics[name]=ok
        (why if ok else risks).append(f"{name} {value:+.1f}{unit}" if unit=='%' else f"{name} {value:.1f}{unit}")
        if not ok: checks.append(note)
    cap=flag(r,'CONSTRUCT_LONG_ASSET')
    inv=flag(r,'INVENTORY')
    yoy=number(r.get('yoy'))
    measure('购建支出同比',cap,-5,True,'%','下期购建支出同比降幅能否达到 5%')
    measure('账面存货同比',inv,0,True,'%','下期账面存货能否停止同比增长')
    if "output" in physical:
        measure('相关产量同比',physical['output']['value'],0,True,'%','下月相关产品产量能否停止同比扩张')
    if "stock" in physical:
        measure('仓单变化',physical['stock']['value'],-5,True,'%','仓单近 20 个记录区间降幅能否达到 5%')
    def dimension(label,weight,start):
        v=list(metrics.values())[start:]
        return dict(name=label,weight=weight,hit=sum(v),known=len(v),points=round(weight*sum(v)/len(v),1) if v else 0)
    parts=[dimension('供给',30,0)]
    start=len(metrics)
    measure('营收同比',yoy,0,False,'%','下季营收同比能否转正')
    measure('增收企业占比',number(r.get('sales_breadth')),50,False,'%','增收企业能否达到一半')
    measure('营收增速变化',number(r.get('acceleration')),0,False,' 个百分点','营收同比增速能否止跌')
    parts.append(dimension('需求',20,start));start=len(metrics)
    measure('十年 PB 分位',number(r.get('pb_percentile')),20,True,'%分位','PB 能否进入十年最低 20%')
    measure('PB',number(r.get('pb')),1.5,True,' 倍','PB 能否降至 1.5 倍以内')
    parts.append(dimension('估值',20,start));start=len(metrics)
    measure('净利率环比变化',number(r.get('qoq')),0,False,' 个百分点','下季净利率环比能否改善')
    measure('增利企业占比',number(r.get('breadth')),50,False,'%','增利企业能否达到一半')
    parts.append(dimension('盈利',15,start));start=len(metrics)
    if tech and tech.get('eligible')=='True':
        measure('代表股成交量分位',number(tech.get('volume_rank')),20,True,'%分位','代表股成交量是否进入十年最低 20%')
        metrics['底部形态']=tech.get('base_ok')=='True'
    parts.append(dimension('关注度与底部形态',15,start))
    gaps=[]
    if cap is None:gaps.append('购建支出')
    if inv is None:gaps.append('账面存货')
    if not physical:gaps.append('产量或仓单')
    if number(r.get('pb_percentile')) is None:gaps.append('十年 PB')
    if not tech or tech.get('eligible')!='True':gaps.append('代表股周线')
    elif number(tech.get('volume_rank')) is None:gaps.append('十年成交量')
    if stale:gaps.append('新鲜数据')
    veto=[]
    if stale:veto.append('行情或财务模型待更新')
    if r.get('usable')!='True':veto.append('可比公司不足 5 家或覆盖不足 80%')
    if inv is not None and yoy is not None and inv>=15 and yoy<0:veto.append('营收下降且账面存货增长至少 15%')
    if cap is not None and cap>=20 and yoy is not None and yoy<0:veto.append('营收下降且购建支出增长至少 20%')
    if r['industry'][:2] in ('48','49'):veto.append('金融行业的存货和购建支出口径不适用')
    score=round(sum(x['points'] for x in parts),1)
    if veto: grade='暂缓'
    elif not f: grade='已改善' if (number(r.get('delta')) or 0)>0 else '证据不足'
    elif f.get('candidate')!='True':grade='未超基准'
    elif (not gaps and r.get('gate')=='True' and score>=70 and parts[0]['hit']>=2
          and parts[1]['hit']>=2 and any(metrics.get(k) for k in ('相关产量同比','仓单变化'))):
        grade='重点研究'
    else: grade='观察'
    if not physical: checks.append('核对实际产能、销量和实物库存')
    if not checks:checks.append('下季净利率同比能否改善并连续维持两季')
    return dict(grade=grade,score=score,parts=parts,why=why,risks=risks,checks=checks,
                veto=veto,gaps=gaps,quality='不足' if veto or len(gaps)>=3 else '有限' if gaps else '较全')

def instruments(leaders,assets):
    groups={}
    for r in leaders:
        if number(r.get('sales0')) is None or float(r['sales0'])<=0:continue
        groups.setdefault(r['industry'],[]).append(dict(code=r['code'],name=r.get('company',''),
            sales=round(float(r['sales0'])/1e8,2),profit=round(float(r['profit0'])/1e8,2)))
    for rows in groups.values(): rows.sort(key=lambda x:(-x['sales'],x['code']))
    return groups,{x['industry']:x['code'] for x in read(assets/'radar_etf.csv')}

def changes(current,previous):
    if not previous:return []
    out=[]
    if current['grade']!=previous['grade']:out.append(previous['grade']+' → '+current['grade'])
    for key,label in [('veto','风险项'),('gaps','数据缺口')]:
        if current[key]!=previous[key]:out.append(label+'变化')
    if current['window'] and previous['window'] and current['window']!=previous['window']:
        out.append('确认窗口 '+('提前' if current['window'][0]<previous['window'][0] else
                 '推迟' if current['window'][0]>previous['window'][0] else '调整'))
    for key,label,threshold,unit in [('prob','反转估计',1,' 个百分点'),('rank','PB 分位',5,' 个百分点'),
                                      ('capex','购建支出同比',5,' 个百分点')]:
        x,y=current.get(key),previous.get(key)
        if x is not None and y is not None and abs(x-y)>=threshold:
            out.append(f'{label} {x-y:+.1f}{unit}')
    if current['physical']!=previous.get('physical'):out.append('产量或仓单更新')
    return out

def build(d,previous=None):
    tech={x['industry']:x for x in d['representatives']}
    forecasts={x['industry']:x for x in d['forecast']}
    companies,etfs=instruments(d.get('leaders',[]),Path(__file__).resolve().parents[1]/'assets')
    old=(previous or {}).get('desk',{})
    same=old and previous['updated']==d['updated']
    prior=old.get('baseline',{}) if same else old.get('summary',{})
    compare=old.get('compare') if same else previous['updated'] if prior else None
    rows={};summary={};events=[]
    stale=bool(d.get('model_date')) or (date.fromisoformat(d['updated'])-date.fromisoformat(d['day'])).days>5
    for r in d['rows']:
        k=r['industry']; f=forecasts.get(k)
        real=context(r['name'],d.get('macro',[]),d.get('receipts',[]),d['updated'])
        item=triage(r,f,tech.get(k),real,stale)
        item.update(physical=real,scenario=scenarios(r),leaders=companies.get(k,[])[:2],etf=etfs.get(k))
        rows[k]=item
        summary[k]=dict(grade=item['grade'],veto=item['veto'],gaps=item['gaps'],physical=real,
            window=[f['window_start'],f['window_end']] if f and f['window_start'] else None,
            prob=round(100*float(f['adjusted']),3) if f else None,rank=number(r['pb_percentile']),
            capex=flag(r,'CONSTRUCT_LONG_ASSET'))
        diff=changes(summary[k],prior.get(k))
        if diff:events.append(dict(industry=k,items=diff))
    d['desk']=dict(rows=rows,summary=summary,baseline=prior,compare=compare,events=events)
