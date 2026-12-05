"""AutoStraddle NIFTY live trade files (dummy, deepti, leelu): P&L on expiry days vs other days.

Usage: python live_expiry_pnl.py
Reads as_sold_options_info[_closed]_<date>_<account>_NIFTY.csv under ~/temp/data_collection/data_collection
(largest copy, closed file preferred). Per lot (65), for days covered by the free 1m option data (Nov 2024 on):
 - rec:  recorded entry/close prices (what the engine logged)
 - real: same strikes and times priced from the free data, fill on the bar after the logged time
 - net:  real minus charges for 1 lot (brokerage calculator, STT 0.1% before Apr 2026) and 0.5 pt slippage per side
"""
import glob
import os
import re
import sys
import warnings

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import as_free_backtest as B  # noqa: E402

warnings.simplefilter("ignore")
SRC = os.path.expanduser("~/temp/data_collection/data_collection")
SLIP = 0.5


def load(account):
    best = {}
    for f in glob.glob(os.path.join(SRC, "**", f"as_sold_options_info*_{account}_NIFTY.csv"), recursive=True):
        m = re.match(rf"as_sold_options_info(_closed)?_(\d{{4}}-\d\d-\d\d)_{account}_NIFTY\.csv$", os.path.basename(f))
        if m and os.path.getsize(f) > 0:
            k = (m.group(2), bool(m.group(1)))
            if k not in best or os.path.getsize(f) > os.path.getsize(best[k]):
                best[k] = f
    rows = []
    for day in sorted({d for d, _ in best}):
        t = pd.read_csv(best.get((day, True)) or best[(day, False)])
        rows.append(t.assign(date=day, account=account))
    t = pd.concat(rows, ignore_index=True)
    for c in ["open_time", "close_time"]:
        t[c] = pd.to_datetime(t[c], errors="coerce", format="mixed")
    return t[(t.trade_state == "closed") & t.open_time.notna() & t.close_time.notna()]


def reprice(trades):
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
                if r[f"atm_{c}_price"] == -1:
                    continue
                s = px[g].get(r[f"atm_{c}_strike"])
                if s is None or s.loc[:t0].empty:
                    ok = False
                    break
                a, b = s.loc[:t0].iloc[-1] - SLIP, s.loc[:t1].iloc[-1] + SLIP
                rec += (r[f"atm_{c}_price"] - r[f"atm_{c}_close_price"]) * B.LOT
                real += (a - b) * B.LOT
                cost += B.leg_cost(a, b, day)
                legs += 1
            if ok and legs:
                out.append(dict(account=r.account, date=day, expiry_day=day == e, legs=legs, rec=rec,
                                real=real, cost=cost, net=real - cost))
    return pd.DataFrame(out)


if __name__ == "__main__":
    tr = pd.concat([load(a) for a in ("dummy", "deepti", "leelu")], ignore_index=True)
    res = reprice(tr)
    res.to_csv(os.path.join(B.OUT, "live_expiry_pnl.csv"), index=False)
    res["period"] = res.date.dt.year.map(lambda y: "2026" if y >= 2026 else "2024-25")
    g = res.groupby(["account", "expiry_day"]).agg(trades=("net", "size"), days=("date", "nunique"), rec=("rec", "sum"),
                                                   real=("real", "sum"), cost=("cost", "sum"), net=("net", "sum"))
    g["net_per_day"] = g.net / g.days
    print(f"{res.date.min():%Y-%m-%d}..{res.date.max():%Y-%m-%d}, per lot (65)")
    print(g.round(0).to_string())
    p = res.groupby(["account", "expiry_day", "period"]).agg(days=("date", "nunique"), net=("net", "sum")).unstack("period")
    print(p.round(0).to_string())
