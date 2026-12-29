# 数据入口

共 66 项。用浏览器页面搜索行业、指标或代码，也可在仓库根目录运行 `python cycle.py sources 焦煤`。

D1 行情 · D2 估值 · D3 财务 · D4 供需 · D5 价格成本 · D6 库存资本开支 · D7 关注度 · D8 企业风险 · D9 宏观 · D10 个人账户。

脚本项提供采集程序。其他条目供检索，部分需要账户、积分或商业授权。公开页面的可见范围和批量下载权限可能不同。

## 可运行的采集器

| 数据源 | 覆盖领域 | 入口 | 检索提示 |
|---|---|---|---|
| [国家统计局最新发布](https://www.stats.gov.cn/sj/zxfb/) | D4 D5 D6 D9 工业 生猪 焦煤 PVC | 脚本 | collect.py 采集生产资料旬报，工业利润与产能利用率须另查 |
| [塑价365](https://pla365.com/pvc/) | D5 PVC | 脚本 | pvc.py 现货与主连分开，未知首次发布时间 |
| 行业与行情批量采集 | D1 D3 D4 采集 回测 | 脚本 | sync 采集 ETF 行情分红、财报、产业数据并记录来源 |
| 行业可比财报 | D3 D6 资本开支 现金流 库存 | 脚本 | enrich 从东方财富两张财务表计算资本开支、经营现金流、账面存货 |
| [统计局月度工业数据](https://www.stats.gov.cn/sj/zxfbhjd/) | D4 D5 增加值 PPI 利润 | 脚本 | enrich 按发布时间抓取行业利润、出厂价格、增加值和主要产品产量 |
| [畜产品和饲料周报](https://xmsyj.moa.gov.cn/jcyj/) | D4 D5 生猪 豆粕 玉米 | 脚本 | enrich 采集日、生猪、仔猪、猪肉、玉米、豆粕、育肥猪配合饲料 |
| [中证指数日估值表](https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/autofile/indicator/931946indicator.xls) | D2 指数估值 股息率 | 脚本 | data build --csi 931946 可重复指定指数，依赖 xlrd。PE和股息率各两种口径 |
| [工业产能利用率](https://www.stats.gov.cn/sj/zxfbhjd/202610/t20261019_1965611.html) | D4 产能 | 脚本 | 季度实际值及同比百分点，区别有效产能 |
| [制造业采购经理指数](https://www.stats.gov.cn/sj/zxfbhjd/202611/t20261130_1965955.html) | D4 订单 库存 | 脚本 | 生产、新订单、产成品库存、在手订单等14项，扩散指数 |
| [房地产市场基本情况](https://www.stats.gov.cn/sj/zxfbhjd/202612/t20261215_1966081.html) | D4 房地产 建材 需求 | 脚本 | 房屋新开工、竣工、销售、待售、到位资金 |
| [固定资产投资](https://www.stats.gov.cn/sj/zxfbhjd/202612/t20261215_1966082.html) | D6 行业投资 | 脚本 | 分行业年初累计同比 |

## 公开查询与文档

| 数据源 | 覆盖领域 | 入口 | 检索提示 |
|---|---|---|---|
| [中证指数](https://www.csindex.com.cn/) | D1 D2 行情 估值 ETF | 官网 | 指数代码、编制方案、指数单张、样本权重、PB |
| [中证畜牧养殖 930707](https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/930707factsheet.pdf) | D1 D2 生猪 养殖 | 文档 | 基日 2011-12-31；516760 的基准 |
| [中证畜牧养殖产业 931946](https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/indices/detail/files/zh_CN/931946factsheet.pdf) | D1 D2 生猪 养殖 | 文档 | 基日 2021-12-31；含乳制品、肉制品 |
| [AKShare](https://akshare.akfamily.xyz/) | D1 D2 行情 ETF | 接口文档 | 基金净值、行业指数、历史行情 |
| [BaoStock](http://baostock.com/) | D1 D2 行情 | 接口文档 | 股票行情、复权、财务 |
| [东方财富](https://fund.eastmoney.com/) | D1 D7 基金 | 网页 | 基金公告、份额、持仓、跟踪标的 |
| [上交所](https://www.sse.com.cn/) | D1 D3 D7 D8 企业 | 官网 | ETF公告、停复牌、财报、退市 |
| [深交所](https://www.szse.cn/) | D1 D3 D7 D8 企业 | 官网 | 基金公告、上市状态、风险警示 |
| [巨潮资讯](https://www.cninfo.com.cn/) | D3 D6 D7 D8 全行业 | 官网 | 年度报告、分部成本、资本开支、重整、关停、投产、基金中报 |
| [全国企业破产重整案件信息网](https://pccz.court.gov.cn/) | D3 D8 企业 | 官网 | 破产清算、重整进展、债权人会议 |
| [国家数据](https://data.stats.gov.cn/) | D4 D6 D9 全行业 | 官网 | 分行业产量、库存、累计营业收入、利润、PPI、PMI |
| [农业农村部](https://www.moa.gov.cn/) | D4 D5 生猪 种子 | 官网 | 能繁母猪、仔猪、种业、播种面积 |
| [畜牧兽医局](https://xmsyj.moa.gov.cn/) | D4 D5 生猪 | 官网 | 生猪产品数据、规模场、价格、饲料 |
| [国家发改委](https://www.ndrc.gov.cn/) | D4 D5 生猪 焦煤 | 官网 | 猪粮比、养殖成本、煤炭运行 |
| [海关统计](http://stats.customs.gov.cn/) | D4 D6 焦煤 PVC 生猪 种子 | 官网 | 分商品进出口，核对 HS 编码、净重、统计月 |
| [商务部商品价格](https://price.mofcom.gov.cn/) | D4 D5 PVC 焦煤 白酒 | 官网 | 供需、产品市场监测 |
| [工信部](https://www.miit.gov.cn/) | D4 D6 焦煤 PVC | 官网 | 产能置换、淘汰、产线建设 |
| [大商所](https://www.dce.com.cn/) | D5 D6 生猪 焦煤 PVC | 官网 | LH、JM、V 分合约行情及仓单 |
| [上期所](https://www.shfe.com.cn/) | D5 D6 铜 | 官网 | 分合约行情、库存周报 |
| [中国种子协会](https://www.seedchina.com.cn/) | D4 D6 种子 | 官网 | 制种面积、可供种量、库存、审定 |
| [中国酒业协会](https://www.cada.cc/) | D4 D6 白酒 | 官网 | 动销、行业运行、渠道调研 |
| [中国人民银行](https://www.pbc.gov.cn/) | D9 宏观 | 官网 | 社融、M1、M2、利率 |
| [FRED](https://fred.stlouisfed.org/) | D9 宏观 | 官网 | 美国实际利率 DFII10、广义美元 DTWEXBGS |
| [全国农技中心](https://natesc.agri.cn/) | D4 D6 种子 | 官网 | 供需形势、制种、品种推广 |
| [上海航运交易所](https://www.sse.net.cn/) | D4 D6 航运 | 官网 | 运价、集装箱指数 |
| [交通运输部](https://www.mot.gov.cn/) | D4 D6 航运 | 官网 | 吞吐量、货运量 |
| [中钢协](https://www.chinaisa.org.cn/) | D4 D6 钢铁 焦煤 | 官网 | 重点钢企日均产量、旬末库存 |
| [研报中心](https://data.eastmoney.com/report/) | D7 研报 | 网页 | 行业周报、研报数量、报告原始发布日期 |
| [农业农村部 CASDE](https://scs.moa.gov.cn/jcyj/) | D4 粮食种子 玉米 | 官网 | 中国玉米供需平衡表 种子用量 估计与预测 |
| [药通网](https://www.yt1998.com/) | D5 中药材 亳州 | 网页 | 亳州中药材价格大盘指数 地区周报 |
| [东方财富财报](https://data.eastmoney.com/bbsj/) | D3 业绩报表 | 网页 | 业绩报表 归母净利润 行业分类 |
| [五部门生猪产品信息](https://www.moa.gov.cn/ztzl/szcpxx/jdsj/) | D4 生猪 定点屠宰 进出口 | 网页 | 按年度和月份查原表，部分月份限流，内置10月核实值 |
| [商务部指数中心](https://cif.mofcom.gov.cn/cif/html/indexCenter/index.html) | D5 药材 指数 | 网页 | 特色商品及中药材指数交叉查证 |

## 按权限查询

| 数据源 | 覆盖领域 | 入口 | 检索提示 |
|---|---|---|---|
| [Tushare Pro](https://tushare.pro/document/2?doc_id=32) | D1 D2 D3 行情 财报 | 令牌 | daily_basic、PB、PE、股息、市值、财务报表 |
| [申万历史成分](https://tushare.pro/document/1?doc_id=335) | D1 D3 行业 | 令牌 | index_member_all 纳入和剔除日，含历史成员 |
| [上海钢联](https://www.mysteel.com/) | D4 D5 D6 生猪 焦煤 钢铁 | 授权 | 铁水、焦煤库存、开工率、体重、利润 |
| [卓创资讯](https://www.sci99.com/) | D4 D5 D6 生猪 PVC | 授权 | 产量、成本、养殖利润、样本存栏 |
| [隆众资讯](https://www.oilchem.net/) | D4 D5 D6 PVC | 授权 | 电石法、乙烯法利润、氯碱综合利润、库存 |
| [上海有色网](https://www.smm.cn/) | D5 D6 铜 | 授权 | 现货、产量、社会库存 |
| [Wind](https://www.wind.com.cn/) | D1 D2 D3 D7 金融 | 授权 | 历史估值、基金超配、分析师预期 |
| [Choice](https://choice.eastmoney.com/) | D1 D2 D3 D7 金融 | 授权 | 历史行业分类、研报、盈利预测 |
| [同花顺 iFinD](https://www.51ifind.com/) | D1 D2 D3 D7 金融 | 授权 | 金融终端、基金持仓、行业数据 |
| [CSMAR](https://www.gtarsc.com/) | D1 D3 学术 | 授权 | 财务、上市状态、退市和股本 |
| [RESSET](https://www.resset.com/) | D1 D3 学术 | 授权 | 学术行情及财务面板 |
| [涌益咨询](https://m.yongyizixun888.com/) | D4 D5 D6 生猪 | 授权 | 母猪样本、体重、二次育肥、冻品 |
| [汾渭能源](https://www.sxcoal.com/) | D4 D5 D6 焦煤 | 授权 | 产地库存、进口通关、洗煤厂 |
| [百川盈孚](https://www.baiinfo.com/) | D4 D5 D6 PVC | 授权 | 装置动态、产能、检修 |
| [Clarksons](https://www.clarksons.net/) | D4 D6 航运 | 授权 | 订单簿、运力、交付 |
| [百度指数](https://index.baidu.com/) | D7 情绪 | 授权 | 行业搜索量、关键词热度 |
| [北航图书馆 CSMAR 说明](https://lib.buaa.edu.cn/db/detail?id=244) | D1 D3 金融 | 授权 | 查试用期限及允许用途，不能假定有持续权限 |
| [申万指数日行情](https://tushare.pro/document/2?doc_id=327) | D1 D2 申万 PB PE | 令牌 | sw_daily 历史指数收盘、PB、PE、成交额、市值，账户权限待验证 |
| [基金持仓明细](https://tushare.pro/document/2?doc_id=121) | D7 主动基金 | 令牌 | fund_portfolio 基金代码、股票、公告日、截止日、市值，尚未实连 |
| [券商盈利预测](https://tushare.pro/document/2?doc_id=292) | D7 研报关注度 | 令牌 | report_rc 研报日期、机构、预测期，跨期去重，仅是研究热度代理 |
| [指数权重变更](https://tushare.pro/document/2?doc_id=96) | D1 成分 权重 | 令牌 | index_weight 交易日、指数、成分及权重，尚未实连 |

## 本地账本

| 数据源 | 覆盖领域 | 入口 | 检索提示 |
|---|---|---|---|
| 本地账本 | D10 账户 | 本地 | 日期、交易、股数、费用、出入金、分红、账户净值，禁止提交 |
