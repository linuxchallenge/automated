"""Out-of-sample check of every strategy setting from the 2-year work on the 5-year free data (Nov 2021 - Nov 2026).

Usage: python oos_5y.py [--slip 0.5]
All settings were fixed on Nov 2024 - Dec 2025 data; Nov 2021 - Oct 2024 was never used for tuning (true out-of-sample).
Per lot of 65 for every year (older lot sizes ignored), charges with the STT of each period, slippage per side.
Writes ml_data/oos_5y_summary.csv and ml_data/oos_5y_per_expiry.csv (positional) / oos_5y_per_day.csv (intraday).
"""
import argparse
import os
import sys
import warnings
from datetime import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import as_free_backtest as B  # noqa: E402
import fs_free_backtest as F  # noqa: E402
import np_free_backtest as N  # noqa: E402

warnings.simplefilter("ignore")
PERIODS = (("oos 2021-24", "2000-01-01", "2024-11-01"), ("tune 2024-25", "2024-11-01", "2026-01-01"),
           ("hold 2026", "2026-01-01", "2100-01-01"))
AS_PROP = dict(start=time(13, 0), factor=99, stop=4000, exp_exit=time(10, 30))
FR_PROP = dict(start=time(15, 0), mult=1.25, legs="both", hedge=None, stop=2500, factor=None)


def stats(s, name):
    r = {"setting": name}
    for p, a, b in PERIODS:
        x = s[(s.index >= a) & (s.index < b)]
        r[f"{p} net"] = round(x.sum())
        r[f"{p} t"] = round(x.mean() / x.std() * np.sqrt(len(x)), 2) if len(x) > 2 and x.std() > 0 else np.nan
    oos = s[s.index < "2024-11-01"]
    r["oos worst"] = round(oos.min()) if len(oos) else np.nan
    r["oos maxDD"] = round((oos.cumsum() - oos.cumsum().cummax()).min()) if len(oos) else np.nan
    r["oos win"] = f"{(oos > 0).mean():.0%}" if len(oos) else ""
    r["total"] = round(s.sum())
    return r


def rich5(trades, spot):
    """Straddle premium at the first entry / (spot x std of the previous 5 daily close-to-close returns)."""
    daily = spot.groupby(spot.index.normalize()).last()
    ret = np.log(daily).diff()
    out = {}
    for e, r in trades.groupby("expiry").head(1).set_index("expiry").iterrows():
        d = pd.Timestamp(r.open).normalize()
        out[pd.Timestamp(e)] = r.S0 / (r.spot0 * ret.loc[:d].iloc[:-1].tail(5).std())
    return pd.Series(out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--slip", type=float, default=0.5)
    a = ap.parse_args()
    B.SLIP = a.slip
    data = B.load_days()
    exps = sorted(N.expiry_groups(data[0]))
    sess = [d for d, *_ in data[0]]
    isexp = {d: e for d, e, *_ in data[0]}
    kind = pd.Series({d: "expiry" if isexp[d] else "day before" if i + 1 < len(sess) and isexp[sess[i + 1]] else "other"
                      for i, d in enumerate(sess)})
    rows, per_day, per_exp = [], {}, {}

    def daily(tr):
        return tr.assign(date=pd.to_datetime(tr.date)).groupby("date").net.sum().reindex(sess, fill_value=0)

    def by_expiry(tr):
        return tr.assign(expiry=pd.to_datetime(tr.expiry)).groupby("expiry").net.sum().reindex(exps, fill_value=0)

    # intraday AutoStraddle (live rules), split by day type
    d = daily(B.run({}, data))
    per_day["AutoStraddle all days"] = d
    for k in ("expiry", "day before", "other"):
        per_day[f"AutoStraddle {k} only"] = d.where(kind == k, 0)
    per_day["FarSell all days"] = daily(F.run(None, data, a.slip))
    per_day["FarSell expiry only"] = per_day["FarSell all days"].where(kind == "expiry", 0)
    # positional
    spot = pd.read_parquet(os.path.join(B.FREE, "nifty_spot_1m.parquet")).set_index("timestamp").close
    as_prop = N.run("as", a.slip, AS_PROP, data)
    rich = (rich5(as_prop, spot) >= 0.81).reindex(exps, fill_value=True)
    for name, s, P in (("as live rules", "as", {}), ("as proposed", "as", AS_PROP),
                       ("as proposed + 500 hedge", "as", {**AS_PROP, "hedge": 500}),
                       ("fr live rules", "fr", {}), ("fr proposed", "fr", FR_PROP),
                       ("fr proposed + 500 hedge", "fr", {**FR_PROP, "hedge": 500}),
                       ("fr K+/-1.5S", "fr", {**FR_PROP, "mult": 1.5})):
        e = by_expiry(as_prop if name == "as proposed" else N.run(s, a.slip, P, data))
        per_exp[name] = e
        if "proposed" in name and "hedge" not in name:
            per_exp[name + " + rich filter"] = e.where(rich, 0)
    per_exp["as + fr proposed (both)"] = per_exp["as proposed"] + per_exp["fr proposed"]
    rows = [stats(s, k) for k, s in {**per_day, **per_exp}.items()]
    res = pd.DataFrame(rows)
    res.to_csv(os.path.join(B.OUT, "oos_5y_summary.csv"), index=False)
    pd.DataFrame(per_day).to_csv(os.path.join(B.OUT, "oos_5y_per_day.csv"))
    pd.DataFrame(per_exp).to_csv(os.path.join(B.OUT, "oos_5y_per_expiry.csv"))
    pd.set_option("display.width", 250)
    print(f"slippage {a.slip} pt/side, per lot (65); {len(sess)} sessions, {len(exps)} expiries")
    print(res.to_string(index=False))
    yr = pd.DataFrame({k: v.groupby(v.index.year).sum() for k, v in per_exp.items()}).round(0)
    print("\npositional net by calendar year:"); print(yr.T.to_string())
