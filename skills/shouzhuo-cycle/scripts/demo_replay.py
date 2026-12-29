"""Reproducible offline smoke test using fictional prices and signals."""

from pathlib import Path
from datetime import date, timedelta
import argparse, json, subprocess, sys
from feeds import HOME, table, read


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dir", type=Path, required=True)
    root = p.parse_args().dir
    root.mkdir(parents=True, exist_ok=False)
    config = json.loads((HOME / "assets/universe.json").read_text())
    facts = json.loads((HOME / "assets/demo.json").read_text())["metrics"]
    prices = []
    rows = []
    day = date(2024, 1, 22)
    while day <= date(2024, 5, 6):
        if day.weekday() < 5:
            prices.extend(
                dict(code=k, day=day, close=10, volume=100000, dividend=0) for k in config
            )
        day += timedelta(days=1)
    for d, m in [
        ("2024-01-31", dict(facts, risk_clear=1, history_ok=1)),
        ("2024-02-29", dict(pb_rank=55, product_rank=70)),
        ("2024-03-29", dict(pb_rank=80, margin_rank=85)),
        ("2024-04-30", dict(pb_rank=95, margin_rank=95)),
    ]:
        rows.extend(
            dict(
                code=next(iter(config)),
                period=d,
                known_at=d + " 15:00",
                field=k,
                value=v,
                source="demo-fiction",
            )
            for k, v in m.items()
        )
    table(root / "bars.csv", prices)
    table(root / "evidence.csv", rows)
    subprocess.run(
        [
            sys.executable,
            str(HOME / "scripts/pipeline.py"),
            "backtest",
            "--dir",
            str(root),
            "--out",
            str(root / "result"),
            "--start",
            "2024-01-22",
            "--end",
            "2024-05-06",
            "--demo",
            "--lot",
            "1",
            "--fee",
            "0",
            "--slippage",
            "0",
            "--mode",
            "strict",
        ],
        check=True,
    )
    trading = read(root / "result/strict-trades.csv")
    amounts = [int(r["side"]) * int(r["qty"]) for r in trading]
    if amounts != [375, -113, -150, -112]:
        raise RuntimeError(amounts)
    print("虚构路径验证通过，份额变化", amounts)


if __name__ == "__main__":
    main()
