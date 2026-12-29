# 免费历史估值和中国农业供需

仓库根目录示例。独立使用时把 python cycle.py free 换成 python scripts/free_history.py，把 python cycle.py data 换成 python scripts/warehouse.py。

```bash
python -m pip install akshare==1.20.98
python cycle.py free --db local/history.sqlite --out local/run1
python cycle.py data find 玉米 库存消费比 --db local/history.sqlite --limit 5
python cycle.py data find 002714 市净率 --dataset em_daily --db local/history.sqlite
```

仅取供需加 --mode supply，无需第三方库。只取股票可加 --mode stocks --symbols 002714 300498 。更新沿用数据库，另选空的新输出路径。manifest.json 逐源记录成功或失败，失败时退出码非零。coverage.csv 的 internal_gaps 仅统计首尾之间缺年或缺月。

- baidu_sample 为百度股市通近十年采样，em_daily 为东方财富日表，各取每月最后有效值。日期以源返回为准，当前月未完结。负 PE 保留。pairs.csv 是六组固定样本对照，仅两值同日且均为正时计算算术平均。存在事后选样偏差，不能作行业指数、行业估值分位或严格回测输入。中药上市公司也不能代表药材原料。
- usda_cn 为 USDA FAS PSD 中国市场年度数据。period 的 1 月 1 日仅表示年度标签，原单位保留。库存消费比为同品种同年度同单位期末库存除以国内总消费（无该字段时采用国内消费）乘100。消费不为正则留空。库存零值需核实是否未统计。只统计有数据的年度。生猪头数和猪肉重量分开。农业供需不能直接推断种企库存。
- 数据为下载时的修订快照，近期年度含估计或预测。known_at 取本次采集时间，不能当作历史首发时间。按历史日期查询早于下载时点的快照会返回空。不要将未来修订倒灌回测。
