"""AutoStraddle on SENSEX expiry days with NIFTY-like rules (2026-12). Mocked: no broker, no network."""
import importlib
import sys
from datetime import date, datetime
from unittest.mock import MagicMock

import pandas as pd
import pytest

STUBS = ['SmartApi', 'pyotp', 'login', 'TelegramSend', 'angel_one.credentials', 'configuration',
         'brokrage_calculator', 'py5paisa', 'py5paisa.order', 'kiteconnect', 'fivepaisa.credentials',
         'zerodha.credentials', 'upstox.credentials', 'PlaceOrder', 'exchange_state']


@pytest.fixture
def mod(monkeypatch):
    for stub in STUBS:
        monkeypatch.setitem(sys.modules, stub, MagicMock())
    monkeypatch.setitem(sys.modules, 'OptionChainData', MagicMock())
    monkeypatch.delitem(sys.modules, 'AutoStraddleStrategy', raising=False)
    return importlib.import_module('AutoStraddleStrategy')


def strat(mod):
    s = object.__new__(mod.AutoStraddleStrategy)
    s.expiry_dates = {}
    return s


def test_single_leg_offset_scaled_for_sensex(mod):
    s = strat(mod)
    assert (s.next_strikes('NIFTY'), s.next_offset('NIFTY')) == (2, 100)
    assert (s.next_strikes('BANKNIFTY'), s.next_offset('BANKNIFTY')) == (2, 200)
    assert (s.next_strikes('SENSEX'), s.next_offset('SENSEX')) == (3, 300)


def test_sensex_uses_nifty_trend(mod):
    s = strat(mod)
    assert s.trend_symbol('SENSEX') == 'NIFTY'
    assert s.trend_symbol('BANKNIFTY') == 'BANKNIFTY'


def test_sensex_bearish_ce_strike_three_strikes_out(mod):
    s = strat(mod)
    s.check_bearish_option_chain = lambda *a: True
    s.check_bullish_option_chain = lambda *a: False
    assert s.get_option_strike({'atm_strike': 80000}, 'CE', 'SENSEX') == 80300
    assert s.get_option_strike({'atm_strike': 24000}, 'CE', 'NIFTY') == 24100


@pytest.mark.parametrize('move, closes', [(199, False), (200, True)])
def test_sensex_spot_move_exit_200(mod, move, closes):
    s = strat(mod)
    trade = {'atm_ce_price': 300.0, 'atm_pe_price': 300.0, 'atm_ce_close_price': 300.0, 'atm_pe_close_price': 300.0,
             'atm_strike': 80000}
    should_close, _ = s.should_close_trade({'spot_price': 80000 + move}, trade, 'SENSEX')
    assert should_close is closes


def test_fetches_sensex_expiry_not_sensex50(mod, monkeypatch):
    rows = [
        {'exchange': 'NSE', 'segment': 'NSE_FO', 'trading_symbol': 'NIFTY 24000 CE 08 DEC 26', 'expiry': pd.Timestamp('2026-12-08').value // 10**6},
        {'exchange': 'BSE', 'segment': 'BSE_FO', 'trading_symbol': 'SENSEX50 30000 CE 03 DEC 26', 'expiry': pd.Timestamp('2026-12-03').value // 10**6},
        {'exchange': 'BSE', 'segment': 'BSE_FO', 'trading_symbol': 'SENSEX 80000 CE 10 DEC 26', 'expiry': pd.Timestamp('2026-12-10').value // 10**6},
    ]
    monkeypatch.setattr(mod.pd, 'read_json', lambda *_: pd.DataFrame(rows))
    s = strat(mod)
    s._fetch_expiry_dates()
    assert s.expiry_dates['SENSEX'] == date(2026, 12, 10)
    assert s.expiry_dates['NIFTY'] == date(2026, 12, 8)


def test_sensex_enters_only_on_its_expiry_day(mod, monkeypatch):
    s = strat(mod)
    s.expiry_dates = {'NIFTY': date(2026, 12, 8), 'SENSEX': date(2026, 12, 10)}

    def at(when):
        class Fixed(datetime):
            @classmethod
            def now(cls, tz=None):
                return when
        monkeypatch.setattr(mod, 'datetime', Fixed)
    at(datetime(2026, 12, 10, 10, 0))
    assert s.can_enter_new_trade('SENSEX') and not s.can_enter_new_trade('NIFTY')
    at(datetime(2026, 12, 8, 10, 0))
    assert not s.can_enter_new_trade('SENSEX') and s.can_enter_new_trade('NIFTY')


def test_option_chain_default_next_strikes(monkeypatch):
    for stub in STUBS:
        monkeypatch.setitem(sys.modules, stub, MagicMock())
    monkeypatch.delitem(sys.modules, 'OptionChainData', raising=False)
    ocd = importlib.import_module('OptionChainData')
    assert ocd.OptionChainData('NIFTY').next_strikes == 2
