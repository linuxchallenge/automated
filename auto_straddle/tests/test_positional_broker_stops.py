"""Broker-side stop-loss (SL limit BUY) orders for NiftyPositionalStrategy, PlaceOrder and the broker wrappers.
Everything is mocked: no broker login, no network, no real orders. Trade files go to a temp directory."""
import importlib
import os
import sys
from datetime import datetime
from unittest.mock import MagicMock

import pandas as pd
import pytest

STUBS = ['SmartApi', 'pyotp', 'login', 'TelegramSend', 'angel_one.credentials', 'configuration',
         'brokrage_calculator', 'py5paisa', 'py5paisa.order', 'kiteconnect', 'fivepaisa.credentials',
         'zerodha.credentials', 'upstox.credentials']


@pytest.fixture
def stub(monkeypatch):
    for name in STUBS:
        monkeypatch.setitem(sys.modules, name, MagicMock())

    def _import(name):
        monkeypatch.delitem(sys.modules, name, raising=False)
        return importlib.import_module(name)
    return _import


@pytest.fixture
def env(stub, monkeypatch, tmp_path):
    mod = stub('NiftyPositionalStrategy')
    monkeypatch.chdir(tmp_path)
    os.makedirs('csv')
    monkeypatch.setattr(mod.t, 'sleep', lambda *_: None)
    s = object.__new__(mod.NiftyPositionalStrategy)
    s.symbol, s.stratergy, s.accounts, s.last_error_sent = 'NIFTY', 'as', ['avanthi'], {}
    s.get_next_nifty_expiry = lambda: pd.Timestamp('2026-12-08')
    # send_error_message is deliberately NOT mocked: it renames the trade file away, so a regression
    # that used it for broker-stop alerts must fail test_alerts_never_park_the_trade_file below.

    def at(when):
        class Fixed(datetime):
            @classmethod
            def now(cls, tz=None):
                return when
        monkeypatch.setattr(mod, 'datetime', Fixed)
    at(datetime(2026, 12, 7, 13, 10))
    return mod, s, at


def open_trade(s, account='avanthi', ce=(24000, 100.0), pe=(24000, 95.0), extra=None):
    row = {'account': account, 'symbol': 'NIFTY', 'quantity': 2, 'trade_state': 'open', 'expiry': '2026-12-08',
           'strangle_ce_strike': ce[0], 'strangle_ce_price': ce[1], 'strangle_pe_strike': pe[0], 'strangle_pe_price': pe[1],
           'ce_open_state': 'open', 'pe_open_state': 'open', 'ce_close_state': 'None', 'pe_close_state': 'None',
           'ce_close_order_id': -1, 'pe_close_order_id': -1, 'strangle_ce_close_price': None, 'strangle_pe_close_price': None,
           'hedge_ce_price': -1, 'hedge_pe_price': -1, 'open_time': '2026-12-07 13:00:00', 'close_time': None}
    row.update(extra or {})
    s.store_sold_options_info(pd.DataFrame([row]), account)


def load(s, account='avanthi'):
    return s.read_existing_sold_options_info(s.get_sold_options_file_path(account, 'NIFTY'))


def sent(mod):
    calls = mod.TelegramSend.telegram_send_api.return_value.send_message.call_args_list
    return [c.args[1] for c in calls]


def broker(status='Open', price=0.0, sl_ids=('SL1', 'SL2')):
    po = MagicMock()
    po.place_sl_buy.side_effect = list(sl_ids) + ['SLX'] * 5
    po.order_status.return_value = (status, price)
    po.close_orders.return_value = 'CLOSE1'
    po.cancel_order.return_value = True
    return po


# ---------------------------------------------------------------- prices
def test_sl_prices_full_stop_and_20pct_limit(env):
    mod, s, _ = env
    trigger, limit = s._sl_prices(100.0)                 # as: 4000 / 65 = 61.54 pts
    assert trigger == 161.55 and limit == 193.9
    s.stratergy = 'fr'
    assert s._sl_prices(20.0)[0] == 58.5                 # fr: 2500 / 65 = 38.46 pts
    s.symbol, s.stratergy = 'SENSEX', 'as'
    assert s._sl_prices(300.0)[0] == 500.0               # SENSEX lot 20: 4000 / 20 = 200 pts


# ---------------------------------------------------------------- placement and daily refresh
def test_places_one_stop_per_open_leg(env):
    mod, s, _ = env
    open_trade(s)
    po = broker()
    s._manage_broker_stops(load(s), 'avanthi', 2, po)
    calls = po.place_sl_buy.call_args_list
    assert [(c.args[1], c.args[2], c.args[4], c.args[5], c.args[6]) for c in calls] == \
        [(24000, 'CE', 2, 161.55, 193.9), (24000, 'PE', 2, 156.55, 187.9)]
    df = load(s).iloc[-1]
    assert (df.ce_sl_order_id, df.pe_sl_order_id, df.ce_sl_state, df.ce_sl_date) == ('SL1', 'SL2', 'pending', '2026-12-07')


def test_same_day_checks_status_without_replacing(env):
    mod, s, _ = env
    open_trade(s)
    po = broker()
    s._manage_broker_stops(load(s), 'avanthi', 2, po)
    s._manage_broker_stops(load(s), 'avanthi', 2, po)
    assert po.place_sl_buy.call_count == 2                # not placed again
    assert po.order_status.call_count == 2                # both legs checked on the second run


def test_new_day_places_fresh_stops(env):
    mod, s, at = env
    open_trade(s)
    po = broker()
    s._manage_broker_stops(load(s), 'avanthi', 2, po)
    at(datetime(2026, 12, 8, 9, 20))                      # expiry-day morning: yesterday's DAY orders expired
    s._manage_broker_stops(load(s), 'avanthi', 2, po)
    assert po.place_sl_buy.call_count == 4
    assert load(s).iloc[-1].ce_sl_date == '2026-12-08'


def test_no_stops_outside_session_or_when_not_open(env):
    mod, s, at = env
    open_trade(s)
    po = broker()
    at(datetime(2026, 12, 7, 15, 25))
    s._manage_broker_stops(load(s), 'avanthi', 2, po)
    at(datetime(2026, 12, 7, 13, 10))
    open_trade(s, extra={'trade_state': 'open_pending'})
    s._manage_broker_stops(load(s), 'avanthi', 2, po)
    po.place_sl_buy.assert_not_called()


def test_failed_placement_is_retried_and_alerted(env):
    mod, s, _ = env
    open_trade(s, pe=(24000, -1))                         # CE-only trade
    po = broker(sl_ids=(-1,))
    s._manage_broker_stops(load(s), 'avanthi', 2, po)
    assert load(s).iloc[-1].ce_sl_state == 'failed'
    assert any('placement failed' in m for m in sent(mod))
    s._manage_broker_stops(load(s), 'avanthi', 2, po)     # next run retries
    assert po.place_sl_buy.call_count == 2
    assert load(s).iloc[-1].ce_sl_state == 'pending'


# ---------------------------------------------------------------- stop filled -> close the rest
def test_filled_stop_closes_only_the_other_leg(env):
    mod, s, _ = env
    open_trade(s)
    po = broker()
    s._manage_broker_stops(load(s), 'avanthi', 2, po)
    # CE stop filled at 162.0; PE stop open until cancelled, then reported cancelled
    po.order_status.side_effect = lambda acc, oid, old: ('Complete', 162.0) if oid == 'SL1' else \
        (('Rejected', -1) if po.cancel_order.called else ('Open', 0))
    s._manage_broker_stops(load(s), 'avanthi', 2, po)
    po.close_orders.assert_called_once()
    assert po.close_orders.call_args.args[2] == 'PE'      # only PE bought back
    po.cancel_order.assert_called_once_with('avanthi', 'SL2')
    df = load(s).iloc[-1]
    assert (df.trade_state, df.ce_close_state, df.strangle_ce_close_price, df.ce_sl_state, df.pe_sl_state) == \
        ('closing', 'closed', 162.0, 'filled', 'cancelled')


# ---------------------------------------------------------------- strategy close cancels the stops first
def test_close_cancels_stops_then_buys_back(env):
    mod, s, _ = env
    open_trade(s)
    po = broker()
    s._manage_broker_stops(load(s), 'avanthi', 2, po)
    po.order_status.return_value = ('Rejected', -1)       # cancelled
    s._close_position(load(s), 'avanthi', 2, po)
    assert {c.args[1] for c in po.cancel_order.call_args_list} == {'SL1', 'SL2'}
    assert sorted(c.args[2] for c in po.close_orders.call_args_list) == ['CE', 'PE']


def test_close_skips_leg_whose_stop_filled_during_cancel(env):
    mod, s, _ = env
    open_trade(s)
    po = broker()
    s._manage_broker_stops(load(s), 'avanthi', 2, po)
    po.order_status.side_effect = lambda acc, oid, old: ('Complete', 170.0) if oid == 'SL2' else ('Rejected', -1)
    s._close_position(load(s), 'avanthi', 2, po)
    assert [c.args[2] for c in po.close_orders.call_args_list] == ['CE']   # PE already bought by its stop
    assert load(s).iloc[-1].strangle_pe_close_price == 170.0


def test_unconfirmed_cancel_alerts(env):
    mod, s, _ = env
    open_trade(s, pe=(24000, -1))
    po = broker()
    s._manage_broker_stops(load(s), 'avanthi', 2, po)
    po.cancel_order.return_value = False
    po.order_status.return_value = ('Open', 0)            # still live
    s._close_position(load(s), 'avanthi', 2, po)
    assert any('cancel it manually' in m for m in sent(mod))
    assert load(s).iloc[-1].ce_sl_state == 'cancel_unconfirmed'


def test_close_without_stops_unchanged(env):
    mod, s, _ = env
    open_trade(s, account='dummy')
    po = broker()
    s._close_position(load(s, 'dummy'), 'dummy', 2, po)
    po.cancel_order.assert_not_called()
    assert sorted(c.args[2] for c in po.close_orders.call_args_list) == ['CE', 'PE']


def test_stops_off_by_default(env):
    mod, s, _ = env
    assert mod.BROKER_STOP_ACCOUNTS == set()


# ---------------------------------------------------------------- PlaceOrder split + routing
def test_place_sl_buy_splits_at_freeze_limit_and_cancels_on_failure(stub, monkeypatch):
    mod = stub('PlaceOrder')
    monkeypatch.setattr(mod.time, 'sleep', lambda *_: None)
    po = mod.PlaceOrder()
    po.obj_3 = MagicMock()
    po.obj_3.place_sl_buy_order.side_effect = ['A', 'B']
    assert po.place_sl_buy('avanthi', 24000, 'CE', 'NIFTY', 30, 161.55, 193.9) == 'A,B'
    assert [c.args[1] for c in po.obj_3.place_sl_buy_order.call_args_list] == [27 * 65, 3 * 65]
    po.obj_3.place_sl_buy_order.side_effect = ['A', -1]
    po.obj_3.cancel_order.return_value = True
    assert po.place_sl_buy('avanthi', 24000, 'CE', 'NIFTY', 30, 161.55, 193.9) == -1
    po.obj_3.cancel_order.assert_called_once_with('A')


def test_cancel_order_handles_split_ids(stub):
    mod = stub('PlaceOrder')
    po = mod.PlaceOrder()
    po.obj_1 = MagicMock()
    po.obj_1.cancel_order.side_effect = [True, False]
    assert po.cancel_order('deepti', 'X,Y') is False
    assert [c.args[0] for c in po.obj_1.cancel_order.call_args_list] == ['X', 'Y']


# ---------------------------------------------------------------- broker wrappers
def token_df(sym='NIFTY25DEC24000CE', lot=65):
    return pd.DataFrame([{'symbol': sym, 'token': '123', 'lotsize': lot, 'expiry': '2099-12-31'}])


def test_angel_sl_order_params(stub):
    mod = stub('angel_one.angelone_api')
    api = object.__new__(mod.angelone_api)
    api.obj = MagicMock()
    api.obj.placeOrder.return_value = 'AO1'
    api.getTokenInfo = lambda *a, **k: token_df()
    assert api.place_sl_buy_order('NIFTY', 130, 24000, 'CE', 161.55, 193.9) == 'AO1'
    p = api.obj.placeOrder.call_args.args[0]
    assert (p['variety'], p['ordertype'], p['transactiontype'], p['triggerprice'], p['price'], p['producttype'], p['exchange']) == \
        ('STOPLOSS', 'STOPLOSS_LIMIT', 'BUY', 161.55, 193.9, 'CARRYFORWARD', 'NFO')
    api.obj.cancelOrder.return_value = {'status': True}
    assert api.cancel_order('AO1') is True
    api.obj.cancelOrder.assert_called_once_with('AO1', 'STOPLOSS')


def test_zerodha_sl_order_params(stub):
    mod = stub('zerodha.zerodha_api')
    api = object.__new__(mod.zerodha_api)
    api.kite = MagicMock()
    api.kite.place_order.return_value = 'Z1'
    api.getTokenInfo = lambda *a, **k: token_df(sym='SENSEX25DEC80000CE', lot=20)
    assert api.place_sl_buy_order('SENSEX', 40, 80000, 'CE', 500.0, 600.0) == 'Z1'
    kw = api.kite.place_order.call_args.kwargs
    assert (kw['order_type'], kw['trigger_price'], kw['price'], kw['exchange'], kw['transaction_type'], kw['product']) == \
        (api.kite.ORDER_TYPE_SL, 500.0, 600.0, api.kite.EXCHANGE_BFO, api.kite.TRANSACTION_TYPE_BUY, api.kite.PRODUCT_NRML)
    assert api.cancel_order('Z1') is True
    api.kite.cancel_order.side_effect = RuntimeError('already complete')
    assert api.cancel_order('Z1') is False


def test_fivepaisa_sl_order_and_cancel_by_exchange_id(stub):
    mod = stub('fivepaisa.fivepaise_api')
    api = object.__new__(mod.fivepaise_api)
    api.account, api.obj = 'leelu', MagicMock()
    api._fix_shared_payload_bug = MagicMock()
    api.getTokenInfo = lambda *a, **k: {'ScripCode': '456', 'LotSize': 65}
    api.obj.place_order.return_value = {'BrokerOrderID': 789, 'Message': 'ok'}
    assert api.place_sl_buy_order('NIFTY', 130, 24000, 'PE', 156.55, 187.9) == 789
    kw = api.obj.place_order.call_args.kwargs
    assert (kw['OrderType'], kw['Price'], kw['StopLossPrice'], kw['IsStopLossOrder'], kw['Exchange']) == ('B', 187.9, 156.55, True, 'N')
    api._fix_shared_payload_bug.assert_called()           # payload reset so the SL fields can't leak into later orders
    api.obj.order_book.return_value = [{'BrokerOrderId': 789, 'ExchOrderID': '1100000012345'}]
    api.obj.cancel_order.return_value = {'Status': 0}
    assert api.cancel_order(789) is True
    api.obj.cancel_order.assert_called_once_with(exch_order_id='1100000012345')


# ---------------------------------------------------------------- alerts must not quarantine the trade
@pytest.mark.parametrize('scenario', ['filled', 'place_failed', 'cancel_unconfirmed'])
def test_broker_stop_alerts_never_use_send_error_message(env, scenario):
    """send_error_message parks the trade's tracking file (and would orphan a live position). Today that
    rename is a no-op for nifty_pos_* filenames, so assert the call itself is never made rather than the
    file side effect - otherwise this test passes for the wrong reason."""
    mod, s, _ = env
    live = s.get_sold_options_file_path('avanthi', 'NIFTY')
    s.send_error_message = MagicMock(wraps=s.send_error_message)
    open_trade(s)
    if scenario == 'place_failed':
        s._manage_broker_stops(load(s), 'avanthi', 2, broker(sl_ids=(-1, -1)))
    else:
        po = broker()
        s._manage_broker_stops(load(s), 'avanthi', 2, po)
        if scenario == 'filled':
            po.order_status.side_effect = lambda a, oid, o: ('Complete', 162.0) if oid == 'SL1' else ('Rejected', -1)
            s._manage_broker_stops(load(s), 'avanthi', 2, po)
        else:
            po.cancel_order.return_value = False
            po.order_status.return_value = ('Open', 0)
            s._close_position(load(s), 'avanthi', 2, po)
    s.send_error_message.assert_not_called()
    assert sent(mod), 'no Telegram alert was sent'
    assert os.path.exists(live) and not os.path.exists(
        live.replace('nifty_pos_options_info', 'nifty_pos_options_info_error'))


def test_expiry_close_pl_uses_settlement_prices_and_persists(env):
    """Regression (10 Dec 2026): expiry P/L treated an ITM PE as worthless and the close was never saved."""
    mod, s, at = env
    at(datetime(2026, 12, 8, 15, 24))
    flags = [f"/tmp/{k}_2026-12-08_avanthi_NIFTY_as.flag" for k in ('expiry_closing_processed', 'pl_message_sent')]
    for f in flags:
        if os.path.exists(f):
            os.remove(f)
    os.makedirs('pnl')
    mod.brokrage_calculator.calculate_equity_options.return_value = {'total_charges': 0.0}
    s.check_if_trade_is_executed = MagicMock()
    open_trade(s)  # CE 24000 @ 100, PE 24000 @ 95, quantity 2
    try:
        s._execute_for_account('avanthi', {'spot_price': 23800}, 2, 'NIFTY', MagicMock())
    finally:
        for f in flags:
            if os.path.exists(f):
                os.remove(f)

    row = load(s).iloc[-1]
    assert row['trade_state'] == 'closed'
    assert row['strangle_ce_close_price'] == 0 and row['strangle_pe_close_price'] == 200
    msg = sent(mod)[-1]
    assert 'CE P/L: 13000.00' in msg and 'PE P/L: -13650.00' in msg and 'Total P/L: -650.00' in msg
    assert pd.read_csv('pnl/consolidated_pnl_12.csv')['TotalPNL'].iloc[-1] == -650
