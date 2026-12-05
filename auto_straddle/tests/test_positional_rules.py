"""Rule changes in NiftyPositionalStrategy from the 5-year backtest (2026-12). Everything is mocked: no broker,
no network, no real orders.

- fr: entry 15:00, strikes from OptionChainData.strangle_mult = 1.25, always both legs, no boundary exit, stop 2500/lot
- as: boundary 0.5 x straddle, stop 4000/lot
- SENSEX enters 1 calendar day before expiry (was 2)
- no hedge placement
"""
import importlib
import sys
from datetime import datetime, time
from unittest.mock import MagicMock

import pandas as pd
import pytest

STUBS = ['SmartApi', 'pyotp', 'login', 'TelegramSend', 'angel_one.credentials', 'configuration',
         'brokrage_calculator', 'py5paisa', 'py5paisa.order', 'kiteconnect', 'fivepaisa.credentials',
         'zerodha.credentials', 'upstox.credentials']


@pytest.fixture
def mod(monkeypatch):
    for stub in STUBS:
        monkeypatch.setitem(sys.modules, stub, MagicMock())
    monkeypatch.delitem(sys.modules, 'NiftyPositionalStrategy', raising=False)
    return importlib.import_module('NiftyPositionalStrategy')


def make(mod, symbol='NIFTY', strat='as'):
    s = object.__new__(mod.NiftyPositionalStrategy)
    s.symbol, s.stratergy, s.accounts, s.last_error_sent = symbol, strat, ['dummy'], {}
    return s


def trade(ce_k, pe_k, ce_px=100.0, pe_px=100.0):
    return pd.DataFrame([{'strangle_ce_strike': ce_k, 'strangle_pe_strike': pe_k, 'strangle_ce_price': ce_px,
                          'strangle_pe_price': pe_px, 'trade_state': 'open'}])


def chain(atm, straddle, ce_now=100.0, pe_now=100.0):
    return {'atm_strike': atm, 'atm_current_ce_price': straddle / 2, 'atm_current_pe_price': straddle / 2,
            'prev_ce_strangle_price': ce_now, 'prev_pe_strangle_price': pe_now}


def freeze(monkeypatch, mod, when):
    class Fixed(datetime):
        @classmethod
        def now(cls, tz=None):
            return when
    monkeypatch.setattr(mod, 'datetime', Fixed)


# ---------------------------------------------------------------- entry timing
def test_entry_start_times(mod):
    assert make(mod, strat='fr').get_entry_start_time() == time(15, 0)
    assert make(mod, strat='as').get_entry_start_time() == time(13, 0)
    assert make(mod, strat='fr').get_entry_start_time(catch_up=True) == time(9, 30)


@pytest.mark.parametrize('symbol', ['NIFTY', 'SENSEX'])
def test_both_symbols_enter_one_day_before_expiry(mod, monkeypatch, symbol):
    s = make(mod, symbol=symbol, strat='fr')
    s.get_next_nifty_expiry = lambda: pd.Timestamp('2026-12-10')            # Thursday
    freeze(monkeypatch, mod, datetime(2026, 12, 9, 15, 5))                  # day before, after 15:00
    assert s.is_entry_time()
    freeze(monkeypatch, mod, datetime(2026, 12, 9, 14, 55))                 # day before, before 15:00
    assert not s.is_entry_time()
    freeze(monkeypatch, mod, datetime(2026, 12, 8, 15, 5))                  # two days before: no entry
    assert not s.is_entry_time()


# ---------------------------------------------------------------- as boundary 0.5 x straddle
def test_as_has_no_boundary_exit(mod):
    s = make(mod, strat='as')
    t = trade(24000, 24000)
    # spot 500 pts away either side, premiums unchanged -> no exit (only the stop loss closes 'as' now)
    assert not s.should_exit_trade(chain(23500, 200), t, 'dummy')
    assert not s.should_exit_trade(chain(24500, 200), t, 'dummy')


def test_as_half_straddle_boundary_when_switched_back_on(mod, monkeypatch):
    monkeypatch.setattr(mod, 'AS_BOUNDARY_EXIT', True)
    s = make(mod, strat='as')
    t = trade(24000, 24000)
    # straddle 200 -> boundary 100: ATM 23850 + 100 = 23950 < 24000 -> exit (0.75 would give 24000, no exit)
    assert s.should_exit_trade(chain(23850, 200), t, 'dummy')
    assert s.should_exit_trade(chain(24150, 200), t, 'dummy')
    # ATM 23950 + 100 = 24050 -> inside the boundary, no exit
    assert not s.should_exit_trade(chain(23950, 200), t, 'dummy')


# ---------------------------------------------------------------- fr: no boundary exit, stop 2500
def test_fr_has_no_boundary_exit(mod):
    s = make(mod, strat='fr')
    t = trade(24300, 23700, 20.0, 20.0)
    # ATM + straddle far beyond the CE strike, but premiums unchanged -> no exit
    assert not s.should_exit_trade(chain(24250, 200, ce_now=20.0, pe_now=20.0), t, 'dummy')


@pytest.mark.parametrize('strat, limit', [('fr', 2500), ('as', 4000)])
def test_stop_loss_per_lot(mod, strat, limit):
    s = make(mod, strat=strat)
    t = trade(24000, 24000, 100.0, 100.0)
    pts = limit / 65
    assert not s.should_exit_on_stop_loss(t, chain(24000, 200, 100.0 + pts - 0.5, 100.0), 'dummy')
    assert s.should_exit_on_stop_loss(t, chain(24000, 200, 100.0 + pts + 0.5, 100.0), 'dummy')


def test_sensex_stop_uses_its_lot_size(mod):
    s = make(mod, symbol='SENSEX', strat='as')
    t = trade(80000, 80000, 300.0, 300.0)
    assert not s.should_exit_on_stop_loss(t, chain(80000, 600, 300.0 + 4000 / 20 - 1, 300.0), 'dummy')
    assert s.should_exit_on_stop_loss(t, chain(80000, 600, 300.0 + 4000 / 20 + 1, 300.0), 'dummy')


# ---------------------------------------------------------------- legs and hedges
def entry_chain(ratio):
    return {'spot_price': 24010, 'atm_strike': 24000, 'pe_to_ce_ratio': ratio,
            'ce_strangle_strike': 24250, 'pe_strangle_strike': 23750, 'ce_strangle_price': 30.0, 'pe_strangle_price': 28.0,
            'atm_current_ce_price': 100.0, 'atm_current_pe_price': 95.0}


@pytest.mark.parametrize('ratio', [0.5, 1.0, 1.6])
def test_fr_always_sells_both_legs(mod, monkeypatch, ratio):
    monkeypatch.setattr(mod.t, 'sleep', lambda *_: None)
    s = make(mod, strat='fr')
    s.get_next_nifty_expiry = lambda: pd.Timestamp('2026-12-10')
    po = MagicMock()
    po.place_orders.return_value = 111
    info = s.create_new_position('dummy', 24010, entry_chain(ratio), 1, po)
    legs = sorted(c.args[2] for c in po.place_orders.call_args_list)
    assert legs == ['CE', 'PE']
    assert info['strangle_ce_strike'] == 24250 and info['strangle_pe_strike'] == 23750


@pytest.mark.parametrize('ratio, legs', [(0.5, ['CE']), (1.0, ['CE', 'PE']), (1.6, ['PE'])])
def test_as_keeps_ratio_leg_choice(mod, monkeypatch, ratio, legs):
    monkeypatch.setattr(mod.t, 'sleep', lambda *_: None)
    s = make(mod, strat='as')
    s.get_next_nifty_expiry = lambda: pd.Timestamp('2026-12-10')
    po = MagicMock()
    po.place_orders.return_value = 111
    s.create_new_position('dummy', 24010, entry_chain(ratio), 1, po)
    assert sorted(c.args[2] for c in po.place_orders.call_args_list) == legs


@pytest.mark.parametrize('symbol', ['NIFTY', 'SENSEX'])
@pytest.mark.parametrize('strat', ['fr', 'as'])
def test_no_hedges_placed(mod, symbol, strat):
    assert not make(mod, symbol=symbol, strat=strat).is_hedge_enabled()


# ---------------------------------------------------------------- strangle multiplier
def test_option_chain_default_multiplier_unchanged(monkeypatch):
    for stub in STUBS:
        monkeypatch.setitem(sys.modules, stub, MagicMock())
    ocd = importlib.import_module('OptionChainData')
    assert ocd.OptionChainData('NIFTY').strangle_mult == 2          # FarSell and others keep 2 x straddle


def test_fr_uses_125_multiplier(mod):
    assert mod.FR_STRANGLE_MULT == 1.25


# ---------------------------------------------------------------- SENSEX expiry handed to OptionChainData
@pytest.mark.parametrize('dates, expected', [
    (pd.to_datetime([1765411200000], unit='ms'), pd.Timestamp('2025-12-11')),   # normal: first (nearest) date
    (pd.to_datetime([], unit='ms'), None),                                       # fetch returned nothing
    (None, None),                                                                # fetch failed
])
def test_sensex_expiry_passed_as_single_date(mod, monkeypatch, dates, expected):
    s = make(mod, symbol='NIFTY', strat='as')
    s.sensex_date_pd, s.last_execution_time, s.accounts = dates, None, []
    s._check_market_status = lambda: True
    s.get_last_trade_strikes = lambda *a: (0, 0, 0)
    chains = []

    def fake_ocd(sym):
        o = MagicMock()
        o.get_option_chain_info.return_value = None
        chains.append(o)
        return o
    monkeypatch.setattr(mod, 'OptionChainData', fake_ocd)
    s.execute_strategy(MagicMock(), pd.DataFrame(columns=['Account', 'Symbol', 'quantity', 'stratergy']).assign(
        Account=['x'], Symbol=['NIFTY'], quantity=[1], stratergy=['as']))
    passed = chains[0].set_bse_expiry_date_pd.call_args.args[0]
    assert not isinstance(passed, pd.DatetimeIndex)
    assert passed == expected
