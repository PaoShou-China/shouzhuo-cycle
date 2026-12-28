"""Render the GitHub data directory from the same registry used by the CLI."""
from pathlib import Path
import csv
root=Path(__file__).resolve().parents[1]
table=root/'skills/shouzhuo-cycle/references/sources.tsv'
with table.open(encoding='utf8') as f:
    rows=list(csv.reader(f,delimiter='\t'))[1:]
lines=['# 数据入口','',f'共 {len(rows)} 项。用浏览器页面搜索行业、指标或代码，也可在仓库根目录运行 `python cycle.py sources 焦煤`。',
       '', 'D1 行情 · D2 估值 · D3 财务 · D4 供需 · D5 价格成本 · D6 库存资本开支 · D7 关注度 · D8 企业风险 · D9 宏观 · D10 个人账户。',
       '', '脚本项提供采集程序。其他条目供检索，部分需要账户、积分或商业授权。公开页面的可见范围和批量下载权限可能不同。']
for title,types in [('可运行的采集器',['脚本']),('公开查询与文档',['官网','网页','文档','接口文档']),('按权限查询',['授权','令牌']),('本地账本',['本地'])]:
    lines.extend(['','## '+title,'','| 数据源 | 覆盖领域 | 入口 | 检索提示 |','|---|---|---|---|'])
    for group,name,kind,url,note in rows:
        if kind not in types:continue
        link=f'[{name}]({url})' if url.startswith('http') else name
        lines.append(f'| {link} | {group} | {kind} | {note} |')
(root/'SOURCES.md').write_text('\n'.join(lines)+'\n',encoding='utf8')
