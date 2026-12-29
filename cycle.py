"""Short entry point for the bundled skill. Run python cycle.py --help."""

import sys
from pathlib import Path
import runpy

BASE = Path(__file__).resolve().parent / "skills/shouzhuo-cycle"
ENTRY = {
    "radar": "radar",
    "universe": "universe",
    "free": "free_history",
    "bridge": "bridge",
    "data": "warehouse",
    "enrich": "enrich",
    "sw": "sw",
    "scan": "turns",
    "turn": "turns",
    "backtest": "pipeline",
    "sync": "pipeline",
    "sources": "query",
    "price": "query",
    "score": "score",
    "collect": "collect",
    "pvc": "pvc",
    "import": "database",
}
if __name__ == "__main__":
    op = sys.argv[1] if len(sys.argv) > 1 else "-h"
    if op not in ENTRY:
        print(
            "用法 python cycle.py <操作>\n"
            "radar --help                    跨行业反转研究及历史检验\n"
            "universe --help                 全市场分行业月度估值\n"
            "free --help                     免费估值和中国供需历史库\n"
            "bridge --help                  产业缺口接口与公告检索\n"
            "data build | catalog | find      产业数据库、字段目录和时点查询\n"
            "enrich --dir 季度目录 --out 目录    行业资本开支、存货和月度证据\n"
            "sw 指数代码 --out 目录              申万估值与历史成分（需授权）\n"
            "scan --fetch --out 目录            全行业未来四季度盈利修复筛查\n"
            "turn 行业 --out 目录               转折窗口、利润及估值情景\n"
            "sync [--only market]               行情、行业与全市场财务快照\n"
            "backtest --start 日期 --end 日期    月末信号、日度回测、滚动统计\n"
            "sources [关键词]                    数据源目录\n"
            "price 关键词 --as-of 日期 [--last N]  统计局历史报价\n"
            "score [快照.json]                   行业打分，默认虚构演示\n"
            "collect [--output updated.csv]      下载近期统计局旬报\n"
            "pvc                                另取第三方参考行情\n"
            "import [文件.csv ...]               导入 sector.sqlite，默认离线样本"
        )
        sys.exit(0 if op in ("-h", "--help") else 2)
    sys.path.insert(0, str(BASE / "scripts"))
    if ENTRY[op] not in ("query", "pipeline", "turns"):
        sys.argv.pop(1)
    if len(sys.argv) == 1 and op in ("score", "import"):
        sys.argv.append(str(BASE / "assets" / ("quotes.csv" if op == "import" else "demo.json")))
    runpy.run_path(str(BASE / "scripts" / (ENTRY[op] + ".py")), run_name="__main__")
