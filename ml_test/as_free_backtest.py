"""Replay the live AutoStraddle NIFTY rules on the free 1-minute option data (all strikes, Nov 2024 - Oct 2026).

Usage: python as_free_backtest.py [--start 09:35] [--live] [--out name]
Data:  ~/temp/data_collection/ml_data/free_options (options_<expiry>.parquet, nifty_spot_1m.parquet)

Rules copied from auto_straddle/AutoStraddleStrategy.py + OptionChainData.py + IndexFutureStratergy.py (2026-11-29):
 - snapshot each minute = close of the previous 1m bar (bar timestamps are bar starts); decisions use the snapshot,
   fills use the next bar close +/- SLIP (one minute of order latency; this removes the exit bias vs the live records)
 - ATM = strike within +/-5 of the nearest one with the smallest |CE-PE|; OI ratio = total PE OI / total CE OI (expiry)
 - option-chain trend: bullish if ratio - day min > 0.2 or ratio > 1.4; else bearish if day max - ratio > 0.2 or < 0.7
 - index trend: Alligator (SMMA 13/8, 8/5, 5/3 of 15m median) on spot (futures proxy), refreshed each 15m block
 - first entry after start time if index trend == chain trend; bearish -> sell CE ATM+100, bullish -> PE ATM-100,
   sideways -> ATM straddle. No new entries after 13:00 (13:30 on expiry day)
 - exits: spot move 60 from entry spot (both legs); single leg: 60 in favour / 120 against; trade loss < -667;
   day loss < -2000; square off at 15:10
 - re-entry: max 2 trades, 10 min after close, not after day loss < -2000; if day loss < -400 trends must agree
--live re-prices the live `dummy` paper trades at their real strikes instead (needs the Pi CSV copies).
"""
import argparse
import warnings
import glob
import os
import sys
from datetime import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "auto_straddle"))
from brokrage_calculator import calculate_equity_options  # noqa: E402

FREE = os.path.expanduser("~/temp/data_collection/ml_data/free_options")
OUT = os.path.expanduser("~/temp/data_collection/ml_data")
LOT, STEP, SLIP = 65, 50, 1.0
MOVE, TRADE_LOSS, DAY_LOSS = 60, -2000 / 3, -2000
warnings.simplefilter("ignore", DeprecationWarning)
ONE = pd.Timedelta(minutes=1)
BAD_DAYS = {"2025-03-08", "2026-06-06"}


def leg_cost(sell, buy, day):
    c = calculate_equity_options(buy, sell, LOT)["total_charges"]
    # calculator has the 0.15% STT on option sales from Apr 2026; 0.1% from Oct 2024, 0.0625% before
    if day < pd.Timestamp("2024-10-01"):
        c -= (0.0015 - 0.000625) * sell * LOT
    elif day < pd.Timestamp("2026-04-01"):
        c -= 0.0005 * sell * LOT
    return c


def smma(x, n, shift):
    out = np.full(len(x), np.nan)
    s = x[:n].mean()
    out[n - 1] = s
    for i in range(n, len(x)):
        s = (s * (n - 1) + x[i]) / n
        out[i] = s
    return pd.Series(out).shift(shift).to_numpy()


def index_trend(spot):
    """Alligator trend per 1m bar: lines of the forming 15m bar vs price at the block's first minute."""
    b = spot.resample("15min", origin="start_day", offset="15min").agg({"high": "max", "low": "min"}).dropna()
    med = ((b.high + b.low) / 2).to_numpy()
    lines = np.vstack([smma(med, 13, 8), smma(med, 8, 5), smma(med, 5, 3)])
    first = spot.close.groupby(spot.index.floor("15min")).first().reindex(b.index)
    tr = np.where(first > np.nanmax(lines, 0), "uptrend", np.where(first < np.nanmin(lines, 0), "downtrend", "sideways"))
    tr = pd.Series(tr, index=b.index)
    # a decision at minute m (snapshot = bar m-1) sees the trend computed at the start of m's 15m block
    dec = spot.index + pd.Timedelta(minutes=1)
    return pd.Series(tr.reindex(dec.floor("15min")).to_numpy(), index=spot.index)


def day_frames(opt, day):
    d = opt[opt.timestamp.dt.normalize() == day]
    px = d.pivot_table(index="timestamp", columns=["type", "strike"], values="close", observed=True).sort_index().ffill()
    oi = d.pivot_table(index="timestamp", columns=["type", "strike"], values="oi", observed=True).sort_index().ffill()
    return px, oi


def snapshot_table(px, oi, spot):
    """Per bar: synthetic ATM K, chain prices and the OI ratio."""
    idx = px.index.intersection(spot.index)
    ce, pe = px["CE"].reindex(idx), px["PE"].reindex(idx)
    strikes = np.array(sorted(set(ce.columns) & set(pe.columns)))
    s = spot.close.reindex(idx).to_numpy()
    near = strikes[np.abs(strikes[None, :] - s[:, None]).argmin(1)]
    diff = (ce[strikes] - pe[strikes]).abs().to_numpy()
    K = np.empty(len(idx))
    for i, k0 in enumerate(near):
        m = (strikes >= k0 - 5 * STEP) & (strikes <= k0 + 5 * STEP)
        dd = np.where(m, diff[i], np.inf)
        K[i] = strikes[np.nanargmin(np.nan_to_num(dd, nan=np.inf))] if np.isfinite(dd).any() else k0
    r = (oi["PE"].reindex(idx).sum(1) / oi["CE"].reindex(idx).sum(1).clip(lower=1)).to_numpy()
    return pd.DataFrame({"spot": s, "K": K, "ratio": r}, index=idx), ce, pe


def price(tab, t, typ, k):
    try:
        v = tab[typ].at[t, k]
    except KeyError:
        return np.nan
    return v


BASE = dict(start=time(9, 35), move=MOVE, trade_loss=TRADE_LOSS, day_loss=DAY_LOSS, max_trades=2, agree=True,
            legs="auto", prem_stop=None, last=None, expiry_only=False, check_min=1)


def simulate_day(day, snap, ce, pe, itrend, is_exp, P):
    move = P["move"] or np.inf
    last_entry = P["last"] or (time(13, 30) if is_exp else time(13, 0))
    tabs = {"CE": ce, "PE": pe}
    rmin, rmax = np.inf, -np.inf
    trades, op, day_pnl, last_close = [], None, 0.0, None
    for t, row in snap.iterrows():
        dec = (t + pd.Timedelta(minutes=1)).time()
        if t.time() < time(9, 22):
            continue
        if (t - snap.index[0]).total_seconds() / 60 % P.get("check_min", 1):   # live main loop polls ~every 60s
            continue
        rmin, rmax = min(rmin, row.ratio), max(rmax, row.ratio)
        bull = (row.ratio - rmin > 0.2) or row.ratio > 1.4
        bear = (rmax - row.ratio > 0.2) or row.ratio < 0.7
        oc = "uptrend" if bull else "downtrend" if bear else "sideways"
        if op is not None:
            cur = {g: price(tabs, t, g, op[g + "_k"]) for g in ("CE", "PE") if op[g] is not None}
            cur = {g: (v if np.isfinite(v) else op[g + "_last"]) for g, v in cur.items()}
            for g, v in cur.items():
                op[g + "_last"] = v
            pnl = sum((op[g] - v) * LOT for g, v in cur.items())
            mv = row.spot - op["spot"]
            reason = None
            if dec > time(15, 10):
                reason = "close 15:10"
            elif op["CE"] is not None and op["PE"] is not None:
                if abs(mv) >= move:
                    reason = "spot move"
            elif op["CE"] is not None:  # CE only: profit when spot falls
                if -mv > move or mv >= 2 * move:
                    reason = "spot move"
            elif mv > move or -mv >= 2 * move:
                reason = "spot move"
            if reason is None and P["prem_stop"] and sum(cur.values()) > (1 + P["prem_stop"]) * sum(op[g] for g in cur):
                reason = "premium stop"
            if reason is None and P["trade_loss"] and pnl < P["trade_loss"]:
                reason = "trade loss"
            if reason is None and day_pnl + pnl < P["day_loss"]:
                reason = "day loss"
            if reason:
                gross = cost = 0.0
                for g, v in cur.items():
                    out = price(tabs, t + ONE, g, op[g + "_k"])  # order fills during the next minute
                    sell, buy = op[g + "_fill"] - SLIP, (out if np.isfinite(out) else v) + SLIP
                    gross += (sell - buy) * LOT
                    cost += leg_cost(sell, buy, day)
                day_pnl += pnl
                trades.append(dict(date=day.date(), open=op["t"], close=t, kind=op["kind"], ce_k=op["CE_k"],
                                   pe_k=op["PE_k"], reason=reason, track_pnl=pnl, gross=gross, cost=cost,
                                   net=gross - cost, expiry_day=is_exp))
                op, last_close = None, t
            continue
        if dec > time(15, 10) or dec <= P["start"] or dec > last_entry:
            continue
        it = itrend.get(t, "sideways")
        if not trades:
            ok = it == oc or not P["agree"]
        else:
            ok = (day_pnl >= P["day_loss"] and len(trades) < P["max_trades"] and t - last_close >= pd.Timedelta(minutes=10)
                  and (day_pnl >= 0.2 * P["day_loss"] or it == oc or not P["agree"]))
        if not ok:
            continue
        K = row.K
        if P["max_trades"] < 1:
            continue
        legs = {"CE": K, "PE": K} if P["legs"] == "both" else \
            {"CE": K + 2 * STEP, "PE": None} if bear else \
            {"CE": None, "PE": K - 2 * STEP} if bull else {"CE": K, "PE": K}
        op = {"t": t, "spot": row.spot, "kind": "CE" if legs["PE"] is None else "PE" if legs["CE"] is None else "both"}
        for g in ("CE", "PE"):
            k = legs[g]
            v = price(tabs, t, g, k) if k is not None else np.nan
            if k is not None and not np.isfinite(v):
                op = None
                break
            f = price(tabs, t + ONE, g, k) if k is not None else np.nan
            op[g], op[g + "_k"], op[g + "_last"] = (v, k, v) if k is not None else (None, None, None)
            op[g + "_fill"] = f if np.isfinite(f) else v
    return trades


def expiry_map():
    exps = sorted(pd.Timestamp(os.path.basename(f)[8:16]) for f in glob.glob(os.path.join(FREE, "options_*.parquet")))
    return exps


def iter_days(spot):
    exps = expiry_map()
    days = sorted({d for d in spot.index.normalize() if d.strftime("%Y-%m-%d") not in BAD_DAYS})
    cur_exp, opt = None, None
    for day in days:
        e = next((x for x in exps if x >= day), None)
        if e is None or (e - day).days > 7 or day < exps[0] - pd.Timedelta(days=6):
            continue
        if e != cur_exp:
            opt = pd.read_parquet(os.path.join(FREE, f"options_{e:%Y%m%d}.parquet"))
            cur_exp = e
        yield day, e, opt


CACHE = os.path.join(OUT, "as_free_days.pkl")


def load_days():
    """Per-day (day, is_expiry, snapshot table, CE prices, PE prices) plus the index trend; cached to a pickle."""
    if os.path.exists(CACHE):
        return pd.read_pickle(CACHE)
    spot = pd.read_parquet(os.path.join(FREE, "nifty_spot_1m.parquet")).set_index("timestamp").sort_index()
    itrend = index_trend(spot)
    days = []
    for day, e, opt in iter_days(spot):
        px, oi = day_frames(opt, day)
        if px.empty:
            continue
        snap, ce, pe = snapshot_table(px, oi, spot[spot.index.normalize() == day])
        days.append((day, day == e, snap, ce, pe))
    pd.to_pickle((days, itrend), CACHE)
    return days, itrend


def run(P=None, data=None):
    P = {**BASE, **(P or {})}
    days, itrend = data or load_days()
    out = []
    for day, is_exp, snap, ce, pe in days:
        if P["expiry_only"] and not is_exp:
            continue
        out += simulate_day(day, snap, ce, pe, itrend, is_exp, P)
    return pd.DataFrame(out)


def summary(tr, label):
    tr = tr.copy()
    tr["date"] = pd.to_datetime(tr["date"])
    daily = tr.groupby("date")[["gross", "cost", "net"]].sum()
    eq = daily.net.cumsum()
    print(f"\n== {label}: {len(tr)} trades on {len(daily)} days, {tr.date.min():%Y-%m-%d}..{tr.date.max():%Y-%m-%d}")
    print(f"gross {daily.gross.sum():,.0f}  costs {daily.cost.sum():,.0f}  net {daily.net.sum():,.0f}  "
          f"net/day {daily.net.mean():,.0f}  t={daily.net.mean() / daily.net.std() * np.sqrt(len(daily)):.2f}  "
          f"maxDD {(eq - eq.cummax()).min():,.0f}  win days {(daily.net > 0).mean():.0%}  worst {daily.net.min():,.0f}")
    g = lambda k: tr.groupby(k)[["gross", "net"]].agg(["count", "sum", "mean"]).round(0)  # noqa: E731
    print(g(tr.date.dt.to_period("Q")).to_string())
    print(g("kind").to_string())
    print(g("reason").to_string())
    print(g("expiry_day").to_string())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="09:35")
    ap.add_argument("--out", default="as_free_trades")
    ap.add_argument("--slip", type=float, default=SLIP)
    a = ap.parse_args()
    SLIP = a.slip
    tr = run({"start": time.fromisoformat(a.start)})
    tr.to_csv(os.path.join(OUT, f"{a.out}.csv"), index=False)
    summary(tr, f"AutoStraddle replay, start {a.start}")
