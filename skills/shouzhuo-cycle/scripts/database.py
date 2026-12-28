"""python database.py prices.csv [updated.csv ...]。不覆盖已有记录。"""
import sqlite3,csv,sys,collections
from pathlib import Path
con=sqlite3.connect('sector.sqlite')
con.execute('CREATE TABLE IF NOT EXISTS nbs(period TEXT, end_date TEXT, published_cn TEXT, product TEXT, price REAL, unit TEXT, change_amt TEXT, change_pct TEXT, status TEXT, url TEXT,PRIMARY KEY(end_date,product))')
for path in sys.argv[1:] or ['prices.csv']:
    with open(path,encoding='utf-8-sig') as f,con:
        reader=csv.reader(f)
        if next(reader)[:4]!=['所属旬','期末日期','发布时间_北京时间','品种规格']: raise ValueError('表头不符')
        for r in reader:
            r[4]=float(r[4]) if r[4] else None
            if r[4] is not None and r[4]<=0 or r[1]>r[2][:10]:raise ValueError(r)
            old=con.execute('select * from nbs where end_date=? and product=?',(r[1],r[3])).fetchone()
            if old and old!=tuple(r): raise ValueError(('同一产品记录冲突',old,r))
            if not old: con.execute('INSERT INTO nbs VALUES(?,?,?,?,?,?,?,?,?,?)',r)
print('期数、非空价格、产品规格数',con.execute('select count(distinct end_date),count(price), count(distinct product) from nbs').fetchone())
bad=collections.Counter()
last={}
for day,item,v,diff in con.execute('select end_date,product,price,change_amt from nbs where price is not null order by end_date'):
    if item in last:
        try:
            if abs(v-last[item]-float(diff))>0.11:bad[day]+=1
        except ValueError:bad[day]+=1
    last[item]=v
print('与上一已发布价格之差不等于本期披露涨跌额的日期及数量',dict(bad))
con.close()
