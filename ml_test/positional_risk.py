"""Loss profile of the positional book at a chosen size: fr lots + as lots (NIFTY, 65/lot).

Usage: python positional_risk.py [--fr-lots 20] [--as-lots 5] [--slip 0.5]
Reports the worst expiry/drawdown the 5-year backtest actually produced at that size, and an overnight-gap
stress test on the real held positions (a stop cannot act while the market is shut).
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

AS_P = dict(start=time(13, 0), factor=0.5, stop=4000)       # recommended 'as'
FR_P = dict(start=time(15, 0), mult=1.25, legs="both", hedge=None, stop=2500, factor=None)


def overnight_positions(tr):
    """Positions actually carried through a night, with their entry fills."""
    o = tr[tr.overnight].copy()
    o["spot_close"] = o.spot0          # entry-day spot at entry (13:00/15:00); close is near enough for a gap test
    return o


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fr-lots", type=float, default=20)
    ap.add_argument("--as-lots", type=float, default=5)
    ap.add_argument("--slip", type=float, default=0.5)
    a = ap.parse_args()
    data = B.load_days()
    exps = sorted(N.expiry_groups(data[0]))
    fr = N.run("fr", a.slip, FR_P, data); fr["expiry"] = pd.to_datetime(fr.expiry)
    ass = N.run("as", a.slip, AS_P, data); ass["expiry"] = pd.to_datetime(ass.expiry)
    e_fr = fr.groupby("expiry").net.sum().reindex(exps, fill_value=0) * a.fr_lots
    e_as = ass.groupby("expiry").net.sum().reindex(exps, fill_value=0) * a.as_lots
    tot = e_fr + e_as
    eq = tot.cumsum()
    rng = np.random.default_rng(0)
    boot = np.array([rng.choice(tot.values, 52).sum() for _ in range(20000)])
    print(f"=== positional book: fr {a.fr_lots:g} lots + as {a.as_lots:g} lots (NIFTY, 65/lot), "
          f"{len(exps)} expiries 2021-11..2026-11, slip {a.slip}\n")
    print(f"5-year net           : {tot.sum():>12,.0f}   (fr {e_fr.sum():,.0f} + as {e_as.sum():,.0f})")
    print(f"per expiry           : {tot.mean():>12,.0f}   win {(tot > 0).mean():.0%}")
    print(f"WORST SINGLE EXPIRY  : {tot.min():>12,.0f}   on {tot.idxmin().date()}")
    print(f"  that expiry: fr {e_fr[tot.idxmin()]:,.0f} + as {e_as[tot.idxmin()]:,.0f}")
    print(f"max drawdown         : {(eq - eq.cummax()).min():>12,.0f}")
    print(f"worst calendar year  : {tot.groupby(tot.index.year).sum().min():>12,.0f}")
    print(f"worst 5 expiries     : { {str(k.date()): int(v) for k, v in tot.nsmallest(5).items()} }")
    print(f"1-year loss risk     : P(losing year) {(boot < 0).mean():.0%}, 5th pct {np.percentile(boot, 5):,.0f}, "
          f"1st pct {np.percentile(boot, 1):,.0f}")

    # how often are both books carried overnight at the same time?
    on_fr, on_as = overnight_positions(fr), overnight_positions(ass)
    nights_fr = set(on_fr.expiry); nights_as = set(on_as.expiry)
    print(f"\novernight exposure   : fr on {len(nights_fr)} expiries, as on {len(nights_as)}, "
          f"BOTH on {len(nights_fr & nights_as)}")

    # gap stress on the real positions: buy back at intrinsic after an open gap of g
    def gap_loss(row, g, lots):
        s = row.spot_close * (1 + g)
        pnl = 0.0
        for leg, k, entry in (("CE", row.ce_k, row.ce_in), ("PE", row.pe_k, row.pe_in)):
            if pd.isna(k) or pd.isna(entry):
                continue
            buy = max(s - k, 0) if leg == "CE" else max(k - s, 0)
            pnl += (entry - buy) * B.LOT * lots
        return pnl
    print("\n=== overnight gap stress (positions held that night, bought back at intrinsic at the open)")
    print(f"{'gap':>6} | {'worst night (fr+as)':>22} | {'median night':>14}")
    for g in (-0.10, -0.05, -0.03, -0.02, 0.02, 0.03, 0.05, 0.10):
        per = {}
        for df, lots in ((on_fr, a.fr_lots), (on_as, a.as_lots)):
            for _, r in df.iterrows():
                per[r.expiry] = per.get(r.expiry, 0.0) + gap_loss(r, g, lots)
        v = pd.Series(per)
        print(f"{g:>+6.0%} | {v.min():>22,.0f} | {v.median():>14,.0f}")
    print("\nNote: short options are uncapped. The table is a what-if on real strikes, not a bound.")
