---
name: shouzhuo-cycle
description: 查询中国周期行业价格、估值、企业困境和供需证据，执行守拙号周期定投研究规则。用于生猪养殖、粮食种子、中药材、焦煤、PVC 和白酒等行业的数据采集、ETF 历史回测、月度筛查、历史时点复盘、龙头比较、数据入口检索和分批投入预算演示。
---

# 守拙号

以用户指定的北京时间为截止时点。区分产业、研究指数和实际投资标的。用户只查询价格或来源时直接回答，省略打分。

1. 从本目录运行 `python scripts/query.py sources 关键词`。不填关键词列出全部入口。查看 [来源清单](references/sources.tsv) 的访问方式。优先原始发布机构，商业样本与官方总体数据分列。
2. 查历史价格用 `python scripts/query.py price 生猪 --as-of 2026-12-24T09:30 --last 3`。样本 [quotes.csv](assets/quotes.csv) 截至 2026 年 12 月中旬。核对所属期、公布日、规格、单位和链接。日期不带时间表示当天结束。最近一条即使停报也要显示。对今天的问题先查新发布或用户授权数据，旧截面只作历史参考。
3. 更新和导入见 [数据说明](references/data.md)。检查 [停报记录](assets/prices_gaps.csv)。将预测、数字化读图、机构样本和已发布实际值分开，缺值保留空白。禁止把事后修订值、未来成分股或未公告的财报用于历史当时的判断。
4. 做行业评估前阅读 [规则与口径](references/rules.md)。先核对产能退出、需求、企业生存能力，检查估值适用性。逐项写明数据所属期、首次可用时间和出处。只有汇总价格时只分析价格及缺项。
5. 在独立工作目录准备 JSON。以 [虚构样例](assets/demo.json) 为字段模板，清空示例值再填写。调用 `python scripts/score.py 快照文件`。实际数据须提供 evidence，逐项复查后才可设置 risk_clear 和 history_ok。不得把演示数据当成事实。详情见 [案例](references/cases.md)。
6. 输出截止时点、关键变化及证据、供需反证、缺失值和下次复核条件。达标时给出分项、原始分及预算比例的分母。指数与基金分列，账户资料缺失就不推算实际下单金额。仅供研究，不代下单，不声称有已验证胜率或三年收益保障。

## 批量研究与回测

- 做生猪、种子或药材研究时，先读[三行业教学](references/industries.md)。标明实物、财务分类、代表公司和交易工具的对应关系，逐一检查反证。多个农业行业须另查共同驱动与历史相关性。
- 操作前阅读[数据与回测手册](references/pipeline.md)。以下命令从本目录运行，输出另选可写工作目录。使用新目录保存每次快照。公开数据用 `python scripts/pipeline.py sync --dir 工作目录/快照`。授权的指标历史可通过 --feeds 追加。检查 coverage.json、universe-coverage.csv、reconcile.csv 及 manifest.json，获取失败要列出具体来源。
- 回测先核对四个代码日期交集，按用户区间运行 `python scripts/pipeline.py backtest --dir 工作目录/快照 --out 工作目录/结果 --start 起日 --end 止日 --rolling 36`。无网络时可用已有快照。仅测试工具时用 `python scripts/demo_replay.py --dir 工作目录/模拟`。
- 分开报告严格策略、对照和模拟。汇报有效区间、费用、成交数、平均仓位、收益、最大回撤、滚动窗口及缺失最多的字段。严格版无交易时标记无法评估，禁止以对照成绩顶替。用 strict-signals.csv 追查门槛与委托执行情况。若用户未授权定期运行，仅执行本次任务。
