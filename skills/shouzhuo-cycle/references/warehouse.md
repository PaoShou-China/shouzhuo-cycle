# 产业数据库与指标检索

从技能目录使用 Python 3.10+。在仓库根目录用 python cycle.py data 替代 python scripts/warehouse.py，python cycle.py turn 替代 python scripts/turns.py turn。除可选的中证估值 XLS 外只用标准库。

## 先检索已有数据库

```bash
python scripts/warehouse.py catalog 产能利用率 --db industry.sqlite
python scripts/warehouse.py find 931946 市盈率 --db industry.sqlite --as-of 2026-12-29 --limit 4
python scripts/warehouse.py find 种子用量 --dataset casde --db industry.sqlite
python scripts/warehouse.py find 根及根茎 --dataset herb --db industry.sqlite
python scripts/warehouse.py find 产量 --entity 水泥 --as-of 2026-12-15T09:59 --db industry.sqlite --export cement.csv
python scripts/turns.py turn 生猪 --panel assets/reversal/panel.csv --warehouse industry.sqlite --out local/pig-study
```

多个搜索词同时匹配，按期末和可用时间倒序，--limit 只限制屏幕显示。--export 导出完整匹配。默认截止时间为当前北京时间，日期不写时分则取当天 23:59。报价、财报和估值的产品范围不同，不跨口径拼接。

## 新建或增量更新

```bash
python scripts/warehouse.py build --out local/offline --db local/industry.sqlite --panel assets/reversal/panel.csv --as-of 2026-12-29
python scripts/warehouse.py build --public --db local/industry.sqlite --out local/new
python -m pip install 'xlrd>=2.0.1,<3'
python scripts/warehouse.py build --csi 931946 --csi 930707 --csi 930641 --db local/industry.sqlite --out local/valuation
python scripts/warehouse.py gaps --dir local/live --export local/gaps.csv
```

第一行可离线建立教学库。第二行自动发现统计局、农业农村部 CASDE、药通网的公开报告。统计局默认扫描 12 个目录页，可指定 --pages 1 至 60。公开站点可能返回交互页或过期链接。第三和第四行仅在需要估值时执行。如需额外财务数据，传 --panel 指向 scan 的 panel.csv，或 --plus 指向 enrich 输出目录。用 --csv 可追加统一的十列 CSV。多次追加使用相同 --db 和新的 --out。--cache 复用事先复制到新输出目录 raw 内的缓存。出错时核对 manifest.json，部分来源失败保留成功记录，返回码为 2。字段冲突时终止本批写入。最后一行读取 sync 生成的 bars.csv 和可选 evidence.csv，--evidence 可再追加证据文件。缺少 --dir 则只打印字段说明。审计使用能从下一交易日确认的最后月末。严禁将未核验的研究库直接转换成交易证据。

## 观测表 observations

| 字段 | 定义 |
|---|---|
| dataset | 数据集代号。自定义数据使用独立代号 |
| entity | 公司组合、统计局行业、指数代码和名称、市场品类或产品规格 |
| metric | 指标标识，中文名通过字典解析 |
| period | 所属期末 YYYY-MM-DD。CASDE 和亳州取该期发布日，具体市场年度或期次保留在 basis |
| known_at | 该版本的北京时间 YYYY-MM-DD HH:MM，无法确认首次公布时间时保守取核实日末或抓取时间 |
| value | 有限实数，百分比 8 表示 8%，缺项不填零 |
| unit | 原始单位，区分百分数、百分点、亿元、实物数量与倍数 |
| basis | 市场年度、预测批次或规格，常规序列可空 |
| status | published 已公开、reported 报告列示、forecast 预测、estimate 估计、regional 地区、derived 推导、snapshot 后验截面、retrieved 采集时点 |
| source | 可追溯的原文地址或授权档案索引，不含凭证 |

主键由 dataset、entity、metric、period、basis、known_at 组成。相同版本重复导入不增行，值、单位或状态冲突拒绝入库。修订须有新的 known_at。查询对每个对象、指标、所属期和版本口径先截断再取最新。后验财报按本次快照可用日末归档，禁止倒填原始公告时间。中证估值下载为滚动文件，只有获取后才可查询当前归档。首次建库不会恢复过去全部版本。imports 表记录每次追加的截止时间、增量和错误。

## 数据类型与限制

- financial 和 accounts 为财务衍生指标，分别来自 scan 的同样本比较和 enrich 的分科目可比样本。统计局 profit 是规上企业累计利润总额，两者利润定义不能混算。
- capacity 是季度产能利用率及同比百分点，fixed 是累计投资同比。production 包含实际产量和增加值，ppi 分环比与同比。estate 分清年内累计流量与期末待售面积，pmi 的生产及订单等是制造业扩散指数。
- quotes 为国家统计局流通市场旬价，livestock 为周度监测，hog_month 为五部门 2026 年 10 月生猪月报核实摘录。生猪出场价与集贸均价分别记录。casde 分玉米、大豆和年度版本，herb 分亳州大盘和 12 类药材。
- csi 为中证估值文件中的总股本、计算用股本两种 PE 和两种股息率。精确查询用 pe_total、pe_index、yield_total、yield_index。没有历史 PB。
- dictionary.csv 列指标、频率、单位和来源示例。series.csv 按对象、指标、单位及状态汇总。observations.csv 为截止日可见版本。coverage.json 记录数量与错误。原始文件仅在本地保存。查询中企业样本调整、网页修订和未完整披露仍需核验。

## 反转分析

--warehouse 仅补充证据，不提高模型评分。财务指标按相同证券行业链接。生产和利用率只在有统计行业映射时附上。房地产开工等仅作为建材相关行业的需求参照。近期记录有效期按估值 14 天、周度 21 天、季度 155 天、其他 75 天过滤。报告未列出的匹配见 linked.csv。严格版 22 个字段及优先入口见 [metrics.tsv](metrics.tsv)。关键缺口为有效产能同比、连续去化月数、供需增速差、季度支撑、PB 及其十年分位。
