"""One-change-at-a-time variants of the AutoStraddle replay (as_free_backtest.py).

Usage: python as_variants.py [--slip 0.5] [--set extra]
Pick on the tuning period (2024-11..2025-12) only; 2026 is the holdout. 1 lot (65), charges + slippage included.
"""
import argparse
import os
import sys
from datetime import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import as_free_backtest as B  # noqa: E402

ONE_AT_A_TIME = {
    "baseline (live rules)": {},
    "start 09:20": {"start": time(9, 20)}, "start 10:00": {"start": time(10, 0)},
    "start 10:30": {"start": time(10, 30)}, "start 11:00": {"start": time(11, 0)},
    "spot move 40": {"move": 40}, "spot move 90": {"move": 90}, "spot move 120": {"move": 120},
    "no spot-move exit": {"move": None},
    "trade loss -1300": {"trade_loss": -1300}, "no trade-loss stop": {"trade_loss": None},
    "premium stop 30%, no trade loss": {"trade_loss": None, "prem_stop": 0.3},
    "premium stop 50%, no trade loss": {"trade_loss": None, "prem_stop": 0.5},
    "day loss -1000": {"day_loss": -1000}, "day loss -4000": {"day_loss": -4000},
    "max 1 trade": {"max_trades": 1},
    "no trend-agreement filter": {"agree": False},
    "always straddle": {"legs": "both"},
    "always straddle, no filter": {"legs": "both", "agree": False},
    "expiry day only": {"expiry_only": True},
}


def score(tr):
    if tr.empty:
        return dict(n=0)
    tr = tr.assign(date=pd.to_datetime(tr["date"]))
    r = {}
    for name, m in (("tune", tr.date < "2026-01-01"), ("hold", tr.date >= "2026-01-01")):
        d = tr[m].groupby("date").net.sum()
        eq = d.cumsum()
        r[f"{name}_n"] = int(m.sum())
        r[f"{name}_net"] = round(d.sum())
        r[f"{name}_t"] = round(d.mean() / d.std() * np.sqrt(len(d)), 2) if len(d) > 2 else np.nan
        r[f"{name}_dd"] = round((eq - eq.cummax()).min())
    r["gross"] = round(tr.gross.sum())
    r["cost"] = round(tr.cost.sum())
    return r


def sweep(variants, data):
    rows = {k: score(B.run(v, data)) for k, v in variants.items()}
    return pd.DataFrame(rows).T


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--slip", type=float, default=0.5)
    a = ap.parse_args()
    B.SLIP = a.slip
    data = B.load_days()
    res = sweep(ONE_AT_A_TIME, data)
    pd.set_option("display.width", 200)
    print(f"slippage {a.slip} pt per side")
    print(res.to_string())
    res.to_csv(os.path.join(B.OUT, f"as_variants_slip{a.slip}.csv"))
