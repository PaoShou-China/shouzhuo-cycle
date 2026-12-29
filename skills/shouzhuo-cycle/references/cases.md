# 六个可以复核的案例

扩展阅读见[三行业教学与真实行情对照](industries.md)和[采集回测手册](pipeline.md)。
在技能文件夹执行。前三例取自样本行的国家统计局原表。第四例核对指数单张。后两例只验证策略算术。

## 1. 生猪价格在发布前后有何区别？

```bash
python scripts/query.py price 生猪 --as-of 2026-12-24T09:29
python scripts/query.py price 生猪 --as-of 2026-12-24T09:30
```

北京时间 09:29 最后可见的是[上旬的 9.7 元/千克](https://www.stats.gov.cn/sj/zxfb/202612/t20261214_1966062.html)，一分钟后可见[中旬的 9.8 元/千克](https://www.stats.gov.cn/sj/zxfb/202612/t20261223_1966146.html)。前一天收盘时不得使用中旬价格。价格改变不足以判断母猪去化。

## 2. 焦煤两期价格相同能证明行业见底吗？

```bash
python scripts/query.py price 焦煤 --as-of 2026-12-24 --last 2
python scripts/query.py sources 焦煤
```

上旬和中旬主焦煤均为 2150 元/吨。去查炼焦煤净进口、铁水和钢厂库存，核对是否因需求萎缩而被动积库。仅有两次报价时不计算行业总分。

## 3. PVC 的价格为什么为空？

```bash
python scripts/query.py price PVC --as-of 2026-01-14 --last 2
```

[2025 年 12 月下旬](https://www.stats.gov.cn/sj/zxfb/202601/t20260104_1962240.html)为 4483 元/吨。[下一期清单变更](https://www.stats.gov.cn/sj/zxfb/202601/t20260113_1962302.html)后为空。禁止按零计算跌幅，也不能沿用旧价。若改用 SG-5 基准价，应单列来源和样本期。

## 4. 养殖 ETF 的十年历史怎么处理？

```bash
python scripts/query.py sources 养殖
```

[516760 基金资料](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2026-12-25/516760_20261225_KYRN.pdf)显示基准为中证畜牧养殖指数 930707。931946 为中证畜牧养殖产业指数，基日 2021 年末。不能将前者的历史价格称为后者的十年交易记录。

## 5. 模拟行业得 80 分，本月能投入多少？

```bash
python scripts/score.py assets/demo.json
```

虚构重资产行业得分 15 + 21 + 12 + 13 + 11 + 8 = 80，覆盖 100%。行业预算 5 万元时本轮累计上限 2.5 万元。假设已投入 2 万元，PB 分位为 8%，本期基础额度 5000 × 1.25 = 6250 元。受累计上限限制，最多模拟新增 5000 元。尚需通过账户回撤和组合限额。

## 6. 如果供需数据丢失呢？

```bash
python -c "import json,sys;sys.path.insert(0,'scripts');from score import evaluate;d=json.load(open('assets/demo.json',encoding='utf8'));d['metrics']['demand_minus_supply']=None;print(evaluate(d))"
```

此时已知分 76，数据覆盖 96%，但核心供需差缺失，新增预算上限为 0。不要把剩余分数重新归一化。
