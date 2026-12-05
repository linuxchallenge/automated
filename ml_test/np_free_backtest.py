"""Replay NiftyPositionalStrategy (NIFTY, 'fr' and 'as') on the free 1-minute option data, and re-price the live trades.

Usage: python np_free_backtest.py [--slip 0.5]
Rules copied from auto_straddle/NiftyPositionalStrategy.py (2026-11-29); snapshot, synthetic ATM K, OI ratio, next-bar
fills and charges come from as_free_backtest.py. Runs every 5 minutes, like the live loop.
 - entry on the calendar day before expiry (fr from 09:50, as from 13:00); if that day had no session, on expiry day
   from 09:30. No entry at or after 15:10, max 2 trades per expiry, 30 min cooldown, no re-entry on expiry day
 - legs: OI ratio < 0.7 -> CE only, > 1.4 -> PE only, else both
 - fr strikes K +/- 2 * straddle (rounded to 50); as sells the K straddle
 - exit fr: K_now + straddle_now > CE strike, or K_now - straddle_now < PE strike (active legs);
   as: PE active and K_now + 0.75 * straddle < entry K, or CE active and K_now - 0.75 * straddle > entry K; stop loss when the loss is above 400 (fr) / 2000 (as) per lot
 - fr hedge: from 14:50 on a non-expiry day buy CE strike + 500 / PE strike - 500 for the active legs
 - open positions settle at intrinsic value at 15:22 on expiry day (no buy-back order; hedges at intrinsic too)
Extra knobs for tuning (not in the live code): exp_exit (close at this time on expiry day), otm (as strikes K +/- otm),
check_min (poll interval, live default 5), exit_from (no exits before this time of day), legs="both" (ignore the OI ratio), r_lo/r_hi (OI ratio thresholds), mult (fr strikes K +/- mult * straddle), nights (sessions held), hedge_time, flat_eod,
max_trades.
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
SRC = os.path.expanduser("~/temp/data_collection/data_collection")
CFG = {"fr": dict(start=time(9, 50), factor=1.0, stop=400, hedge=500),
       "as": dict(start=time(13, 0), factor=0.75, stop=2000, hedge=None)}
ORDER = 20 * 1.18  # one order's brokerage + GST, saved when a leg expires instead of being bought back


def expiry_groups(days, nights=1):
    """{expiry: [(day, snap, ce, pe), ...]} for the entry day (calendar day before expiry) and the expiry day.
    nights > 1 (tuning only): the last `nights` sessions before expiry plus the expiry day."""
    by_day = {d: (snap, ce, pe) for d, _, snap, ce, pe in days}
    sessions = sorted(by_day)
    exps = B.expiry_map()
    out = {}
    for e in exps:
        if nights > 1 and e in by_day:
            i = sessions.index(e)
            g = [(d, *by_day[d]) for d in sessions[max(0, i - nights):i + 1] if (e - d).days <= 7]
        else:
            g = [(d, *by_day[d]) for d in (e - pd.Timedelta(days=1), e) if d in by_day]
        if g and g[-1][0] == e:
            out[e] = g
    return out


def simulate_expiry(e, group, strat, slip, P):
    c = {**CFG[strat], **P}
    trades, op, last_close = [], None, None

    def px(tabs, t, g, k):
        return B.price(tabs, t, g, k)

    def close(op, t, tabs, day, reason, settle_spot=None):
        gross = cost = 0.0
        for g in op["legs"]:
            if settle_spot is not None:
                buy = max(settle_spot - op[g + "_k"], 0) if g == "CE" else max(op[g + "_k"] - settle_spot, 0)
                cost += B.leg_cost(op[g + "_fill"] - slip, buy, day) - ORDER
                gross += (op[g + "_fill"] - slip - buy) * B.LOT
            else:
                out = px(tabs, t + B.ONE, g, op[g + "_k"])
                out = out if np.isfinite(out) else op[g + "_last"]
                sell, buy = op[g + "_fill"] - slip, out + slip
                gross += (sell - buy) * B.LOT
                cost += B.leg_cost(sell, buy, day)
        for g, (k, paid) in op["hedges"].items():
            if settle_spot is not None:
                sell = max(settle_spot - k, 0) if g == "CE" else max(k - settle_spot, 0)
                cost += B.leg_cost(sell, paid, day) - ORDER
            else:
                sell = px(tabs, t + B.ONE, g, k)
                sell = (sell if np.isfinite(sell) else paid) - slip
                cost += B.leg_cost(sell, paid, day)
            gross += (sell - paid) * B.LOT
        return dict(expiry=e.date(), strat=strat, open=op["t"], close=t, kind=op["kind"], ce_k=op.get("CE_k"),
                    pe_k=op.get("PE_k"), hedged=bool(op["hedges"]), overnight=op["t"].normalize() != t.normalize(),
                    reason=reason, spot0=op["spot0"], S0=op["S0"], ratio0=op["ratio0"],
                    ce_in=op.get("CE_fill"), pe_in=op.get("PE_fill"), gross=gross, cost=cost,
                    net=gross - cost)

    for day, snap, ce, pe in group:
        tabs = {"CE": ce, "PE": pe}
        is_exp = day == e
        for t, row in snap.iterrows():
            dec = (t + B.ONE).time()
            cm = c.get("check_min", 5)
            if c.get("anchor_open"):       # live: first poll right after 09:15, then every EXECUTION_INTERVAL
                if (t - snap.index[0]).total_seconds() / 60 % cm:
                    continue
            elif (t + B.ONE).minute % cm:  # clock-aligned grid (first poll of the day lands at 09:19)
                continue
            K = row.K
            S = px(tabs, t, "CE", K) + px(tabs, t, "PE", K)
            if op is not None:
                cur = {}
                for g in op["legs"]:
                    v = px(tabs, t, g, op[g + "_k"])
                    cur[g] = op[g + "_last"] = v if np.isfinite(v) else op[g + "_last"]
                if is_exp and c.get("exp_exit") and dec >= c["exp_exit"]:
                    trades.append(close(op, t, tabs, day, "expiry-day exit"))
                    op, last_close = None, t
                    continue
                if is_exp and dec >= time(15, 22):
                    trades.append(close(op, t, tabs, day, "expiry settle", settle_spot=row.spot))
                    op, last_close = None, t
                    continue
                if c.get("exit_from") and dec < c["exit_from"]:
                    continue       # let the opening minutes settle before acting on any exit rule
                reason = "close before overnight" if c.get("flat_eod") and not is_exp and dec >= time(15, 20) else None
                if reason is None and np.isfinite(S) and c["factor"] is not None:  # factor None = no boundary exit
                    up, lo = K + c["factor"] * S, K - c["factor"] * S
                    if strat == "fr" and ("CE" in cur and up > op["CE_k"] or "PE" in cur and lo < op["PE_k"]):
                        reason = "boundary"
                    # as (live code, legs named the other way round): exit when spot has moved 0.75 straddle away
                    if strat == "as" and ("PE" in cur and up < op["K0"] or "CE" in cur and lo > op["K0"]):
                        reason = "boundary"
                if reason is None and sum(cur[g] - op[g] for g in cur) * B.LOT > c["stop"]:
                    reason = "stop loss"
                if reason:
                    trades.append(close(op, t, tabs, day, reason))
                    op, last_close = None, t
                    continue
                if c["hedge"] and not is_exp and dec >= c.get("hedge_time", time(14, 50)) and not op["hedges"]:
                    for g in op["legs"]:
                        k = op[g + "_k"] + (c["hedge"] if g == "CE" else -c["hedge"])
                        v = px(tabs, t + B.ONE, g, k)
                        if np.isfinite(v):
                            op["hedges"][g] = (k, v + slip)
                continue
            if dec >= time(15, 10) or len(trades) >= c.get("max_trades", 2):
                continue
            if trades and (is_exp or t - last_close < pd.Timedelta(minutes=30)):
                continue
            if not trades and dec < (time(9, 30) if is_exp else c["start"]):
                continue
            if not np.isfinite(S):
                continue
            if strat == "fr":
                m = c.get("mult", 2)
                ks = {"CE": round((K + m * S) / B.STEP) * B.STEP, "PE": round((K - m * S) / B.STEP) * B.STEP}
            else:
                ks = {"CE": K + c.get("otm", 0), "PE": K - c.get("otm", 0)}
            legs = ["CE", "PE"] if c.get("legs") == "both" else \
                ["CE"] if row.ratio < c.get("r_lo", 0.7) else ["PE"] if row.ratio > c.get("r_hi", 1.4) else ["CE", "PE"]
            new = {"t": t, "K0": K, "spot0": row.spot, "S0": S, "ratio0": row.ratio, "legs": legs, "kind": legs[0] if len(legs) == 1 else "both", "hedges": {}}
            for g in legs:
                v = px(tabs, t, g, ks[g])
                f = px(tabs, t + B.ONE, g, ks[g])
                if not np.isfinite(v):
                    new = None
                    break
                new.update({g: v, g + "_k": ks[g], g + "_last": v, g + "_fill": f if np.isfinite(f) else v})
            op = new
    return trades


def run(strat, slip=0.5, P=None, data=None):
    groups = expiry_groups((data or B.load_days())[0], (P or {}).get("nights", 1))
    out = []
    for e, g in groups.items():
        out += simulate_expiry(e, g, strat, slip, P or {})
    return pd.DataFrame(out)


def load_live():
    best = {}
    pat = re.compile(r"nifty_pos_options_info_(\d{4}-\d\d-\d\d)_([a-z]+)_NIFTY_(fr|as)\.csv$")
    for f in glob.glob(os.path.join(SRC, "**", "nifty_pos_options_info_*_NIFTY_*.csv"), recursive=True):
        m = pat.match(os.path.basename(f))
        if not m or os.path.getsize(f) == 0:
            continue
        t = pd.read_csv(f)
        score = (len(t), (t.trade_state == "closed").sum())
        if m.groups() not in best or score > best[m.groups()][0]:
            best[m.groups()] = (score, t)
    rows = [t.assign(expiry=e, account=a, strat=s) for (e, a, s), (_, t) in best.items()]
    t = pd.concat(rows, ignore_index=True)
    for col in ["open_time", "close_time"]:
        t[col] = pd.to_datetime(t[col], errors="coerce", format="mixed")
    return t[(t.trade_state == "closed") & t.open_time.notna() & t.close_time.notna()]


def reprice_live(live, slip):
    spot = pd.read_parquet(os.path.join(B.FREE, "nifty_spot_1m.parquet")).set_index("timestamp").sort_index()
    out = []
    for e in sorted(live.expiry.unique()):
        f = os.path.join(B.FREE, f"options_{pd.Timestamp(e):%Y%m%d}.parquet")
        if not os.path.exists(f):
            continue
        opt = pd.read_parquet(f)
        frames = {}
        for _, r in live[live.expiry == e].iterrows():
            rec = real = cost = 0.0
            ok, settle = True, r.close_time.date() == pd.Timestamp(e).date() and r.close_time.time() >= time(15, 20)
            t0, t1 = r.open_time.floor("1min"), r.close_time.floor("1min")
            for g, c in (("CE", "ce"), ("PE", "pe")):
                if r[f"strangle_{c}_price"] == -1 or pd.isna(r[f"strangle_{c}_price"]):
                    continue
                k = r[f"strangle_{c}_strike"]
                for d in {t0.normalize(), t1.normalize()}:
                    if d not in frames:
                        frames[d] = B.day_frames(opt, d)[0]
                s0, s1 = frames[t0.normalize()][g].get(k), frames[t1.normalize()][g].get(k)
                if s0 is None or s0.loc[:t0].empty or (not settle and (s1 is None or s1.loc[:t1].empty)):
                    ok = False
                    break
                a = s0.loc[:t0].iloc[-1] - slip
                if settle:
                    sp = spot.close.loc[:t1].iloc[-1]
                    b = max(sp - k, 0) if g == "CE" else max(k - sp, 0)
                    cost += B.leg_cost(a, b, pd.Timestamp(e)) - ORDER
                else:
                    b = s1.loc[:t1].iloc[-1] + slip
                    cost += B.leg_cost(a, b, pd.Timestamp(e))
                close_rec = r[f"strangle_{c}_close_price"]
                rec += (r[f"strangle_{c}_price"] - close_rec) * B.LOT  # NaN when the engine logged no close price
                real += (a - b) * B.LOT
            if not ok:
                continue
            hedge = 0.0
            for c in ("ce", "pe"):  # recorded hedge prices (bought, then sold or expired)
                hp = r.get(f"hedge_{c}_price", -1)
                if pd.notna(hp) and hp != -1:
                    hc = r.get(f"hedge_{c}_close_price")
                    hedge += ((0 if pd.isna(hc) else hc) - hp) * B.LOT
            out.append(dict(account=r.account, strat=r.strat, expiry=pd.Timestamp(e), open=r.open_time,
                            close=r.close_time, qty=r.quantity, overnight=t0.normalize() != t1.normalize(),
                            rec=rec + hedge, real=real + hedge, cost=cost, net=real + hedge - cost))
    return pd.DataFrame(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--slip", type=float, default=0.5)
    a = ap.parse_args()
    data = B.load_days()
    bt = {}
    for s in ("fr", "as"):
        tr = bt[s] = run(s, a.slip, data=data)
        tr.to_csv(os.path.join(B.OUT, f"np_free_trades_{s}.csv"), index=False)
        per = pd.to_datetime(tr.expiry).dt.year.map(lambda y: "2026" if y >= 2026 else "2024-25")
        print(f"\n== replay {s}: {len(tr)} trades over {tr.expiry.nunique()} expiries, gross {tr.gross.sum():,.0f}, "
              f"costs {tr.cost.sum():,.0f}, net {tr.net.sum():,.0f}")
        e = tr.groupby("expiry").net.sum()
        print(f"per expiry {e.mean():,.0f}, t={e.mean() / e.std() * np.sqrt(len(e)):.2f}, win {(e > 0).mean():.0%}, "
              f"worst {e.min():,.0f}, maxDD {(e.cumsum() - e.cumsum().cummax()).min():,.0f}")
        print(tr.groupby(per)[["gross", "net"]].sum().round(0).to_string())
        print(tr.groupby("reason")[["gross", "net"]].agg(["count", "sum"]).round(0).to_string())
        print(tr.groupby("kind")[["gross", "net"]].agg(["count", "sum"]).round(0).to_string())
    res = reprice_live(load_live(), a.slip)
    res.to_csv(os.path.join(B.OUT, "np_live_pnl.csv"), index=False)
    res["rupees"] = res.net * res.qty
    print("\nlive positional trades re-priced: per lot (net) and in rupees with the recorded quantity (lots)")
    g = res.groupby(["strat", "account"]).agg(trades=("net", "size"), expiries=("expiry", "nunique"),
                                              first=("expiry", "min"), last=("expiry", "max"), lots=("qty", "median"),
                                              rec=("rec", "sum"), real=("real", "sum"), cost=("cost", "sum"),
                                              net=("net", "sum"), rupees=("rupees", "sum"))
    print(g.round(0).to_string())
    for s in ("fr", "as"):
        d = res[(res.account == "dummy") & (res.strat == s)].groupby(res.expiry.dt.date).net.sum()
        b = bt[s].groupby("expiry").net.sum()
        j = pd.concat([d, b], axis=1, keys=["live", "bt"]).loc[d.index.min():d.index.max()].fillna(0)
        print(f"{s}: dummy vs replica on {len(j)} expiries: live {j.live.sum():,.0f}, replica {j.bt.sum():,.0f}, "
              f"corr {j.live.corr(j.bt):.2f}")
