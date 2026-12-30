# 守拙号 · 周期行业研究

## 行业估值

[打开行业估值](https://paoshou-china.github.io/shouzhuo-cycle/valuation.html) · 2026-12-29 独立快照，未接入周期研究的每日更新。支持 ETF 和市值前两名公司对比、五年走势及 CSV 导出。双低指 PB 与 CAPE 五年分位均不超过 20%。需求初筛依据季度营收，未剔除价格因素。ETF 指标按 2026 年三季度末披露的前十大持仓估算。

## 交互看板

[打开守拙号](https://paoshou-china.github.io/shouzhuo-cycle/) · [检查每日运行记录](https://github.com/PaoShou-China/shouzhuo-cycle/actions/workflows/daily.yml)

首页最多列三条待验证线索。先看每日变化，点行业看确认窗口、风险、盈利弹性、ETF 代理与当季营收前两家公司。也可直接搜生猪、粮食种子、中药材、PVC 或公司代码。展开行业表后可按未来一年经营反转估计排序、导出 CSV。确认条件是未来四个季末中连续两季净利率同比改善。点击「有一年预测」可查看低于或等于基准的行业，搜索覆盖全部行业。预测窗口随研究日滚动。

PB、PE 各自比较此前连续 120 个月。历史不足时只显示覆盖月数。早期行业按 2021 年分类回溯，存在幸存者偏差。详见[估值说明](skills/shouzhuo-cycle/references/universe.md)及[筛选与验证](skills/shouzhuo-cycle/references/radar.md)。

每天北京时间 21:37 计划启动采集，完成后自动发布。页面自动选取站点和主分支中日期较新的快照。行情日、财报期、更新日分别显示，周末与节假日可能沿用上一交易日。自选只保存在浏览器中。

每日脚本按披露期切换季度，重新计算市净率、盈利修复筛选、历史类比和滚动检验。退市信息暂缺时注明审计日期。完整模型更新失败但取得新行情时，同一财季内可用上次财务模型重算估值与筛选，并标注模型日期，停用旧周线。缺失核心指标、日期倒退或覆盖不足时不发布。较早的公开财报分页使用 Actions 缓存，最近两季重新抓取。公司行情与数据库留在临时目录。

运行测试用 `python -m unittest discover -s tests` 与 `node tests/dashboard.js`。

本地复现可用 `python daily.py`。离线归档可用 `python dashboard.py local/release6/2026-12-29`，将参数替换为包含 done.json 的目录，打开 local/dashboard/Shouzhuo.html。

[历史覆盖核验](examples/2026-12-29/radar/vintage.csv) · [仓单状态](examples/2026-12-29/radar/receipts.csv) · [代表股周线](examples/2026-12-29/radar/representatives.csv)

[跨行业反转筛查、滚动检验与组合模拟](skills/shouzhuo-cycle/references/radar.md) · [滚动结果](examples/2026-12-29/radar/evaluation.csv)

[全市场月度估值](skills/shouzhuo-cycle/references/universe.md) · [覆盖审计](examples/2026-12-29/universe/coverage.csv) · [六行业截面](examples/2026-12-29/universe/watch.csv)

[免费历史估值与中国农业供需](skills/shouzhuo-cycle/references/free.md) · [实测覆盖](examples/2026-12-29/free-coverage.csv)

[十类数据采集命令、实测结果与剩余缺口](skills/shouzhuo-cycle/references/bridge.md)

查询生猪、焦煤和 PVC 的历史报价，查找产业数据，按当时可见的证据检验周期定投条件。适合月度复盘和研究，不接券商账户。

[66 个数据入口](SOURCES.md) · [Skill](skills/shouzhuo-cycle/SKILL.md) · [六个案例](skills/shouzhuo-cycle/references/cases.md) · [规则与口径](skills/shouzhuo-cycle/references/rules.md) · [原始报价表](skills/shouzhuo-cycle/assets/quotes.csv)

## 产业数据库与字段检索

[数据库说明](skills/shouzhuo-cycle/references/warehouse.md) · [100 个指标](examples/2026-12-29/warehouse/dictionary.csv) · [22 项评分口径](skills/shouzhuo-cycle/references/metrics.tsv) · [三只 ETF 缺口](examples/2026-12-29/warehouse/gaps.csv)

2026-12-29 研究快照有 15 个数据集、3,092 个对象指标组合和 22,768 条观测，包含财务面板与公开行业指标。月度和季度覆盖长度各不相同。中证估值只覆盖 7 个指数各 20 个交易日。严格版只接受通过口径与时点检查的交易证据。

[生猪](examples/2026-12-29/warehouse/hog.md) · [种子](examples/2026-12-29/warehouse/seed.md) · [药材](examples/2026-12-29/warehouse/herb.md) · [水泥](examples/2026-12-29/warehouse/cement.md)

```bash
python cycle.py data build --public --panel skills/shouzhuo-cycle/assets/reversal/panel.csv --out local/indicators --db local/industry.sqlite
python cycle.py data catalog 产能利用率
python cycle.py data find 玉米 种子用量 --limit 4
python cycle.py turn 水泥 --panel skills/shouzhuo-cycle/assets/reversal/panel.csv --warehouse local/industry.sqlite --out local/cement
```

上例以教学面板演示。完整更新还需重新执行 scan、enrich，把新面板和补充目录分别通过 --panel 和 --plus 导入。选用 --csi 时需另装 xlrd。带日末时间戳的截面须在相应时间之后查询。

## 给扫描报告补充财务与产业证据

[接口与缺口](skills/shouzhuo-cycle/references/connectors.md) · [全行业财务](examples/2026-12-29/supplement/accounts.csv) · [交叉核对](examples/2026-12-29/supplement/context.csv) · [扫描示例](examples/2026-12-29/supplement/scan.md) · [养殖业示例](examples/2026-12-29/supplement/hog.md)

从最近一次 scan --fetch 生成的季度原始目录执行 enrich。也可以用以下离线示例先核对 2026-12-29 的月报、周报与季度财务。新增证据单列展示，保留原模型的筛选门槛。

```bash
python cycle.py turn 油服工程 --panel skills/shouzhuo-cycle/assets/reversal/panel.csv --context examples/2026-12-29/supplement --out local/oil-check
python cycle.py enrich --dir local/quarters --out local/plus
python cycle.py scan --panel local/fresh/panel.csv --context local/plus --out local/checked-screen
```

第二、三行需先执行下节联网采集。申万指数行情和成分接口需本机授权，当前仅完成离线响应测试。

## 一年内哪些行业值得跟踪，拐点后能修复多少

[全行业扫描](examples/2026-12-29/report.md) · [全部分组数据](examples/2026-12-29/screen.csv) · [油服工程](examples/2026-12-29/oil/report.md) · [生猪](examples/2026-12-29/pig.md) · [粮食种子](examples/2026-12-29/grain.md) · [中药材](examples/2026-12-29/herbs.md) · [方法及命令](skills/shouzhuo-cycle/references/reversal.md)

以下两条命令可以离线复现 2026-12-29 的财报筛查。第三条联网更新，对过去 32 季原始财报逐期计算，每次只用当时及之前 20 季报告期的数据。原始披露版本仍可能存在事后修订。

```bash
python cycle.py scan --panel skills/shouzhuo-cycle/assets/reversal/panel.csv --out local/screen
python cycle.py turn 油服工程 --panel local/screen/panel.csv --out local/oil
python cycle.py scan --fetch --periods 32 --dir local/quarters --out local/fresh
```

本次 128 个具名行业和未分类组中，油服工程通过优先复核门槛。20 季与 16 季筛选结果不一致。按季滚动复核，未来四季内盈利反转的行业季度样本占比，优先组为 29/66，其余低位组为 117/441。详见[历史逐项检查](examples/2026-12-29/diagnostics.csv)。窗口有重叠，命中率不表示交易收益或单个行业的未来概率。

## 行业采集与历史回测

[三行业教学](skills/shouzhuo-cycle/references/industries.md) · [采集和回测手册](skills/shouzhuo-cycle/references/pipeline.md) · [2026-12-28 结果](examples/2026-12-28) · [指标缺口](examples/2026-12-28/missing.csv)

```bash
python skills/shouzhuo-cycle/scripts/demo_replay.py --dir local/demo
python cycle.py sync --dir local/snapshot --quarter 2026-09-30 --as-of 2026-12-28
python cycle.py backtest --dir local/snapshot --out local/real --start 2023-08-18 --end 2026-12-28 --rolling 36
```

第一行离线验证分批退出，后两行采集和回测。更新时另选空目录。2026 年三季度财务截面覆盖 5,588 家 A 股公司，128 个具名行业及未分类组。另有 6 家公司三表、4 只 ETF 行情及 3 个产业的公开观测。随库提供汇总、输入哈希与窗口结果，原始行情保留在本地。实际重新下载可能受修订及接口变化影响。

| 814 个共同交易日 | 成交笔数 | 累计收益 | 最大回撤 | 平均仓位 |
|---|---:|---:|---:|---:|
| 严格版 | 0 | 无法评价 | — | 0% |
| 回撤买入 | 31 | −11.58% | 17.46% | 57.00% |
| 十期定投 | 30 | −12.72% | 23.38% | 77.16% |
| 一次持有 | 3 | −16.79% | 23.47% | 87.90% |
| 沪深 300 ETF | 1 | +9.96% | 21.03% | 95.53% |

缺少时点可核实的长期估值、机构关注度和供需历史，严格版最高加权覆盖 18%，低于 95% 门槛。其余四行是对照实验。基金只能近似表达行业，不能用对照结果证明严格版胜率。

## 30 秒试跑

在根目录使用 Python 3.10 或更高版本。离线查询、评分和测试仅依赖标准库。Windows 可用 py -3 替代 python。

```bash
python cycle.py sources 生猪
python cycle.py price 生猪 --as-of 2026-12-24T09:29
python cycle.py price 焦煤 --as-of 2026-12-24 --last 2
python cycle.py price PVC --as-of 2026-01-14 --last 2
python cycle.py score
python -m unittest discover -s tests -v
```

| 想解决的问题 | 入口 | 结果 |
|---|---|---|
| 在哪个网站查产能或研报 | [数据目录](SOURCES.md) | 来源、权限、指标关键词 |
| 某天能看到哪期价格 | `price` | 期末、北京时间、规格、单位、原文 |
| 能否通过行业筛选 | `score 快照.json` | 6 项分解、覆盖率、否决原因、行业预算上限 |
| 如何追加历史 | [数据说明](skills/shouzhuo-cycle/references/data.md) | 下载、缺口检查、导入和复核 |
| 如何让智能体复用 | [技能目录](skills/shouzhuo-cycle) | 将整个 shouzhuo-cycle 子目录放到支持 SKILL.md 的环境中，保留所有相对路径 |

## 案例索引

1. 外三元价格在 09:29 与 09:30 从 9.7 变为 9.8 元/千克，区别在报告发布时间。
2. 主焦煤连续两期 2150 元/吨，仍需供需验证。
3. PVC 被移出统计清单，区分停报、零价格和旧报价。
4. 区分养殖指数 930707、931946 与基金 516760。
5. 虚构行业 80 分对应预定行业预算的一半。按 5 万元样例核算本期额度。
6. 移除一项核心供需数据，已知 76 分仍不能增加预算。

[运行步骤和逐例解释](skills/shouzhuo-cycle/references/cases.md)

## 数据范围与限制

- 国家统计局流通领域旬报覆盖 2025 年 1 月上旬至 2026 年 12 月中旬，67 期、3350 条有效报价。另记 33 个 PVC 空值及 4 个节假日未发布旬期。查询要求给出截止时间，返回样本中最后可见的记录，不保证覆盖查询日的最新市场状况。
- 66 项目录包含可执行采集器和人工查询入口，部分历史指标需另接授权数据。网页结构和访问限制可能变化。PVC 第三方数据未随库分发。
- `score` 读取 22 个预先核实的指标，省略输入文件时只使用[模拟快照](skills/shouzhuo-cycle/assets/demo.json)。不要将样例中的假设填入实盘。程序未自动采齐完整财务和供需指标，行业分数不能证明预期收益、三年胜率或回撤上限。
- 本地命令不注册定时任务，不保存账号、个人仓位和商业研报。请按来源许可使用。更改来源表后执行 `python tools/catalog.py` 重新生成目录。

## 追加到本地数据库

```bash
python cycle.py import
python cycle.py collect --output updated.csv
# 检查 updated_gaps.csv 后再执行后两步
python cycle.py import updated.csv
python cycle.py price 焦煤 --as-of 2026-12-28 --db sector.sqlite
```

`python cycle.py pvc` 单独导出第三方参考 CSV。若目标文件存在，先更名留存。命令在本地写入，禁止提交密钥和受限数据。
