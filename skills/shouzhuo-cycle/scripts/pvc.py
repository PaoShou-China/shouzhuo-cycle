"""另存第三方PVC图表。源页面未提供逐条首次发布时间。"""
import re,json,csv,sys
from pathlib import Path
from urllib.request import urlopen
from datetime import datetime,timedelta,timezone
url='https://pla365.com/pvc/'
s=Path(sys.argv[1]).read_text('utf-8') if len(sys.argv)>1 else urlopen(url,timeout=20).read().decode('utf8')
d=json.loads(re.search(r'<script type="application/json" class="chd">(.*?)</script>',s,re.S)[1])
assert d['slug']=='pvc' and '生意社' in s and '大商所' in s, '页面品种或来源变化'
now=datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds')
out=[]
for field,src in [('spot','塑价365整理的生意社SG-5基准价'),('fut','塑价365整理的大商所主力连续收盘价')]:
    days=set()
    for day,v in d[field]:
        assert day not in days and v>0 and day<=now[:10]
        days.add(day)
        out.append([day,field,v,'元/吨',src,url,now,'首次发布时间未知'])
with open('pvc_reference.csv','x',encoding='utf-8-sig',newline='') as f:
    w=csv.writer(f);w.writerow(['日期','序列','价格','单位','口径','来源网址','采集时间','回测限制']);w.writerows(out)
print(len(out))
