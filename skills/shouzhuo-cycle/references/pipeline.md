# 采集、验收与回测

Python 3.10+，运行时只依赖标准库。从本目录执行。若在项目根目录，把 `python scripts/pipeline.py` 替换为 `python cycle.py`。每次使用新目录，避免混用两个时间的快照。

```bash
python scripts/demo_replay.py --dir local/demo
python scripts/pipeline.py sync --dir local/live --as-of 2026-12-28 --quarter 2026-09-30
python scripts/pipeline.py backtest --dir local/live --out local/run --start 2023-08-18 --end 2026-12-28 --rolling 36
```

第一条命令完全离线，生成恒定价格、模拟工作日和虚构指标，逐笔校验买入及退出。第二条联网，示范指定的历史截止日。日常更新省略 --as-of 和 --quarter，默认北京当天和至少结束 65 天的最近季度。年报披露慢，先核对覆盖再选报告期。需要多个季度时重复 --quarter。仅回测对照组可加 --only market。另有 financials、industry、census 三种单独采集任务。

## 数据验收

1. 保留 raw、manifest.json 的原始响应、来源网址、获取时间和 SHA-256。复制 raw 到新快照目录使用 --cache 可复用响应，未命中仍会联网。接口限流或结构变化时检查 coverage.json。默认有错误退出码为 2，--allow-partial 只放宽退出码，不补缺口。最新网页可能只保留最近几期，未来重抓不保证复现同一版本。
2. 查 universe-coverage.csv 各标的首末日期、公司数、产业发布时间。配置见 [universe.json](../assets/universe.json)，每项为六位 ETF 代码、行业 sector、名称 label、共同驱动 group、财务样本 stocks。保留一个基准，正式严格版要求 3 至 5 个不同候选行业。扩展行业需另接产业数据。
3. bars.csv 用新浪日线和天天基金净值事件、分红记录。核对 code、day、close、volume、dividend，价格用未复权元，分红用除息日每份现金元，拆分或分红无法核对时停止。按基准交易日取共同区间，缺少目标交易日拒绝回测。自行导入数据也需相同列和唯一代码日期，保留前导零。基准同时缺日不一定能识别，先对交易所日历。
4. 东方财富业绩报表按公告及更新时间过滤，生成 companies 和 sectors。TTM 流量等于当年累计加上年全年减上年同期，缺任一项留空。三张报表交集生成 statements，余额按期末，sample-trends 按固定样本同时有同比期的记录汇总。reconcile 核对两个表的归母利润，差额绝对值须小于 1 元，并检查 matched 行数是否等于预期。两个表来自同一供应商。当前分类、修订后财报与固定个股样本仅供研究。
5. industry.csv 记录[三行业](industries.md)的发布时刻、定义、单位和原文。区分预测、全国实际值和地方指数。尚无完整的历史调样、退市、原始财报版本、机构持仓与产能库存档案，程序不会把这些截面自动写成历史信号。

## 如何接入可回测的历史指标

用 --feeds 指向本地 CSV 或无凭据和查询参数的公开 HTTPS CSV，可重复，成功后合并为 evidence.csv，回测自动加载。另可在 backtest 时重复传 --evidence 文件。受限数据留在本地。表头及虚构示意如下，演示文件只传给 backtest 并加 --demo。

```csv
code,period,known_at,field,value,source
159865,2024-01-31,2024-01-31 15:00,pb,0.9,demo-example
159865,2024-01-31,2024-02-01 09:00,pb,0.91,demo-revision
```

period 是观察期末，known_at 是该版本首次公开的北京时间，source 填可追溯的公告或档案索引。只有日期时按当日 23:59。修订追加新行。先按月末收盘 15:00 截断，再对每个字段每个期间取最后可见版本。直接指标按观察日有效 45 天，capex_yoy、margin_rank、loss_pct、roe_rank、fund_rank 有效 135 天。禁止回填未来值。输入者需核实时间戳和样本构成。

- 直接指标采用[22 项定义](rules.md)。百分比写 8 表示 8%，估值写倍数。risk_clear 与 history_ok 均需经复核填 1，否则不新增。额外标志 exit_now、thesis_broken、capacity_rising、inventory_hot 取 0 或 1。product_rank 为价格分位，product_dd 为相对近一年高点的正回撤百分数。
- 可提供月度原始值。roe、margin、pb、product、fund_share、turnover_share、价格分位均比较此前 120 个完整月与本期，合计需 121 个连续月值。capacity、inventory、capex、demand、supply、reports 取 13 个月计算同比。capex 和 reports 用滚动十二月合计。inventory 连续 15 个月可判断连续三月同比高于 15%。同字段每月末次观测参与，要求连续且末期距当月不超过一个月。直接指标优先。实物与金额单位不得混用。
- ETF 收盘及每份分红构造含息序列。用 65 个完整周、120 个月、40 个季度及 24 个月基准差计算价格项。相对表现以 510300 含息收益近似。严格模式按[组合规则](rules.md)执行，持仓风险按月末检查。相关性不足时暂停第二项新增。同日卖出优先，多个买入按配置顺序。仓位上限限制新增，不强平价格漂移。退出向上取整手，首次部分退出后停止加仓。24、36 月的假设失效需提供 thesis_broken。12、18 月仅提示复核。

## 读回测结果

默认初始现金 100000 元，现金收益为零，无外部出入金。月末收盘生成信号，下个交易日收盘按方向加减 5 基点滑点，另收单边 3 基点费用，100 份整手。对应 --capital、--slippage、--fee、--lot。零成交量放弃当笔。分红除息日入账是简化假设。未建模涨跌停排队、市场冲击、最低佣金、到账延迟和税费差异。末日按市值计价。末月没有下一交易日时不发委托。

| --mode | 规则 |
|---|---|
| strict | 评分、独立风险复核、预算、回撤和退出。未成交时收益和回撤留空 |
| dip | 含息月收盘较近 12 个月最高月收盘下降至少 10% 时投行业预算十分之一，累计不超预算 |
| dca | 前十个月各投行业预算十分之一 |
| hold | 第一个月末信号后一次投入各行业预算 |
| benchmark | 第一个月末信号后全额预算买基准 |

默认 all。每行业预算为初始资金的 30% 和等分额取小，三行业对照保留约 10% 现金。四个对照均不执行严格版风险门槛。summary.csv 汇总累计及满一年后年化收益、日度峰谷最大回撤、平均权益比例和费用。逐日查 nav，逐笔查 trades，严格版另查 strict-signals 和 missing。run.json 保存参数、输入摘要与哈希。windows.csv 按月滚动，每窗重置资金、保留窗前指标历史，只用可确认完整月末。重叠样本不可直接推断胜率。
