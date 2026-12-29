# 接口、覆盖范围及使用限制

## 采集步骤

从本目录执行以下命令。目录不可复用已有结果。使用现有季度快照时跳过第一行，核对截止日期，补充数据的 --dir 需要包含 ytd 文件的季度目录。历史研究给各采集器传同一个 --as-of 和 --quarter。以下示例按当前时间抓取。

```bash
python scripts/turns.py scan --fetch --dir local/quarters --out local/base
python scripts/enrich.py --dir local/quarters --out local/plus
python scripts/turns.py scan --panel local/base/panel.csv --context local/plus --out local/review
python scripts/turns.py turn 生猪 --panel local/base/panel.csv --context local/plus --out local/pig
```

检查 coverage.json、manifest.json 和 source_mode。网络或结构错误保留错误清单，进程返回 2。将 raw 复制到新目录且加 --cache 可复用成功响应。单个企业的科目缺失会减少可比数，零家有效时显示缺失。截止日为北京时间日终。用 --context 时校验研究日、报告期一致性。该参数给报告附加证据，不改变打分或模型频数。

| 数据 | 可用结果 | 边界 |
|---|---|---|
| [东方财富](https://data.eastmoney.com/bbsj/)资产负债表、现金流量表 | accounts.csv 各行业可比家数、当期/同期合计亿元、同比% | 购建长期资产支付的现金和经营现金流量净额均为 TTM。存货为期末账面余额。同期合计不为正时不算增速。按本期行业和两期均有效公司计算，未还原历史成分 |
| [国家统计局](https://www.stats.gov.cn/sj/zxfbhjd/)三类月报 | macro.csv 按报告期、公开时间、单位和原文列营业收入、营业成本、利润总额、PPI、工业增加值和产品产量 | 默认最近四期。累计同比与单月同比分别记录，扭亏等非数字保留缺口。工业行业与证券行业多对一，具体匹配见 enrich.py 的 GROUPS 和 PRODUCT。没有对应关系时留空 |
| [农业农村部](https://xmsyj.moa.gov.cn/jcyj/)畜产品和饲料周报 | hog.csv 每公斤生猪、仔猪、猪肉、玉米、豆粕和育肥猪配合饲料价格，以及生猪单价除玉米单价 | 目录自动发现新一期。部分原文请求返回 403。2026-10-29 到 12-17 八期来自公开原文核对存档，同一网址优先使用存档，发布时间保守设为当日 23:59。以采集日区别所属期。该价格比无法替代单头养殖利润 |
| 申万指数行情与历史成员 | sw_daily.csv、members.csv、可选 pb_proxy.csv | 已实现请求和离线测试。需另行验证账户权限及真实响应 |

2026-12-29 实测，5,588 家 A 股公司中资本开支有 5,496 家可比，经营现金流 5,532 家，账面存货 5,352 家。行业月报解析后有 1,876 条有效数值，45 个证券行业匹配到统计局宽行业营收或利润。月表的产品销售率和出口交货值未计为实物产量。

## 申万估值与成员

仅在本机通过环境变量 TUSHARE_TOKEN 提供本人授权。使用 HTTPS 请求，拒绝重定向。以下代码仅演示一级行业的调用，行业代码需按实际研究对象选择。

```bash
python scripts/sw.py 801010.SI --start 2015-01-01 --members l1 --out local/sw
```

[sw_daily](https://tushare.pro/document/2?doc_id=327) 逐年查询日线、成交额（万元）、PE、PB 及总市值（万元）。[index_member_all](https://tushare.pro/document/2?doc_id=335) 用 l1、l2、l3 指定层级，请求在列和已退出成分。达到单次 2,000 行上限即报错。返回的是供应商提供的成员区间，需用纳入、剔除日过滤，并核实历史分类版本。不会自动重写东方财富行业分类。只查估值时省略 --members。

只有在确认指数、ETF 的行业暴露和口径可比后，才显式加 --proxy 六位ETF代码，生成按月末最后可见交易日提取的 PB 代理。截止月份一律不提取，月末无有效 PB 留空。仅有历史日线不能证明当年已按相同数值公开，23:59 为假定时点。核查停牌缺日、指数方法、历史修订后才可作为 backtest 的 --evidence。不要据此自动通过 history_ok 或 risk_clear。

## 仍需补充

- 时点回测优先补历史指数成分权重、原始财报及勘误版本、退市与重整时间、行业全收益指数和历史估值。申万成分变更不能代替基金持仓。
- 行业盈利预测优先补供给、实物库存、售价与成本。生猪需能繁母猪月度连续值、MSY、仔猪数、出栏体重和全成本。种子需制种面积、可售库存、退货和实际销量。药材需分品种产区等级的价格、库存和采收量。油服需日费率、订单、开工率及资本开支指引。
- 严格版还缺主动基金历史仓位、行业成交额占全市场比例、研报覆盖和风险事件档案。授权导出后参考[历史指标格式](pipeline.md)接入。不得把未发布的估计值或宽行业数据直接作为细分行业的历史证据。
