"""Cross-check free 1m NIFTY option data against our own recorded data.

1. Chain snapshots (ml_data/nifty_chain_1m.csv and data_collection/csv/options_chain_NIFTY_*.csv):
   every priced strike in a snapshot (ATM, ATM±2 strikes, strangle, top-3 OI) vs the
   close of the last completed free bar, grouped by source/kind/moneyness. OI checked too.
2. Trade logs (as_/fr_ sold_options_info_closed, nifty_pos_options_info): logged entry/exit
   price vs free bar close and vs the high/low of the bar holding the timestamp (and the one before).

Usage: venv/bin/python ml_test/crosscheck_free_options.py
"""
import glob
import os

import numpy as np
import pandas as pd

BASE = os.path.expanduser('~/temp/data_collection')
FREE = f'{BASE}/ml_data/free_options'
OUT = f'{BASE}/ml_data'
STEP = 50

EXPIRIES = sorted(pd.Timestamp(os.path.basename(f)[8:16]) for f in glob.glob(f'{FREE}/options_*.parquet'))


def nearest_expiry(ts):
    d = pd.Series(ts).dt.normalize()
    idx = np.searchsorted(np.array(EXPIRIES, dtype='datetime64[ns]'), d.values, side='left')
    exp = [EXPIRIES[i] if i < len(EXPIRIES) else pd.NaT for i in idx]
    return pd.Series(exp, index=ts.index)


def chain_long(path_glob, src):
    frames = []
    for f in sorted(glob.glob(path_glob)):
        frames.append(pd.read_csv(f))
    c = pd.concat(frames, ignore_index=True)
    c['t'] = pd.to_datetime(c['time'], errors='coerce')
    c = c.dropna(subset=['t']).drop_duplicates('t')
    legs = [('atm', 'atm_strike', 'CE', 'atm_current_ce_price', None),
            ('atm', 'atm_strike', 'PE', 'atm_current_pe_price', None),
            ('atm+2', None, 'CE', 'atm_next_ce_price', None),
            ('atm-2', None, 'PE', 'atm_next_pe_price', None),
            ('strangle', 'ce_strangle_strike', 'CE', 'ce_strangle_price', None),
            ('strangle', 'pe_strangle_strike', 'PE', 'pe_strangle_price', None)]
    for rank in ('highest', 'second_highest', 'third_highest'):
        for ty in ('ce', 'pe'):
            legs.append((f'oi_{rank}', f'{ty}_{rank}_strike', ty.upper(),
                         f'{ty}_{rank}_last_price', f'{ty}_{rank}_open_interest'))
    out = []
    for kind, kcol, ty, pcol, oicol in legs:
        if kcol is None:
            k = c['atm_strike'] + (2 * STEP if ty == 'CE' else -2 * STEP)
        else:
            k = c[kcol]
        d = pd.DataFrame({'t': c['t'], 'spot': c['spot_price'], 'strike': k, 'type': ty,
                          'price': c[pcol], 'rec_oi': c[oicol] if oicol else np.nan, 'kind': kind})
        out.append(d)
    L = pd.concat(out, ignore_index=True)
    L = L[(L.price > 0) & (L.strike > 0)].copy()
    L['strike'] = L.strike.astype(int)
    L['expiry'] = nearest_expiry(L['t'])
    L['src'] = src
    return L.dropna(subset=['expiry'])


def attach_free(L):
    """Add free last-completed-bar close/oi (asof on bar end) and containing-bar high/low."""
    res = []
    for exp, g in L.groupby('expiry'):
        f = f'{FREE}/options_{exp:%Y%m%d}.parquet'
        F = pd.read_parquet(f, columns=['timestamp', 'strike', 'type', 'close', 'high', 'low', 'volume', 'oi'])
        F['type'] = F['type'].astype(str)
        F['strike'] = F['strike'].astype('int64')
        F['timestamp'] = F['timestamp'].astype('datetime64[ns]')
        g = g.assign(t=g['t'].astype('datetime64[ns]'), strike=g['strike'].astype('int64'))
        F['end'] = F['timestamp'] + pd.Timedelta(minutes=1)
        g = g.sort_values('t')
        a = pd.merge_asof(g, F[['end', 'strike', 'type', 'close', 'oi']].sort_values('end'),
                          left_on='t', right_on='end', by=['strike', 'type'],
                          direction='backward', tolerance=pd.Timedelta(minutes=15))
        # containing bar and previous bar ranges (traded bars only)
        T = F[F.volume > 0][['timestamp', 'strike', 'type', 'high', 'low']].sort_values('timestamp')
        b = pd.merge_asof(a.sort_values('t'), T, left_on='t', right_on='timestamp', by=['strike', 'type'],
                          direction='backward', tolerance=pd.Timedelta(minutes=2))
        b['t_prev'] = b['t'] - pd.Timedelta(minutes=1)
        p = pd.merge_asof(b.sort_values('t_prev'), T.rename(columns={'timestamp': 'ts2', 'high': 'h2', 'low': 'l2'}),
                          left_on='t_prev', right_on='ts2', by=['strike', 'type'],
                          direction='backward', tolerance=pd.Timedelta(minutes=1))
        res.append(p)
    R = pd.concat(res, ignore_index=True)
    R['hi'] = R[['high', 'h2']].max(axis=1)
    R['lo'] = R[['low', 'l2']].min(axis=1)
    return R


def summarize(R, by):
    m = R.dropna(subset=['close']).copy()
    m['ad'] = (m.price - m.close).abs()
    m['rel'] = m.ad / m.price
    tol = np.maximum(0.05 * m.price, 1.0)
    m['ok'] = m.ad <= tol
    m['in_bar'] = (m.price >= m.lo - 0.5) & (m.price <= m.hi + 0.5)
    g = R.groupby(by, observed=True)
    out = pd.DataFrame({'n': g.size(), 'found%': 100 * g['close'].apply(lambda s: s.notna().mean())})
    gm = m.groupby(by, observed=True)
    out['med_price'] = gm.price.median()
    out['med|d|'] = gm.ad.median()
    out['p90|d|'] = gm.ad.quantile(0.9)
    out['ok%(5%|1pt)'] = 100 * gm.ok.mean()
    out['in_bar%'] = 100 * gm.in_bar.mean()
    return out.round(2)


def chain_check():
    A = chain_long(f'{OUT}/nifty_chain_1m.csv', 'nifty_chain_1m')
    B = chain_long(f'{BASE}/data_collection/csv/options_chain_NIFTY_*.csv', 'data_collection_csv')
    L = pd.concat([A, B], ignore_index=True)
    L = L[(L.t.dt.time >= pd.Timestamp('09:16').time()) & (L.t.dt.time <= pd.Timestamp('15:30').time())]
    R = attach_free(L)
    R['mny'] = pd.cut((R.strike - R.spot).abs() / STEP, [-0.1, 1, 3, 6, 10, 1e9],
                      labels=['ATM(<=1)', '2-3 strikes', '4-6', '7-10', '>10'])
    R['year'] = R.t.dt.year
    pd.set_option('display.width', 200)
    print('\n=== CHAIN: by source & kind ===')
    print(summarize(R, ['src', 'kind']).to_string())
    print('\n=== CHAIN: by source & moneyness (strikes from spot) ===')
    print(summarize(R, ['src', 'mny']).to_string())
    print('\n=== CHAIN (nifty_chain_1m): by year ===')
    print(summarize(R[R.src == 'nifty_chain_1m'], ['year']).to_string())
    o = R.dropna(subset=['rec_oi', 'oi'])
    o = o[o.rec_oi > 0]
    if len(o):
        r = o.oi / o.rec_oi
        print(f'\n=== OI: free/recorded ratio median {r.median():.3f}, '
              f'within 5%: {100 * ((r - r.median()).abs() / r.median() <= 0.05).mean():.1f}% (n={len(o)}) ===')
    R.to_csv(f'{OUT}/crosscheck_chain.csv', index=False)
    return R


def trade_long():
    rows = []
    files = glob.glob(f'{BASE}/data_collection/**/*_options_info*NIFTY*.csv', recursive=True)
    files = [f for f in files if 'BANK' not in f and 'FIN' not in f and '_error_' not in f]
    for f in files:
        name = os.path.basename(f)
        strat = 'as' if name.startswith('as_') else 'fr' if name.startswith('fr_') else 'pos'
        try:
            d = pd.read_csv(f)
        except Exception:
            continue
        if d.empty or 'symbol' not in d:
            continue
        d = d[d.symbol == 'NIFTY']
        if strat == 'as':
            ce, pe = ('atm_ce_strike', 'atm_pe_strike')
            legs = [('CE', ce, 'atm_ce_price', 'atm_ce_close_price'), ('PE', pe, 'atm_pe_price', 'atm_pe_close_price')]
        else:
            legs = [('CE', 'strangle_ce_strike', 'strangle_ce_price', 'strangle_ce_close_price'),
                    ('PE', 'strangle_pe_strike', 'strangle_pe_price', 'strangle_pe_close_price')]
        for ty, kc, oc, cc in legs:
            for side, tc, pc in (('open', 'open_time', oc), ('close', 'close_time', cc)):
                if not {kc, tc, pc} <= set(d.columns):
                    continue
                x = pd.DataFrame({'account': d.account, 'strat': strat, 'side': side, 'type': ty,
                                  'strike': pd.to_numeric(d[kc], errors='coerce'),
                                  't': pd.to_datetime(d[tc], errors='coerce'),
                                  'price': pd.to_numeric(d[pc], errors='coerce'),
                                  'expiry': pd.to_datetime(d['expiry'], errors='coerce') if 'expiry' in d else pd.NaT})
                rows.append(x)
    L = pd.concat(rows, ignore_index=True).dropna(subset=['strike', 't', 'price'])
    L = L[L.price > 0.1].drop_duplicates(['account', 'strat', 'side', 'type', 'strike', 't'])
    L['strike'] = L.strike.astype(int)
    ne = nearest_expiry(L['t'])
    L['expiry'] = L['expiry'].fillna(ne)
    L = L[L.expiry.isin(EXPIRIES)]
    L['acct_kind'] = np.where(L.account == 'dummy', 'dummy(paper)', 'real')
    return L


def trade_check():
    L = trade_long()
    R = attach_free(L)
    print('\n=== TRADES: by strategy / paper-vs-real / side ===')
    print(summarize(R, ['strat', 'acct_kind', 'side']).to_string())
    print('\n=== TRADES: by account ===')
    print(summarize(R, ['account']).to_string())
    R['year_q'] = R.t.dt.to_period('Q')
    print('\n=== TRADES: by quarter ===')
    print(summarize(R, ['year_q']).to_string())
    R.to_csv(f'{OUT}/crosscheck_trades.csv', index=False)
    return R


if __name__ == '__main__':
    chain_check()
    trade_check()
