"""Tests for option_chain_recorder and its hook in OptionChainData's NSE path. No network access."""
import datetime as dt
from unittest.mock import patch

import pandas as pd
import pytest

import option_chain_recorder as rec
from OptionChainData import OptionChainData

T = dt.datetime(2026, 11, 24, 10, 0, 12)


def rows(n=3):
    return [{'strike': 25000 + 50 * i, 'option_type': t, 'ltp': 100.0 + i, 'oi': 1000 * i, 'volume': None}
            for i in range(n) for t in ('CE', 'PE')]


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'csv').mkdir()
    rec._last_minute.clear()


def read_day(symbol='NIFTY'):
    return pd.read_csv(f"csv/option_chain_full_{symbol}_2026-11-24.csv")


def test_record_writes_free_data_columns_with_ohlc_equal_to_ltp():
    assert rec.record('NIFTY', 'nse', '01-Dec-2026', 25040.5, rows(), now=T) == 6
    d = read_day()
    assert list(d.columns) == rec.COLUMNS
    assert (d[['open', 'high', 'low', 'close']].nunique(axis=1) == 1).all() and (d.close == d.open).all()
    assert d.timestamp.iloc[0] == '2026-11-24 10:00:00' and d.time.iloc[0] == '2026-11-24 10:00:12'
    assert set(d.contract_expiry) == {'2026-12-01'} and d.volume.isna().all()


def test_one_snapshot_per_symbol_per_minute_and_session_only():
    rec.record('NIFTY', 'nse', None, 1, rows(), now=T)
    assert rec.record('NIFTY', 'nse', None, 1, rows(), now=T + dt.timedelta(seconds=30)) == 0  # same minute
    assert rec.record('BANKNIFTY', 'nse', None, 1, rows(), now=T) == 6  # other symbol
    assert rec.record('NIFTY', 'nse', None, 1, rows(), now=T + dt.timedelta(minutes=1)) == 6
    assert rec.record('NIFTY', 'nse', None, 1, rows(), now=T.replace(hour=15, minute=31)) == 0
    assert rec.record('NIFTY', 'nse', None, 1, rows(), now=T.replace(hour=9, minute=10)) == 0
    assert len(read_day()) == 12  # header written once


def test_sensex_is_not_recorded():
    assert rec.record('SENSEX', 'bse', None, 1, rows(), now=T) == 0


def test_record_errors_are_swallowed():
    assert rec.record('NIFTY', 'nse', 'not a date', 1, rows(), now=T) == 0


def test_finalize_writes_parquet_and_removes_csv():
    rec.record('NIFTY', 'nse', None, 25040.5, rows(), now=T)
    rec.record('NIFTY', 'nse', None, 25041.0, rows(), now=T + dt.timedelta(minutes=1))
    assert rec.finalize(T) == {'option_chain_full_NIFTY_2026-11-24.parquet': 12}
    p = pd.read_parquet('csv/option_chain_full_NIFTY_2026-11-24.parquet')
    assert len(p) == 12 and str(p.timestamp.dtype).startswith('datetime64')
    assert not (pd.io.common.file_exists('csv/option_chain_full_NIFTY_2026-11-24.csv'))


def test_finalize_keeps_csv_without_parquet_engine():
    rec.record('NIFTY', 'nse', None, 1, rows(), now=T)
    with patch.object(pd.DataFrame, 'to_parquet', side_effect=ImportError('no pyarrow')):
        assert rec.finalize(T) == {}
    assert len(read_day()) == 6


def nse_chain(n=31, atm=25000):
    data = []
    for i in range(n):
        k = atm + 50 * (i - n // 2)
        data.append({'strikePrice': k, 'CE': {'strikePrice': k, 'lastPrice': 10.0 + i, 'openInterest': 100 + i,
                                              'totalTradedVolume': 5000 + i, 'underlyingValue': atm + 3},
                     'PE': {'strikePrice': k, 'lastPrice': 40.0 - i, 'openInterest': 200 + i,
                            'totalTradedVolume': 6000 + i, 'underlyingValue': atm + 3}})
    return data


def test_nse_path_records_every_strike_not_just_atm_band():
    replies = [{'expiryDates': ['01-Dec-2026', '08-Dec-2026']}, {'records': {'data': nse_chain()}}]
    with patch.object(OptionChainData, 'get_option_chain_data_with_retry', side_effect=replies), \
            patch.object(rec, 'datetime') as fake_dt:
        fake_dt.now.return_value = T
        try:
            OptionChainData('NIFTY').get_option_chain_info_nse(0, 0, 0, 'NIFTY')
        except Exception:  # the rest of the parser needs fields this fixture leaves out
            pass
    d = read_day()
    assert len(d) == 62 and d.strike.min() == 24250 and d.strike.max() == 25750  # 31 strikes x CE/PE
    ce = d[(d.option_type == 'CE') & (d.strike == 25000)].iloc[0]
    assert (ce.close, ce.oi, ce.volume, ce.spot, ce.source) == (25.0, 115, 5015, 25003, 'nse')
    assert ce.contract_expiry == '2026-12-01'


def groww_page(expiry='2026-12-01'):
    contracts = [{'strikePrice': k * 100,
                  'ce': {'liveData': {'ltp': 30.0, 'oi': 10}},
                  'pe': {'liveData': {'ltp': 20.0, 'oi': 12}}} for k in (24950, 25000, 25050)]
    agg = {'currentExpiry': expiry} if expiry else {}
    return {'props': {'pageProps': {'data': {'company': {'liveData': {'ltp': 25003}},
                                             'optionChain': {'optionContracts': contracts,
                                                             'aggregatedDetails': agg}}}}}


@pytest.mark.parametrize('expiry,expected', [('2026-12-01', '2026-12-01'), (None, None)])
def test_groww_path_records_current_expiry(expiry, expected):
    with patch.object(rec, 'datetime') as fake_dt:
        fake_dt.now.return_value = T
        try:
            OptionChainData('NIFTY').parse_json_groww(groww_page(expiry), 0, 0, 0, 'NIFTY')
        except Exception:  # only the recorder hook matters here
            pass
    d = read_day()
    assert len(d) == 6 and set(d.source) == {'groww'}
    got = d.contract_expiry.iloc[0]
    assert (None if pd.isna(got) else got) == expected
