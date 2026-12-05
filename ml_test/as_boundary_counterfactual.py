"""What did the 'as' 0.5 x straddle boundary exit cost? For every trade it closed, hold the same position on
under the no-boundary rules (combined stop 4000/lot, settle at 15:22 on expiry day) and compare.

Usage: python as_boundary_counterfactual.py [--factor 0.5] [--slip 0.5]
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

STOP = 4000


def held_outcome(trade, group, slip):
    """Keep trade's legs after its boundary exit: exit on the combined stop, else settle at expiry 15:22."""
    legs = {g: k for g, k in (("CE", trade.ce_k), ("PE", trade.pe_k)) if pd.notna(k)}
    entry = {"CE": trade.ce_in, "PE": trade.pe_in}
    last = dict(entry)
    for day, snap, ce, pe in group:
        tabs = {"CE": ce, "PE": pe}
        is_exp = day == pd.Timestamp(trade.expiry)
        for t, row in snap.iterrows():
            if t <= pd.Timestamp(trade.close) or (t + B.ONE).minute % 5:
                continue
            cur = {}
            for g, k in legs.items():
                v = B.price(tabs, t, g, k)
                cur[g] = last[g] = v if np.isfinite(v) else last[g]
            if is_exp and (t + B.ONE).time() >= time(15, 22):       # settlement, no buy-back order
                gross = cost = 0.0
                for g, k in legs.items():
                    buy = max(row.spot - k, 0) if g == "CE" else max(k - row.spot, 0)
                    gross += (entry[g] - slip - buy) * B.LOT
                    cost += B.leg_cost(entry[g] - slip, buy, day) - N.ORDER
                return gross - cost, "settle", t
            if sum(cur[g] - entry[g] for g in legs) * B.LOT > STOP:  # live rule: combined loss
                gross = cost = 0.0
                for g, k in legs.items():
                    out = B.price(tabs, t + B.ONE, g, k)
                    buy = (out if np.isfinite(out) else cur[g]) + slip
                    gross += (entry[g] - slip - buy) * B.LOT
                    cost += B.leg_cost(entry[g] - slip, buy, day)
                return gross - cost, "stop loss", t
    return np.nan, "no data", None


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--factor", type=float, default=0.5)
    ap.add_argument("--slip", type=float, default=0.5)
    a = ap.parse_args()
    data = B.load_days()
    groups = N.expiry_groups(data[0])
    tr = N.run("as", a.slip, dict(start=time(13, 0), factor=a.factor, stop=STOP), data)
    tr["expiry"] = pd.to_datetime(tr.expiry)
    hits = tr[tr.reason == "boundary"].copy()
    out = [held_outcome(r, groups[r.expiry], a.slip) for _, r in hits.iterrows()]
    hits["held_net"] = [o[0] for o in out]
    hits["held_reason"] = [o[1] for o in out]
    hits = hits.dropna(subset=["held_net"])
    hits["delta"] = hits.held_net - hits.net
    hits.to_csv(os.path.join(B.OUT, "as_boundary_counterfactual.csv"), index=False)
    n = len(hits)
    print(f"'as' boundary {a.factor} x straddle: {n} exits over {hits.expiry.nunique()} expiries "
          f"(of {len(tr)} trades total), slip {a.slip}\n")
    print(f"realised on those trades      : {hits.net.sum():>10,.0f}  ({(hits.net > 0).sum()} of {n} profitable)")
    print(f"if held on instead            : {hits.held_net.sum():>10,.0f}  ({(hits.held_net > 0).sum()} of {n} profitable)")
    print(f"=> boundary exit cost         : {hits.delta.sum():>10,.0f}  (negative = boundary helped)\n")
    print(f"exits that would have ENDED PROFITABLE if held : {(hits.held_net > 0).sum()} of {n} "
          f"({(hits.held_net > 0).mean():.0%}), together {hits.loc[hits.held_net > 0, 'held_net'].sum():,.0f}")
    print(f"exits where holding on was BETTER              : {(hits.delta > 0).sum()} of {n} "
          f"({(hits.delta > 0).mean():.0%}), forgone {hits.loc[hits.delta > 0, 'delta'].sum():,.0f}")
    print(f"exits where the boundary SAVED money           : {(hits.delta < 0).sum()} of {n} "
          f"({(hits.delta < 0).mean():.0%}), saved {-hits.loc[hits.delta < 0, 'delta'].sum():,.0f}")
    print(f"\nworst 5 avoided (boundary saved most): "
          f"{ {str(r.expiry.date()): int(r.delta) for _, r in hits.nsmallest(5, 'delta').iterrows()} }")
    print(f"best 5 forgone (boundary cost most) : "
          f"{ {str(r.expiry.date()): int(r.delta) for _, r in hits.nlargest(5, 'delta').iterrows()} }")
    print("\nhow the held trade would have ended:")
    print(hits.groupby("held_reason").delta.agg(["size", "sum", "mean"]).round(0).to_string())
    print("\nby year:")
    print(hits.assign(y=hits.expiry.dt.year).groupby("y").agg(
        exits=("delta", "size"), realised=("net", "sum"), if_held=("held_net", "sum"), cost_of_boundary=("delta", "sum")
    ).round(0).to_string())
