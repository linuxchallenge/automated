"""Grid search for the positional 'as' straddle (np_free_backtest.py). Picks on 2024-25 expiries only; 2026 is the holdout.

Usage: python np_tune.py [--stage 1|2] [--workers 4]
Stage 1: entry time x boundary factor x stop x expiry-day exit x hedge width (live OI-ratio leg choice).
Stage 2: around the stage-1 pick: legs (ratio / both) x OTM offset x hedge time.
Stage 3: positional fr: entry time x strike distance (mult x straddle) x boundary x stop x expiry exit x hedge.
Writes ml_data/np_tune_stage<N>.csv (one row per setting: tune/holdout net, t, worst expiry, drawdown).
"""
import argparse
import itertools
import os
import sys
from datetime import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import as_free_backtest as B  # noqa: E402
import np_free_backtest as N  # noqa: E402

DATA = EXPIRIES = None


def score(tr):
    r = {}
    tr = tr.assign(expiry=pd.to_datetime(tr.expiry))
    e_all = tr.groupby("expiry").net.sum().reindex(EXPIRIES, fill_value=0)
    for name, m in (("tune", e_all.index < "2026-01-01"), ("hold", e_all.index >= "2026-01-01")):
        e = e_all[m]
        eq = e.cumsum()
        r.update({f"{name}_net": e.sum(), f"{name}_t": e.mean() / e.std() * np.sqrt(len(e)) if e.std() > 0 else 0,
                  f"{name}_worst": e.min(), f"{name}_dd": (eq - eq.cummax()).min(), f"{name}_win": (e > 0).mean()})
    r["trades"] = len(tr)
    return r


def init():
    global DATA, EXPIRIES
    DATA = B.load_days()
    EXPIRIES = sorted(N.expiry_groups(DATA[0]))


def one(P):
    return {**{k: str(v) for k, v in P.items()}, **score(N.run(P.get("strat", "as"), 0.5, P, DATA))}


def grid(stage, pick=None):
    if stage == 1:
        keys = dict(start=[time(9, 50), time(11, 0), time(13, 0), time(14, 0), time(14, 30), time(15, 0)],
                    factor=[0.5, 0.75, 1.0, 99], stop=[2000, 4000, 10**9],
                    exp_exit=[time(9, 45), time(10, 30), time(12, 0), None], hedge=[None, 300, 500, 800])
    elif stage == 3:  # positional fr
        keys = dict(strat=["fr"], start=[time(9, 50), time(11, 0), time(13, 0), time(14, 0), time(15, 0)],
                    mult=[0.75, 1.0, 1.5, 2.0], factor=[0.75, 1.0, None], stop=[400, 1000, 2500, 10**9],
                    exp_exit=[time(10, 30), None], hedge=[None, 300, 500, 800])
    else:
        keys = dict(legs=["ratio", "both"], otm=[0, 50, 100, 150], hedge_time=[time(14, 50), time(15, 5)])
    for vals in itertools.product(*keys.values()):
        yield {**(pick or {}), **dict(zip(keys, vals))}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", type=int, default=1)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--pick", default="", help="stage 2: stage-1 setting as key=value,... (times HH:MM, None)")
    a = ap.parse_args()
    pick = {}
    for kv in filter(None, a.pick.split(",")):
        k, v = kv.split("=")
        pick[k] = None if v == "None" else time.fromisoformat(v) if ":" in v else float(v) if "." in v else int(v)
    with Pool(a.workers, initializer=init) as pool:  # each worker loads the cached days
        rows = pool.map(one, list(grid(a.stage, pick)), chunksize=4)
    res = pd.DataFrame(rows)
    res.to_csv(os.path.join(B.OUT, f"np_tune_stage{a.stage}.csv"), index=False)
    print(res.sort_values("tune_t", ascending=False).head(15).round(2).to_string())
