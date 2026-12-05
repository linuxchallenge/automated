"""Profit per year of the positional book with and without bought wings, at a chosen lot size.

Usage: python hedged_profit.py [--fr-lots 20] [--as-lots 5]
Recommended rules; hedges = buy CE strike + w / PE strike - w at 14:50 on the entry day (live code's rule).
"""
import argparse
import os
import sys
from datetime import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import as_free_backtest as B  # noqa: E402
import np_free_backtest as N  # noqa: E402

AS_P = dict(start=time(13, 0), factor=0.5, stop=4000)
FR_P = dict(start=time(15, 0), mult=1.25, legs="both", hedge=None, stop=2500, factor=None)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fr-lots", type=float, default=20)
    ap.add_argument("--as-lots", type=float, default=5)
    a = ap.parse_args()
    data = B.load_days()
    exps = sorted(N.expiry_groups(data[0]))
    years = len(exps) / 52.0

    def series(strat, P, hedge):
        tr = N.run(strat, 0.5, {**P, "hedge": hedge}, data)
        tr["expiry"] = pd.to_datetime(tr.expiry)
        e = tr.groupby("expiry").net.sum().reindex(exps, fill_value=0)
        hedged = tr.hedged.sum() if "hedged" in tr else 0
        return e, len(tr), int(hedged)

    cache = {}
    for strat, P in (("fr", FR_P), ("as", AS_P)):
        for h in (None, 500, 800):
            cache[(strat, h)] = series(strat, P, h)
    rng = np.random.default_rng(0)
    rows = []
    for label, hf, ha in (("both unhedged", None, None), ("fr wings 500, as unhedged", 500, None),
                          ("fr wings 500, as wings 500", 500, 500), ("fr wings 800, as unhedged", 800, None),
                          ("fr wings 800, as wings 800", 800, 800)):
        e_fr, n_fr, hz_fr = cache[("fr", hf)]
        e_as, n_as, hz_as = cache[("as", ha)]
        tot = e_fr * a.fr_lots + e_as * a.as_lots
        eq = tot.cumsum()
        boot = np.array([rng.choice(tot.values, 52).sum() for _ in range(20000)])
        r = {"book": label, "per year": tot.sum() / years, "5y total": tot.sum(),
             "worst night": tot.min(), "maxDD": (eq - eq.cummax()).min(),
             "P(loss yr)": f"{(boot < 0).mean():.0%}", "legs hedged": f"{hz_fr}/{n_fr} fr, {hz_as}/{n_as} as"}
        for y, v in tot.groupby(tot.index.year).sum().items():
            r[str(y)] = v
        rows.append(r)
    res = pd.DataFrame(rows).set_index("book")
    pd.set_option("display.width", 250)
    print(f"positional book: fr {a.fr_lots:g} lots + as {a.as_lots:g} lots, {len(exps)} expiries "
          f"(~{years:.1f} years), slip 0.5, rupees\n")
    cols = ["per year", "5y total", "worst night", "maxDD", "P(loss yr)"]
    print(res[cols].round(0).to_string())
    print("\nby calendar year (2021 = Nov-Dec only, 2026 = Jan-Nov):")
    print(res[[c for c in res.columns if c.isdigit()]].round(0).to_string())
    print("\nhedges actually placed:")
    print(res[["legs hedged"]].to_string())
    print("\nper lot per year (to scale):")
    for strat in ("fr", "as"):
        line = {("none" if h is None else h): round(cache[(strat, h)][0].sum() / years) for h in (None, 500, 800)}
        print(f"  {strat}: {line}")
