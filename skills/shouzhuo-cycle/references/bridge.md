# 十类数据的采集入口

仓库根目录用下列命令。在独立安装目录把 python cycle.py bridge 换成 python scripts/bridge.py。除 czce 使用标准库，其他入口按需安装 python -m pip install akshare==1.20.98 。每次指定新的目录，逐源写 CSV 和 manifest.json，空表或异常返回非零，已成功的表保留。可单独重试失败项。

```bash
python cycle.py bridge history sh sz --day 2026-12-28 --out local/members1
python cycle.py bridge valuation --level 一级行业 --start 2026-12-01 --day 2026-12-28 --out local/sw1
python cycle.py bridge capacity hog corn meal piglet sow --day 2026-12-28 --out local/pig1
python cycle.py bridge basis inventory czce --commodity V --day 2026-12-28 --out local/market1
python cycle.py bridge daily --market DCE --day 2026-12-28 --out local/dce1
python cycle.py bridge news risk --day 2026-12-28 --out local/events1
python cycle.py bridge company --symbol 002092 --start 2026-01-01 --day 2026-12-28 --out local/company1
python cycle.py bridge hold social fund --quarter 20263 --day 2026-09-30 --out local/q3
python cycle.py bridge reports --symbol 002714 --day 2026-12-28 --out local/reports1
```

## 2026-12-29 实测记录

以下为单次返回行数，保留原始口径。仅 valuation、company 接受起止范围。basis、czce、daily、news、risk、allnews 按交易日或公告日，social 和 fund 按报告期末，hold 按季度。其余均取网站当前提供的历史快照，--day 不会把快照还原为当时版本。查看 manifest 的请求参数及采集时间。CSV 代码列按文本导入。禁止直接送入历史评分。

|目标|入口及实测|限制|
|---|---|---|
|PB、PE|valuation 申万日表未返回有效 JSON。另有 Tushare 的 sw_daily，设置本地 TUSHARE_TOKEN 后用 python cycle.py sw 801010.SI --start 2016-12-01 --end 2026-12-28 --out local/sw10|需账户权限。逐指数核查120个连续月末、分类版本及缺口|
|有效产能|capacity 玄田生猪产能22行，最后一期2025年10月|年季月分列，零占位改空。仅同口径连续月可算环比。母猪数还需生产效率修正|
|实物库存|inventory 东方财富 V、CU 各65行|仅品种库存口径。核实单位和统计范围后才可除以同口径消费量。农业供需表另见 warehouse.md|
|历史归属与退市|history 申万12950行、5951个代码。sh 沪163行，sz 深214行|下一次分类日期仅为推定区间上界。更新时间与生效日分别保留。沪表暂停上市日期不能作退市日。精确指数权重、北交所及历史修订仍需核对|
|价格与成本|hog 外三元、corn 玉米、meal 豆粕各367行，piglet 仔猪392行，sow 二元母猪151行|投入品价格还需料肉比、成活率、折旧等参数|
|新产能|news 重大事项86条，含000601投资建设。company 中泰化学94条|复核原公告规模、达产日、延期和取消|
|期限与基差|czce 郑商所247合约，basis 生意社56品种。daily 大商所直接请求受阻|郑商所按交割年月排序，检查成交量。原始基差为期减现，新增 spot_minus_near 和 spot_minus_dominant 为现减期。主力不一定是远月|
|开工检修|company、news 或 allnews 标记停复产、检修标题|需核实产线规模及天数，无法直接表示全行业开工率|
|机构关注|hold 新浪3295条，social 社保598条，reports 牧原215行。fund 基金持仓未确认|按公告可见日过滤，研报按日期、机构、标题去重后统计窗口覆盖|
|破产退出|risk 风险提示12条，含000610重整进展|标题只是线索。复核主体、受理、裁定和执行阶段，未覆盖全部非上市企业|

三个公告类别及个股检索可能重复，以网址去重。公告未命中不代表无事件。日表和快照均可能因第三方改版、限流或授权而缺失。
