# 守拙号 · 周期行业研究

查询生猪、焦煤和 PVC 的历史报价，查找产业数据，按当时可见的证据检验周期定投条件。适合月度复盘和研究，不接券商账户。

[48 个数据入口](SOURCES.md) · [Skill](skills/shouzhuo-cycle/SKILL.md) · [六个案例](skills/shouzhuo-cycle/references/cases.md) · [规则与口径](skills/shouzhuo-cycle/references/rules.md) · [原始报价表](skills/shouzhuo-cycle/assets/quotes.csv)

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
- 48 项目录中，两个程序能直接抓取指定网页。其他入口需自行查询或按权限接入。网页结构和访问限制可能变化。PVC 第三方数据未随库分发。
- `score` 读取 23 个预先核实的指标，省略输入文件时只使用[模拟快照](skills/shouzhuo-cycle/assets/demo.json)。不要将样例中的假设填入实盘。程序未自动采齐完整财务和供需指标，行业分数不能证明预期收益、三年胜率或回撤上限。
- 默认不开定时任务，不保存账号、个人仓位和商业研报。请按来源许可使用。更改来源表后执行 `python tools/catalog.py` 重新生成目录。

## 追加到本地数据库

```bash
python cycle.py import
python cycle.py collect --output updated.csv
# 检查 updated_gaps.csv 后再执行后两步
python cycle.py import updated.csv
python cycle.py price 焦煤 --as-of 2026-12-28 --db sector.sqlite
```

`python cycle.py pvc` 单独导出第三方参考 CSV。若目标文件存在，先更名留存。命令在本地写入，禁止提交密钥和受限数据。
