"""Replay the FarSell NIFTY rules on the free 1-minute option data, and re-price the live FarSell trade files.

Usage: python fs_free_backtest.py [--slip 0.5]
Rules copied from auto_straddle/FarSellStratergy.py + OptionChainData.py (2026-11-29); shared parts (snapshot, synthetic
ATM K, OI ratio and trends, next-bar fills, charges) come from as_free_backtest.py:
 - strikes: CE = round((K + 2 * straddle) / 50) * 50, PE = round((K - 2 * straddle) / 50) * 50, straddle = CE+PE at K
 - first entry after 09:31 if index trend == chain trend; bearish -> CE only, else bullish -> PE only, else both
 - exits: spot moves 120 from entry spot; any leg loss < -350; day loss < -700; square off after 15:13
 - re-entry: max 2 trades, day loss >= -700, trends agree, 5 min after the close. No entry cut-off time.
"""
import argparse
import glob
import os
import re
import sys
import warnings
from datetime import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import as_free_backtest as B  # noqa: E402

warnings.simplefilter("ignore")
BASE = dict(start=time(9, 31), move=120, leg_loss=-350, day_loss=-700, max_trades=2, wait=5, close=time(15, 13),
            expiry_only=False)
SRC = os.path.expanduser("~/temp/data_collection/data_collection")


def simulate_day(day, snap, ce, pe, itrend, is_exp, P, slip):
    tabs = {"CE": ce, "PE": pe}
    rmin, rmax = np.inf, -np.inf
    trades, op, day_pnl, last_close = [], None, 0.0, None
    for t, row in snap.iterrows():
        dec = (t + B.ONE).time()
        if t.time() < time(9, 22):
            continue
        rmin, rmax = min(rmin, row.ratio), max(rmax, row.ratio)
        bull = (row.ratio - rmin > 0.2) or row.ratio > 1.4
        bear = (rmax - row.ratio > 0.2) or row.ratio < 0.7
        oc = "uptrend" if bull else "downtrend" if bear else "sideways"
        if op is not None:
            cur = {}
            for g in op["legs"]:
                v = B.price(tabs, t, g, op[g + "_k"])
                cur[g] = op[g + "_last"] = v if np.isfinite(v) else op[g + "_last"]
            legp = {g: (op[g] - v) * B.LOT for g, v in cur.items()}
            pnl = sum(legp.values())
            reason = "close 15:13" if dec > P["close"] else \
                "spot move" if abs(row.spot - op["spot"]) >= P["move"] else \
                "leg loss" if min(legp.values()) < P["leg_loss"] / 2 else \
                "day loss" if day_pnl + pnl < P["day_loss"] else None
            if reason:
                gross = cost = 0.0
                for g, v in cur.items():
                    out = B.price(tabs, t + B.ONE, g, op[g + "_k"])
                    sell, buy = op[g + "_fill"] - slip, (out if np.isfinite(out) else v) + slip
                    gross += (sell - buy) * B.LOT
                    cost += B.leg_cost(sell, buy, day)
                day_pnl += pnl
                trades.append(dict(date=day.date(), open=op["t"], close=t, kind=op["kind"], ce_k=op.get("CE_k"),
                                   pe_k=op.get("PE_k"), reason=reason, track_pnl=pnl, gross=gross, cost=cost,
                                   net=gross - cost, expiry_day=is_exp))
                op, last_close = None, t
            continue
        if dec > P["close"] or dec <= P["start"]:
            continue
        it = itrend.get(t, "sideways")
        if trades and (day_pnl < P["day_loss"] or len(trades) >= P["max_trades"]
                       or t - last_close < pd.Timedelta(minutes=P["wait"])):
            continue
        if it != oc:
            continue
        K = row.K
        S = B.price(tabs, t, "CE", K) + B.price(tabs, t, "PE", K)
        if not np.isfinite(S):
            continue
        ks = {"CE": round((K + 2 * S) / B.STEP) * B.STEP, "PE": round((K - 2 * S) / B.STEP) * B.STEP}
        legs = ["CE"] if bear else ["PE"] if bull else ["CE", "PE"]
        new = {"t": t, "spot": row.spot, "legs": legs, "kind": legs[0] if len(legs) == 1 else "both"}
        for g in legs:
            v = B.price(tabs, t, g, ks[g])
            if not np.isfinite(v):
                new = None
                break
            f = B.price(tabs, t + B.ONE, g, ks[g])
            new.update({g: v, g + "_k": ks[g], g + "_last": v, g + "_fill": f if np.isfinite(f) else v})
        op = new
    return trades


def run(P=None, data=None, slip=0.5):
    P = {**BASE, **(P or {})}
    days, itrend = data or B.load_days()
    out = []
    for day, is_exp, snap, ce, pe in days:
        if not P["expiry_only"] or is_exp:
            out += simulate_day(day, snap, ce, pe, itrend, is_exp, P, slip)
    return pd.DataFrame(out)


def load_live(account):
    best = {}
    for f in glob.glob(os.path.join(SRC, "**", f"fr_sold_options_info*_{account}_NIFTY.csv"), recursive=True):
        m = re.match(rf"fr_sold_options_info(_closed)?_(\d{{4}}-\d\d-\d\d)_{account}_NIFTY\.csv$", os.path.basename(f))
        if m and os.path.getsize(f) > 0:
            k = (m.group(2), bool(m.group(1)))
            if k not in best or os.path.getsize(f) > os.path.getsize(best[k]):
                best[k] = f
    rows = [pd.read_csv(best.get((d, True)) or best[(d, False)]).assign(date=d, account=account)
            for d in sorted({d for d, _ in best})]
    t = pd.concat(rows, ignore_index=True)
    for c in ["open_time", "close_time"]:
        t[c] = pd.to_datetime(t[c], errors="coerce", format="mixed")
    return t[(t.trade_state == "closed") & t.open_time.notna() & t.close_time.notna()]


def reprice_live(trades, slip):
    spot = pd.read_parquet(os.path.join(B.FREE, "nifty_spot_1m.parquet")).set_index("timestamp").sort_index()
    out = []
    for day, e, opt in B.iter_days(spot):
        lt = trades[trades.date == day.strftime("%Y-%m-%d")]
        if lt.empty:
            continue
        px, _ = B.day_frames(opt, day)
        for _, r in lt.iterrows():
            t0, t1 = r.open_time.floor("1min"), r.close_time.floor("1min")
            rec = real = cost = 0.0
            ok, legs = True, 0
            for g, c in (("CE", "ce"), ("PE", "pe")):
                if r[f"strangle_{c}_price"] == -1:
                    continue
                s = px[g].get(r[f"strangle_{c}_strike"])
                if s is None or s.loc[:t0].empty:
                    ok = False
                    break
                a, b = s.loc[:t0].iloc[-1] - slip, s.loc[:t1].iloc[-1] + slip
                rec += (r[f"strangle_{c}_price"] - r[f"strangle_{c}_close_price"]) * B.LOT
                real += (a - b) * B.LOT
                cost += B.leg_cost(a, b, day)
                legs += 1
            if ok and legs:
                out.append(dict(account=r.account, date=day, expiry_day=day == e, legs=legs, open=r.open_time,
                                rec=rec, real=real, cost=cost, net=real - cost))
    return pd.DataFrame(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--slip", type=float, default=0.5)
    a = ap.parse_args()
    data = B.load_days()
    tr = run(None, data, a.slip)
    tr.to_csv(os.path.join(B.OUT, "fs_free_trades.csv"), index=False)
    B.summary(tr, f"FarSell replay, slip {a.slip}")
    ex = run({"expiry_only": True}, data, a.slip)
    for name, m in (("2024-25", pd.to_datetime(tr.date) < "2026-01-01"), ("2026", pd.to_datetime(tr.date) >= "2026-01-01")):
        x = tr[m]
        print(f"{name}: {len(x)} trades, net {x.net.sum():,.0f}; expiry days net {x[x.expiry_day].net.sum():,.0f}, "
              f"other days {x[~x.expiry_day].net.sum():,.0f}")
    live = pd.concat([load_live(acc) for acc in ("dummy", "deepti", "leelu", "avanthi")], ignore_index=True)
    res = reprice_live(live, a.slip)
    res.to_csv(os.path.join(B.OUT, "fs_live_pnl.csv"), index=False)
    res["period"] = res.date.dt.year.map(lambda y: "2026" if y >= 2026 else "2024-25")
    g = res.groupby(["account", "expiry_day"]).agg(trades=("net", "size"), days=("date", "nunique"), first=("date", "min"),
                                                   last=("date", "max"), rec=("rec", "sum"), real=("real", "sum"),
                                                   cost=("cost", "sum"), net=("net", "sum"))
    g["net_per_day"] = g.net / g.days
    print("\nlive FarSell trades re-priced, per lot (65)")
    print(g.round(0).to_string())
    print(res.groupby(["account", "expiry_day", "period"]).net.sum().unstack("period").round(0).to_string())
    # replica vs live dummy, same days
    d = res[res.account == "dummy"].groupby(res.date.dt.date).net.sum()
    b = tr.groupby("date").net.sum()
    j = pd.concat([d, b], axis=1, keys=["live", "bt"]).loc[d.index.min():d.index.max()].fillna(0)
    print(f"\ndummy vs replica, {len(j)} days: live net {j.live.sum():,.0f}, replica net {j.bt.sum():,.0f}, "
          f"daily corr {j.live.corr(j.bt):.2f}, both traded {((j.live != 0) & (j.bt != 0)).sum()}")
