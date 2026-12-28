"""国家统计局旬报。Python 3.9+，仅标准库。"""
from pathlib import Path
from urllib.request import urlopen
from urllib.parse import urljoin
from concurrent.futures import ThreadPoolExecutor
import html, re, time, csv, argparse, datetime, calendar, sys
BASE='https://www.stats.gov.cn/sj/zxfb/'
CACHE=Path('cache')
def fetch(url):
    p=CACHE/(url.split('/')[-1] or 'index.html')
    if p.exists() and (p.name.startswith('t') or time.time()-p.stat().st_mtime<900):
        return p.read_text('utf8')
    for i in range(2):
        time.sleep(0.45+i)
        try:
            with urlopen(url, timeout=15) as resp:
                page=resp.read().decode('utf-8-sig')
            if '生产资料' not in page and '国家统计局' not in page:
                print('网页无有效表格',url,file=sys.stderr)
                return ''
            p.write_text(page,'utf8')
            return page
        except Exception as exc:
            if i: print(url,exc,file=sys.stderr)
    return ''
def index(i):
    page=fetch(BASE+(f'index_{i}.html' if i else ''))
    pairs=re.findall(r'href="(\./\d{6}/t\d+_\d+.html)"[^>]*title=[\x27"](\d{4}年\d+月[上中下]旬流通领域重要生产资料市场价格变动情况)',page)
    if not pairs: print('无有效目录记录',i,file=sys.stderr)
    return {t.split('流通')[0]:urljoin(BASE,u) for u,t in pairs}
def period_end(t):
    y,m=map(int,re.findall(r'\d+',t))
    d={'上':10,'中':20,'下':calendar.monthrange(y,m)[1]}[t[-2]]
    return datetime.date(y,m,d).isoformat()
def parse(t,url):
    path=CACHE/url.split('/')[-1]
    if not path.exists(): raise ValueError('下载未完成')
    page=path.read_text('utf8')
    if t+'流通领域重要生产资料' not in page: raise ValueError('标题不符')
    pub=re.search(r'name="PubDate"\s+content="([^"]+)"',page)
    if not pub: raise ValueError('发布日期缺失')
    ts=pub[1].replace('/','-')
    if ts[:10]<period_end(t): raise ValueError('发布日期异常')
    items={}
    for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>',page,re.S|re.I):
        cells=[re.sub(r'\s+','',html.unescape(re.sub('<[^>]+>', '',x))) for x in re.findall(r'<td\b[^>]*>(.*?)</td>',row,re.I|re.S)]
        if len(cells)!=5 or cells[1] not in ('吨','千克','立方米','平方米','克','升','件') or not cells[0]: continue
        name,unit,v,delta,pct=cells
        data=(v.replace(',',''),unit,delta,pct)
        if name in items and items[name]!=data: raise ValueError('重复项冲突 '+name)
        items[name]=data
    if len(items)!=50: raise ValueError('产品数异常 '+str(len(items)))
    return ts,items

def periods(start,end):
    for y in range(int(start[:4]),int(end[:4])+1):
        for m in range(1,13):
            for x in '上中下':
                t=f'{y}年{m}月{x}旬'
                if start<=period_end(t)<=end: yield t

holidays={'2025年1月下旬': '春节','2025年10月上旬':'国庆','2026年2月中旬':'春节','2026年10月上旬':'国庆'}
calendar_sources={'2025':'https://www.stats.gov.cn/xw/tjxw/tzgg/202412/t20241230_1957931.html','2026':'https://www.stats.gov.cn/xw/tjxw/tzgg/202512/t20251224_1962137.html'}
def export(chosen,args):
    rows=[]; errors=[]; count=0
    for t in periods(args.start,args.end):
        if t in holidays and t not in chosen:
            errors.append([t,holidays[t]+'假期取消发布',calendar_sources[t[:4]]])
            continue
        if t not in chosen:
            errors.append([t,'未在所扫目录找到，可能未发布或假期停报',''])
            continue
        url=chosen[t]
        try: ts,items=parse(t,url)
        except Exception as exc:
            errors.append([t,str(exc),url]);continue
        count+=1
        if t.startswith('2026年') and '聚氯乙烯（SG5）' not in items:
            items['聚氯乙烯（SG5）']=('','吨','','')
        for name,(v,unit,delta,pct) in items.items():
            try:
                if float(v)<=0: raise ValueError
                status='已公布'
            except ValueError:
                status='该旬报已移除PVC' if name=='聚氯乙烯（SG5）' and t.startswith('2026年') else '缺值待核'
                v=delta=pct=''
            rows.append([t,period_end(t),ts,name,v,'元/'+unit,delta,pct,status,url])
    print('reports parsed:',count,'rows:',len(rows),'gaps:',errors)
    if not rows: raise SystemExit('无有效记录，未写文件')
    header=['所属旬','期末日期','发布时间_北京时间','品种规格','本期价格','单位','较上期涨跌额','较上期涨跌幅_百分数','状态','来源网址']
    for file,cols,records in [(args.output,header,rows),(str(Path(args.output).with_suffix(''))+'_gaps.csv',['所属旬','核查情况','来源网址'],errors)]:
        with open(file,'w',encoding='utf-8-sig',newline='') as fp:
            w=csv.writer(fp);w.writerow(cols);w.writerows(records)

if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('--start',default=(datetime.date.today()-datetime.timedelta(days=50)).isoformat())
    a.add_argument('--end',default=datetime.date.today().isoformat())
    a.add_argument('--pages',type=int,default=4)
    a.add_argument('--output',default='updated.csv')
    args=a.parse_args()
    if Path(args.output).exists(): raise SystemExit('输出文件已存在，请更换 --output 文件名')
    CACHE.mkdir(exist_ok=True)
    links={}
    with ThreadPoolExecutor(3) as pool:
        for i,part in enumerate(pool.map(index,range(args.pages))):
            links.update(part)
            if i%6==0: print('index',i,min(map(period_end,links),default='unknown'),flush=True)
        chosen={k:v for k,v in links.items() if args.start<=period_end(k)<=args.end}
        print('reports',len(chosen),flush=True)
        for i,page in enumerate(pool.map(fetch,chosen.values())):
            if i%10==0:print('downloaded',i,flush=True)

    export(chosen,args)
