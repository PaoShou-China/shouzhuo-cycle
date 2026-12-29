# 跨行业反转研究

根目录使用 Python 3.11 或 3.12。独立安装时在本目录用 python scripts/radar.py 替代 python cycle.py radar，映射表路径改为 assets/radar_etf.csv。无行业专属参数。

## 离线复现

解压后在包含 cycle.py 的目录运行。结果已有一份在 local/release6/2026-12-29。复跑请用另一归档目录。

```bash
python -m pip install "pandas>=2.2,<3" "numpy>=1.26,<3" requests
python cycle.py radar --quarter 2026-09-30 --as-of 2026-12-29 --db local/uni/universe.sqlite --fin local/compact --raw local/checked-plus/raw --supply local/free.sqlite --classes local/b2 --watch local --production local/db4.sqlite --map skills/shouzhuo-cycle/assets/radar_etf.csv --archive local/reproduction
```

## 按需更新

安装 requests 和 akshare==1.20.98。以北京时间当天为 --as-of，--quarter 选已完整披露的季度。示例日期应随运行日调整。每次使用新的 --refresh 目录，--archive 跨期复用。同日归档拒绝覆盖，失败目录留作排错，仅含 done.json 的目录算完成。命令本身不注册定时器。网络、上游字段和限流可能影响刷新。

```bash
python cycle.py radar --quarter 2026-09-30 --as-of 2026-12-29 --refresh local/input_20261229 --archive local/history_radar --map skills/shouzhuo-cycle/assets/radar_etf.csv
```

## 阅读顺序

1. screen.csv 使用申万三级归属与东方财富单季财报。gate 要求正PB中位数≤1.5、此前分位≤20%、非零PE中负值≥25%、配对≥5且覆盖≥80%。turn 还要求归母净利率同比环比均抬升、至少一半企业增利。robust 再剔除增利额最大者复核利润率。margin0/1/4/5 分别为当季、上季、去年同期及其前一季。sales_yi 单位亿元。INVENTORY 为账面存货，CONSTRUCT_LONG_ASSET 为累计购建资产支出。均比较上年同期。无分位或覆盖不足只代表无法确认。
2. balance.csv 按 USDA 中国市场年度最新快照，沿用产量和进出口，国内消费变化为负5%、持平和正5%。net_end 是期末库存加净供给减需求，负值转列 shortage。只用同单位，不合并到证券打分。
3. forecast.csv 单列净利率同比未改善样本。用净利率、同比环比变化、营收同比和增利面，除以训练标准差，按绝对差之和找50个跨行业近邻。训练记录的未来四季必须早于研究季。未来四季连续两次同比改善，以第二次为确认。freq 是历史频数，窗口为命中样本确认期四分位向外取整，按报告期末标记，实际可知日更晚。t 为年份乘4加从0开始的季度序号。与已修复名单分开。
4. evaluation.csv 按季度滚动，跳过年报独立起点。precision 比较前十，base 比较同季可评估样本。brier 越低越好，baseline_brier 使用训练集平均频率。mae_quarters 只对前十命中且有时间预测者计算。历史财报为本次截止日可见的修订版，归属、退市缺样、重复行业与重叠窗口均影响结果。仅作回顾性诊断，不是交易胜率或严格时点回测。
5. elasticity.csv 单季收入不变，净利率变动±2个百分点，亏损时不算利润相对增幅。每股净资产变动±5%、PB变动±20%为独立压力假设，价格变化按二者乘积推导。另算净资产不变时回归一半历史PB距离的情景。均非目标价。
6. technical.csv 仅覆盖输入行情。按 basis 区分复权与未复权周收盘，至少104周，最长156周，跳过空周，超过21天断档拒用。距前八个可用季末分组的周收盘低点在负5%至10%之间、52周振幅≤45%、回撤≥30%为 base_ok，成交量分位≤20%为 quiet。成交量仅代理关注度。
7. done.json 保存摘要和输出哈希，review.csv 待历史归档有随后四个可用季度时复核。老样本超出输入范围需补历史数据。首次没有复盘文件。
8. leaders.csv 为初筛行业当季营收前二，单位元。plan.csv 仅针对映射ETF，按 priority 升序，同一 chain 最多一个。需 robust、base_ok 和 quiet 同时满足。至少三条独立链才做六个月分批模拟，单项不超过30%，--budget 默认为10万元。PB分位≥75%或利润率同比环比同降触发 exit_review，须人工核实。默认10只ETF分9条研究链，其中多只为宽口径代理，不能视同目标行业。扩展需提供核实过的映射与行情。无实际持仓、订单或自动交易。

## 2026-12-29 覆盖审计

1. vintage.csv 以每季披露窗口末为截点，用所有必要累计财报的可见日期、申万分类更新日和估值实际抓取时间逐层过滤。列 filed、matched、strict 分别表示各层通过数。深市终止和沪市暂停日期仅用于缺样核查。缺退市样本或覆盖率低于95%记 blocked，否则仍需复核。全部20期均受限。evaluation.csv 只用于研究，不能解读为历史可交易表现。每次输出 frozen 保留当次估值、分类及财报输入，done.json 记录哈希与真实抓取时间，未来复盘请保留原始归档。缺历史原件无法通过今天的再下载修复。
2. production.csv 为统计局月度产量及同比，receipts.csv 是东方财富 RPT_FUTU_STOCKDATA 交易所仓单口径。按品种自身单位计算5及20个记录区间变化，不加总。零值及超5日记录不计算变化。仓单不是社会库存，未用于推断全国消费量。按需更新需联网，月度产量和仓单分别核对时间。
3. 每个行业取本报告期累计营收最大的一家为周线代理，不能当成行业指数。representatives.csv 的 eligible 要求腾讯 qfqweek、至少104个完整交易周、最近周未过期且无长断档。week 是未确认复权口径，仅作诊断。映射ETF可替代使用经分红校正的 total_return 或东方财富 em_qfq。missing 为缺失而非卖出。ETF依据主题关联，煤炭对应焦煤、酒对应白酒、建材对应水泥、有色对应铜、半导体对应设备等均可能有较大跟踪偏差。需另查最新持仓及交叉暴露。
4. adjusted 为 prior_rate 加 weight 乘以 freq 与 prior_rate 之差。只从预测时点之前已完整走完四季度的滚动结果拟合权重，最小化平方误差加10倍权重平方，限制在0到1。无已成熟样本时完全回退。原始排名仍按 freq；校准不能消除样本偏差。与 baseline_brier 比较，未明显优于基准时不报告可靠胜率。
5. 复现包使用本次下载的缓存。--refresh 会联网重新采集，不保证站点一直可用。请用全新输入目录，勿将未来修订用于模拟旧预测。定期更新失败须明确列出失败步骤和受影响数据。不得自动交易。
