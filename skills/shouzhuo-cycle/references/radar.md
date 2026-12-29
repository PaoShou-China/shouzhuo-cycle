# 跨行业反转研究

根目录使用 Python 3.11 或 3.12。独立安装时在本目录用 python scripts/radar.py 替代 python cycle.py radar，映射表路径改为 assets/radar_etf.csv。无行业专属参数。

## 离线复现

解压后在包含 cycle.py 的目录运行。结果已有一份在 local/rc/2026-12-29。复跑请用另一归档目录。

```bash
python -m pip install "pandas>=2.2,<3" "numpy>=1.26,<3"
python cycle.py radar --quarter 2026-09-30 --as-of 2026-12-29 --db local/uni/universe.sqlite --fin local/compact --raw local/checked-plus/raw --supply local/free.sqlite --bars local/markets/bars.csv --map skills/shouzhuo-cycle/assets/radar_etf.csv --archive local/reproduction
```

## 按需更新

安装 requests 和 akshare==1.20.98。以北京时间当天为 --as-of，--quarter 选已完整披露的季度。示例日期应随运行日调整。每次使用新的 --refresh 目录，--archive 跨期复用。同日归档拒绝覆盖，失败目录留作排错，仅含 done.json 的目录算完成。未创建定时任务。网络、上游字段和限流可能影响刷新。

```bash
python cycle.py radar --quarter 2026-09-30 --as-of 2026-12-29 --refresh local/input_20261229 --archive local/history_radar --map skills/shouzhuo-cycle/assets/radar_etf.csv
```

## 阅读顺序

1. screen.csv 使用申万三级归属与东方财富单季财报。gate 要求正PB中位数≤1.5、此前分位≤20%、非零PE中负值≥25%、配对≥5且覆盖≥80%。turn 还要求归母净利率同比环比均抬升、至少一半企业增利。robust 再剔除增利额最大者复核利润率。margin0/1/4/5 分别为当季、上季、去年同期及其前一季。sales_yi 单位亿元。INVENTORY 为账面存货，CONSTRUCT_LONG_ASSET 为累计购建资产支出。均比较上年同期。无分位或覆盖不足只代表无法确认。
2. balance.csv 按 USDA 中国市场年度最新快照，沿用产量和进出口，国内消费变化为负5%、持平和正5%。net_end 是期末库存加净供给减需求，负值转列 shortage。只用同单位，不合并到证券打分。
3. forecast.csv 单列净利率同比未改善样本。用净利率、同比环比变化、营收同比和增利面，除以训练标准差，按绝对差之和找50个跨行业近邻。训练记录的未来四季必须早于研究季。未来四季连续两次同比改善，以第二次为确认。freq 是历史频数，窗口为命中样本确认期四分位向外取整，按报告期末标记，实际可知日更晚。t 为年份乘4加从0开始的季度序号。与已修复名单分开。
4. evaluation.csv 按季度滚动，跳过年报独立起点。precision 比较前十，base 比较同季可评估样本。brier 越低越好，baseline_brier 使用训练集平均频率。mae_quarters 只对前十命中且有时间预测者计算。历史财报为本次截止日可见的修订版，归属、退市缺样、重复行业与重叠窗口均影响结果。仅作回顾性诊断，不是交易胜率或严格时点回测。
5. elasticity.csv 单季收入不变，净利率变动±2个百分点，亏损时不算利润相对增幅。每股净资产变动±5%、PB变动±20%为独立压力假设，价格变化按二者乘积推导。另算净资产不变时回归一半历史PB距离的情景。均非目标价。
6. technical.csv 仅覆盖输入行情。未复权周收盘，至少104周，最长156周，跳过空周，超过21天断档拒用。距前八个可用季末分组的周收盘低点在负5%至10%之间、52周振幅≤45%、回撤≥30%为 base_ok，成交量分位≤20%为 quiet。成交量仅代理关注度。
7. done.json 保存摘要和输出哈希，review.csv 待历史归档有随后四个可用季度时复核。老样本超出输入范围需补历史数据。首次没有复盘文件。
8. leaders.csv 为初筛行业当季营收前二，单位元。plan.csv 仅针对映射ETF，按 priority 升序，同一 chain 最多一个。需 robust、base_ok 和 quiet 同时满足。至少三条独立链才做六个月分批模拟，单项不超过30%，--budget 默认为10万元。PB分位≥75%或利润率同比环比同降触发 exit_review，须人工核实。默认三只ETF只有两条链，无法触发建仓。扩展需提供核实过的映射与行情。无实际持仓、订单或自动交易。
