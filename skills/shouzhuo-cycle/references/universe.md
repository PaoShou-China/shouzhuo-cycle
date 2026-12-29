# 全市场月度行业估值

从仓库根目录运行。独立使用时将 python cycle.py bridge 和 python cycle.py universe 分别换成 python scripts/bridge.py 和 python scripts/universe.py。

```bash
python -m pip install akshare==1.20.98 requests
python cycle.py bridge history sz --day 2026-12-28 --out local/class1
python cycle.py universe --bridge local/class1 --out local/month1
```

日期取沪深300历史估值表的每月采样日，也可用 --calendar 指定仅含 day 列的 ISO 日期 CSV，每月一行。按日请求东方财富 RPT_VALUEANALYSIS_DET，分页核对日期、总数和代码唯一性。相同输出目录重用 raw 并重建派生表，--offline 仅使用缓存。missing.json 列出缺日，非空时退出码为1。更新请用新目录保留旧快照。

## 字段与边界

- universe.sqlite 的 stock 表按 day、code 查询原始 PB_MRQ、PE_TTM、申万行业和下载时间。sector 表与 sectors.csv 按证券当日最近一次已生效的行业归属聚合。无归属只留在 stock。coverage.csv 记录各日总数和成功分类数。
- 分类按行业代码前2、4、6位分组。2021-07-30 作为此样本分类切换点，重新累计历史，早期仅保留代码。名称参考 Data-Copilot 的 SW2021_industry_L1/L2/L3 字典，未匹配名称留空。当前分类版本回溯和修订会影响历史结果。
- n 是证券数。pb、pe 各取正值中位数，below_book_pct 为正 PB 中低于1的比例。negative_pe_pct 为非零 PE 中负值比例，仅作为亏损代理。positive_pb、positive_pe、nonzero_pe 提供分母核对。
- 至少5家正PB且此前连续120个月满足同样条件才报告历史分位。pb_percentile 为此前低于本期的比例，同值计半。pb_to_prior_median_pct 为历史中位PB除以当前中位PB减一的百分数。该项仅衡量估值距离，不能直接解释为预期收益。2026年12月截至28日，尚未收月。
- 深市退市表中上市日不晚于截面、终止日晚于截面的证券数为 sz_later_delisted，实际匹配量为 sz_present。停牌、代码变化、源缺失均可造成差距。此项仅用于审计，不参与筛选。历史截面明显遗漏部分退市证券，不能据此声称已消除幸存者偏差。该库仅作研究，未写入严格回测。
- 最新一级行业在 latest.csv。六个关注行业在 watch.csv。氯碱覆盖PVC相关企业，中药为上市公司分类。两者均不能直接代表商品现货价格。


## 看板十年分位与数据限制

- 看板与 radar 的最新估值取行情当月之前连续 120 个自然月，严格剔除当月，重复月拒绝，缺月不外推。PB 和 PE 各按正值公司中位数计算，独立要求当期和各历史月不少于 5 家。当期有效但历史不足时显示实际月数。分位为低于本期的月数加相等月数的一半，再除以 120。负 PE 占比是截面比例。
- 2018 年起采用东方财富月度截面。2021 年 7 月之前的行业归属以 2021-07-30 分类重建，和当日匹配不到的历史企业不进入比较。2016 年 12 月至 2017 年 12 月用百度股市通「全部」历史的各月最后可得采样，采样日期未必恰好月末。该段候选证券为 2018 年 1 月与分类切换日都有记录、行业至少五家的交集。来源及成分切换会带来偏差，不能声称使用当时可知的行业成分。
- history/collect.py 读取 history/cohort.json，取正值后按月汇总。仓库只使用行业中位数和有效家数，保存在技能目录 assets/early.json。上市年限、亏损、退市和接口缺样导致覆盖差异。月度图不跨缺失月连线。
- 旧分类桥接仅用于最新描述和低估值交集。原始 universe.sqlite 仍在分类切换时重新累计，历史训练不读取回溯估值。历史预测和个人回测不可用桥接数据模拟当时选股。
