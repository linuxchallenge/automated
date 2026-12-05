"""AutoStraddle enters only on the fetched expiry day (2026-12, 5-year backtest). Mocked: no broker, no network."""
import importlib
import sys
from datetime import date, datetime
from unittest.mock import MagicMock

import pytest

STUBS = ['SmartApi', 'pyotp', 'login', 'TelegramSend', 'angel_one.credentials', 'configuration',
         'brokrage_calculator', 'py5paisa', 'py5paisa.order', 'kiteconnect', 'fivepaisa.credentials',
         'zerodha.credentials', 'upstox.credentials', 'PlaceOrder', 'OptionChainData', 'exchange_state']


@pytest.fixture
def strat(monkeypatch):
    for stub in STUBS:
        monkeypatch.setitem(sys.modules, stub, MagicMock())
    monkeypatch.delitem(sys.modules, 'AutoStraddleStrategy', raising=False)
    mod = importlib.import_module('AutoStraddleStrategy')
    s = object.__new__(mod.AutoStraddleStrategy)
    s.expiry_dates = {'NIFTY': date(2026, 12, 8)}          # a Tuesday

    def at(when):
        class Fixed(datetime):
            @classmethod
            def now(cls, tz=None):
                return when
        monkeypatch.setattr(mod, 'datetime', Fixed)
    return s, at


def test_enters_on_expiry_day_before_cutoff(strat):
    s, at = strat
    at(datetime(2026, 12, 8, 10, 0))
    assert s.can_enter_new_trade('NIFTY')
    at(datetime(2026, 12, 8, 13, 31))                      # expiry-day cutoff 13:30 still applies
    assert not s.can_enter_new_trade('NIFTY')


@pytest.mark.parametrize('day', [date(2026, 12, 7), date(2026, 12, 9), date(2026, 12, 10)])
def test_no_entry_on_other_days(strat, day):
    s, at = strat
    at(datetime(day.year, day.month, day.day, 10, 0))
    assert not s.can_enter_new_trade('NIFTY')


def test_no_entry_when_expiry_fetch_failed(strat):
    s, at = strat
    s.expiry_dates = {}                                    # fetch failed: don't trust the weekday fallback
    at(datetime(2026, 12, 10, 10, 0))                      # Thursday, the stale fallback weekday
    assert not s.can_enter_new_trade('NIFTY')
