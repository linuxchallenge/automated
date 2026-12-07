# pylint: disable=logging-fstring-interpolation, broad-exception-caught, line-too-long
"""Shifted put ratio (strategy-search #11b, ml_test/ratio_neutral.py + ratio_stress.py, 2026-12).

Rules (NIFTY backtested Nov 2021 - Nov 2026; SENSEX scaled, NOT backtested):
- Entry 15:00-15:20 on the last trading session before the nearest expiry. Missed window = no trade that week.
- K = spot rounded to the strike step. BUY 1 x PE at K + offset first, then SELL 2 x PE at K - offset.
  NIFTY offset 100 (step 50, lot 65); SENSEX offset 300 (step 100, lot 20) - same ~0.38% distance.
- Stop: combined MTM <= -3000 per lot, checked every 5 minutes -> close everything.
- Otherwise close everything at 15:20 on expiry day (buy back the shorts first, then sell the long).
Enabled per account from the positional Google Sheet: rows with stratergy = 'pr' (quantity = lots; shorts = 2 x lots).
The config-sheet hardstop blocks new entries only; open trades are still managed.
"""
import logging
import os
import traceback
from datetime import datetime, time, timedelta

import pandas as pd

import TelegramSend
import brokrage_calculator
import configuration
from exchange_state import ExchangeData
from OptionChainData import OptionChainData

STRATERGY = "pr"
PARAMS = {"NIFTY": dict(offset=100, step=50, lot=65), "SENSEX": dict(offset=300, step=100, lot=20)}
STOP_LOSS_PER_LOT = 3000          # rupees per lot (65 NIFTY / 20 SENSEX units)
ENTRY_START, ENTRY_END = time(15, 0), time(15, 20)
SHORT_PLACE_CUTOFF = time(15, 28)  # long filled but shorts not yet placed after this -> alert, no shorts
EXPIRY_EXIT = time(15, 20)
STOP_CHECK_INTERVAL = timedelta(minutes=5)
FIELDS = ["trade_state", "symbol", "expiry", "qty", "k", "long_strike", "short_strike", "entry_time",
          "long_order_id", "long_state", "long_price", "short_order_id", "short_state", "short_price",
          "close_short_order_id", "close_short_state", "close_short_price",
          "close_long_order_id", "close_long_state", "close_long_price", "exit_reason", "pnl",
          "long_placed", "short_placed", "close_short_placed", "close_long_placed"]


class PutRatioStratergy:
    def __init__(self, accounts, expiry_source):
        """accounts: all accounts of the positional sheet; expiry_source: the NiftyPositionalStrategy instance
        (its nifty_date_pd / sensex_date_pd, fetched once at startup, are reused instead of a second download)."""
        self.accounts = accounts
        self.expiry_source = expiry_source
        self.nfo_open = None
        self.last_stop_check = {}
        self.last_alert = {}
        self.next_session_cache = {}

    # ------------------------------------------------------------------ calendar
    def get_expiry(self, symbol):
        dates = self.expiry_source.sensex_date_pd if symbol == "SENSEX" else self.expiry_source.nifty_date_pd
        if dates is None or len(dates) == 0:
            return None
        return pd.Timestamp(dates[0]).date()

    def next_session(self, day):
        """First NFO trading day after `day` (weekends and exchange holidays skipped)."""
        if day in self.next_session_cache:
            return self.next_session_cache[day]
        d = day + timedelta(days=1)
        for _ in range(10):
            if d.weekday() < 5 and ExchangeData().is_nfo_holiday(d) is not True:
                break
            d += timedelta(days=1)
        self.next_session_cache[day] = d
        return d

    def is_entry_day(self, symbol, today):
        expiry = self.get_expiry(symbol)
        return expiry is not None and today < expiry and self.next_session(today) == expiry

    def is_market_open(self, now):
        if now.time() < time(9, 15) or now.time() > time(15, 30):
            return False
        if self.nfo_open is None or self.nfo_open[0] != now.date():
            self.nfo_open = (now.date(), ExchangeData().is_nfo_open())
        return bool(self.nfo_open[1])

    @staticmethod
    def strikes(symbol, spot):
        p = PARAMS[symbol]
        k = int(round(spot / p["step"]) * p["step"])
        return k, k + p["offset"], k - p["offset"]

    # ------------------------------------------------------------------ state file
    @staticmethod
    def state_path(account, symbol, expiry):
        return f"csv/put_ratio_{expiry}_{account}_{symbol}.csv"

    def load_state(self, account, symbol, expiry):
        path = self.state_path(account, symbol, expiry)
        if not os.path.exists(path):
            return None
        df = pd.read_csv(path, dtype=str, keep_default_na=False)  # empty fields stay "" (not NaN)
        if df.empty:
            return None
        st = df.iloc[0].to_dict()
        st["qty"] = int(float(st["qty"]))
        return st

    def save_state(self, account, symbol, expiry, st):
        os.makedirs("csv", exist_ok=True)
        pd.DataFrame([{f: st.get(f, "") for f in FIELDS}]).to_csv(self.state_path(account, symbol, expiry), index=False)

    # ------------------------------------------------------------------ alerts
    def alert(self, account, symbol, message, throttle=True):
        try:
            key = f"{account}_{symbol}_{message}"
            now = datetime.now()
            if throttle and key in self.last_alert and now - self.last_alert[key] < timedelta(hours=1):
                return
            self.last_alert[key] = now
            text = f"Put Ratio: {symbol} ({STRATERGY}) | {message}"
            logging.warning(text)
            chat_id = configuration.ConfigurationLoader.get_configuration().get(account + "_telegram")
            TelegramSend.telegram_send_api().send_message(chat_id, text)
        except Exception as e:  # never let an alert failure break the loop
            logging.error("Put ratio alert failed: %s", e)

    # ------------------------------------------------------------------ prices
    @staticmethod
    def fetch_chain(symbol, long_strike=0, short_strike=0, bse_expiry=None):
        """Option chain dict; PE prices of the two legs come from the existing prev_* fields:
        prev_atm_pe_price = PE at long_strike, prev_pe_strangle_price = PE at short_strike."""
        oc = OptionChainData(symbol)
        oc.set_bse_expiry_date_pd(bse_expiry)
        return oc.get_option_chain_info(long_strike, 0, short_strike, symbol)

    @staticmethod
    def leg_prices(chain):
        lp, sp = float(chain.get("prev_atm_pe_price") or 0), float(chain.get("prev_pe_strangle_price") or 0)
        return (lp, sp) if lp > 0 and sp > 0 else (None, None)

    @staticmethod
    def mtm(st, long_now, short_now, symbol):
        units = PARAMS[symbol]["lot"] * int(st["qty"])
        return (long_now - float(st["long_price"])) * units + 2 * (float(st["short_price"]) - short_now) * units

    # ------------------------------------------------------------------ main entry point
    def execute_strategy(self, place_order_obj, account_details):
        try:
            if account_details is None or account_details.empty or "stratergy" not in account_details.columns:
                return False
            rows = account_details[account_details["stratergy"] == STRATERGY]
            if rows.empty:
                return False
            now = datetime.now()
            if not self.is_market_open(now):
                return False
            for symbol in PARAMS:
                sym_rows = rows[(rows["Symbol"] == symbol) & (rows["Account"].isin(self.accounts))]
                if sym_rows.empty:
                    continue
                try:
                    self.run_symbol(symbol, sym_rows, place_order_obj, now)
                except Exception as e:
                    logging.error("Put ratio %s failed: %s\n%s", symbol, e, traceback.format_exc())
            return True
        except Exception as e:
            logging.error("Put ratio execute_strategy failed: %s\n%s", e, traceback.format_exc())
            return False

    def run_symbol(self, symbol, sym_rows, place_order_obj, now):
        expiry = self.get_expiry(symbol)
        if expiry is None:
            logging.error("Put ratio: no expiry for %s", symbol)
            return
        today, t = now.date(), now.time()
        states = {r["Account"]: self.load_state(r["Account"], symbol, expiry) for _, r in sym_rows.iterrows()}
        live = [s for s in states.values() if s is not None and s.get("trade_state") not in ("closed", "error")]
        entry_window = self.is_entry_day(symbol, today) and ENTRY_START <= t <= ENTRY_END
        want_entry = entry_window and not configuration.ConfigurationLoader.is_hard_stop() and \
            any(s is None for s in states.values())
        if not live and not want_entry:
            return
        check_stop = now - self.last_stop_check.get(symbol, datetime.min) >= STOP_CHECK_INTERVAL
        orders_in_flight = any(s["trade_state"] in ("entry_pending", "exit_pending") for s in live)
        expiry_exit_due = today >= expiry and t >= EXPIRY_EXIT
        # NSE/BSE rate limits: fetch only on the 5-minute stop cadence, unless entering or orders are in flight
        if not (want_entry or orders_in_flight or check_stop or expiry_exit_due):
            return
        if check_stop:
            self.last_stop_check[symbol] = now
        bse_expiry = pd.Timestamp(expiry) if symbol == "SENSEX" else None

        # strikes: from the live trade, else from the current spot
        if live:
            long_k, short_k = int(live[0]["long_strike"]), int(live[0]["short_strike"])
        else:
            base = self.fetch_chain(symbol, bse_expiry=bse_expiry)
            if not base or not base.get("spot_price"):
                logging.error("Put ratio: no option chain for %s", symbol)
                return
            _, long_k, short_k = self.strikes(symbol, float(base["spot_price"]))
        chain = self.fetch_chain(symbol, long_k, short_k, bse_expiry)
        long_px, short_px = self.leg_prices(chain or {})

        for _, r in sym_rows.iterrows():
            account, qty = r["Account"], int(r["quantity"])
            st = states[account]
            try:
                if st is None:
                    if want_entry and long_px is not None:
                        self.enter(account, symbol, expiry, qty, long_k, short_k, long_px, short_px, now, place_order_obj)
                    continue
                if st.get("trade_state") in ("closed", "error"):
                    continue
                self.manage(account, symbol, expiry, st, long_px, short_px, now, check_stop, place_order_obj)
            except Exception as e:
                logging.error("Put ratio %s %s: %s\n%s", account, symbol, e, traceback.format_exc())
                self.alert(account, symbol, f"Error: {e}")

    # ------------------------------------------------------------------ entry
    def enter(self, account, symbol, expiry, qty, long_k, short_k, long_px, short_px, now, place_order_obj):
        st = {f: "" for f in FIELDS}
        st.update(trade_state="entry_pending", symbol=symbol, expiry=str(expiry), qty=qty, k=(long_k + short_k) // 2,
                  long_strike=long_k, short_strike=short_k, entry_time=now.strftime("%Y-%m-%d %H:%M:%S"),
                  long_price=long_px, short_price=short_px, short_state="not_placed")
        oid = place_order_obj.buy_hedge_orders(account, long_k, "PE", symbol, qty, False)
        if oid == -1:
            st.update(trade_state="error", long_state="failed")
            self.save_state(account, symbol, expiry, st)
            self.alert(account, symbol, f"Entry BUY PE {long_k} x{qty} lot failed - no trade this week", throttle=False)
            return st
        st.update(long_order_id=oid, long_state="pending", long_placed=now.strftime("%Y-%m-%d %H:%M:%S"))
        self.save_state(account, symbol, expiry, st)  # persist the id before anything else can fail
        logging.info("Put ratio %s %s: BUY PE %s placed (%s), shorts follow once filled", account, symbol, long_k, oid)
        self.manage(account, symbol, expiry, st, long_px, short_px, now, False, place_order_obj)
        return st

    # ------------------------------------------------------------------ order status
    def poll(self, account, symbol, st, leg, now, place_order_obj):
        """Update <leg>_state / <leg>_price from the broker.
        Complete -> complete; Rejected / Cancelled / PartialRejected -> rejected; anything else (Open, APIError,
        NotFound, -1, ...) stays pending, with an alert once the leg has been pending for 5+ minutes."""
        status, price = place_order_obj.order_status(account, st[f"{leg}_order_id"], float(st[f"{leg}_price"] or 0))
        if status == "Complete":
            st[f"{leg}_state"] = "complete"
            if price and float(price) > 0:
                st[f"{leg}_price"] = float(price)
        elif status in ("Rejected", "Cancelled", "PartialRejected"):
            st[f"{leg}_state"] = "rejected"
        else:
            placed = st.get(f"{leg}_placed") or ""
            if placed and now - datetime.strptime(placed, "%Y-%m-%d %H:%M:%S") >= timedelta(minutes=5):
                self.alert(account, symbol, f"{leg} order {st[f'{leg}_order_id']} still '{status}' after 5+ min - check the broker order book")
        return status

    # ------------------------------------------------------------------ lifecycle
    def manage(self, account, symbol, expiry, st, long_px, short_px, now, check_stop, place_order_obj):
        qty, t = int(st["qty"]), now.time()
        state = st["trade_state"]

        if state == "entry_pending":
            if st["long_state"] == "pending":
                self.poll(account, symbol, st, "long", now, place_order_obj)
                if st["long_state"] == "rejected":
                    st["trade_state"] = "error"
                    self.alert(account, symbol, f"Entry BUY PE {st['long_strike']} rejected/cancelled - no trade this week", throttle=False)
            if st["long_state"] == "complete" and st["short_state"] == "not_placed":
                entry_date = datetime.strptime(st["entry_time"], "%Y-%m-%d %H:%M:%S").date()
                if now.date() != entry_date or t > SHORT_PLACE_CUTOFF:
                    # never sell the shorts on a later session (that would be an untested expiry-morning entry)
                    st["trade_state"] = "error"
                    self.alert(account, symbol, f"Long PE {st['long_strike']} bought but shorts not placed on the entry day - close the long manually", throttle=False)
                else:
                    if short_px is not None:
                        st["short_price"] = short_px
                    oid = place_order_obj.place_orders(account, int(st["short_strike"]), "PE", symbol, 2 * qty, False)
                    if oid == -1:
                        st.update(trade_state="error", short_state="failed")
                        self.alert(account, symbol, f"SELL 2x PE {st['short_strike']} failed - long PE {st['long_strike']} is open, manual action needed", throttle=False)
                    else:
                        st.update(short_order_id=oid, short_state="pending", short_placed=now.strftime("%Y-%m-%d %H:%M:%S"))
                        self.save_state(account, symbol, expiry, st)  # persist the id before polling
            if st["short_state"] == "pending":
                self.poll(account, symbol, st, "short", now, place_order_obj)
                if st["short_state"] == "rejected":
                    st["trade_state"] = "error"
                    self.alert(account, symbol, f"SELL 2x PE {st['short_strike']} rejected/cancelled - long PE {st['long_strike']} is open, manual action needed", throttle=False)
                elif st["short_state"] == "complete":
                    st["trade_state"] = "open"
                    self.alert(account, symbol, f"Entered: BUY {qty} x PE {st['long_strike']} @ {float(st['long_price']):.2f}, "
                                                f"SELL {2 * qty} x PE {st['short_strike']} @ {float(st['short_price']):.2f} | expiry {expiry}", throttle=False)
            self.save_state(account, symbol, expiry, st)
            return

        if state == "open":
            reason = None
            if now.date() >= expiry and t >= EXPIRY_EXIT:
                reason = "expiry"
            elif check_stop:
                if long_px is None:
                    self.alert(account, symbol, "No option prices - stop NOT checked this interval")
                else:
                    pnl = self.mtm(st, long_px, short_px, symbol)
                    logging.info("Put ratio %s %s MTM %.0f (stop %.0f)", account, symbol, pnl, -STOP_LOSS_PER_LOT * qty)
                    if pnl <= -STOP_LOSS_PER_LOT * qty:
                        reason = "stop"
            if reason:
                st.update(trade_state="exit_pending", exit_reason=reason, close_short_state="not_placed",
                          close_long_state="not_placed", close_short_price=short_px or "", close_long_price=long_px or "")
                self.save_state(account, symbol, expiry, st)  # exit decided: never re-decide it on the next pass
                logging.info("Put ratio %s %s: exit (%s)", account, symbol, reason)
                state = "exit_pending"
            else:
                return

        if state == "exit_pending":
            self.continue_exit(account, symbol, expiry, st, long_px, short_px, now, place_order_obj)
            self.save_state(account, symbol, expiry, st)

    def continue_exit(self, account, symbol, expiry, st, long_px, short_px, now, place_order_obj):
        qty = int(st["qty"])
        stamp = now.strftime("%Y-%m-%d %H:%M:%S")
        # 1) buy back the two short puts (re-placed if rejected / cancelled)
        if st["close_short_state"] in ("not_placed", "rejected"):
            if short_px is not None:
                st["close_short_price"] = short_px
            oid = place_order_obj.close_orders(account, int(st["short_strike"]), "PE", symbol, 2 * qty, False)
            if oid == -1:
                self.alert(account, symbol, f"EXIT buy-back 2x PE {st['short_strike']} failed - retrying next pass")
                return
            st.update(close_short_order_id=oid, close_short_state="pending", close_short_placed=stamp)
            self.save_state(account, symbol, expiry, st)
        if st["close_short_state"] == "pending":
            self.poll(account, symbol, st, "close_short", now, place_order_obj)
            if st["close_short_state"] == "rejected":
                self.alert(account, symbol, f"EXIT buy-back 2x PE {st['short_strike']} rejected/cancelled - re-placing next pass")
                return
        if st["close_short_state"] != "complete":
            return
        # 2) then sell the long put
        if st["close_long_state"] in ("not_placed", "rejected"):
            if long_px is not None:
                st["close_long_price"] = long_px
            oid = place_order_obj.close_hedge_orders(account, int(st["long_strike"]), "PE", symbol, qty, False)
            if oid == -1:
                self.alert(account, symbol, f"EXIT sell PE {st['long_strike']} failed - retrying next pass")
                return
            st.update(close_long_order_id=oid, close_long_state="pending", close_long_placed=stamp)
            self.save_state(account, symbol, expiry, st)
        if st["close_long_state"] == "pending":
            self.poll(account, symbol, st, "close_long", now, place_order_obj)
            if st["close_long_state"] == "rejected":
                self.alert(account, symbol, f"EXIT sell PE {st['long_strike']} rejected/cancelled - re-placing next pass")
                return
        if st["close_long_state"] == "complete":
            units = PARAMS[symbol]["lot"] * qty
            pnl = (float(st["close_long_price"]) - float(st["long_price"])) * units + \
                2 * (float(st["short_price"]) - float(st["close_short_price"])) * units
            st.update(trade_state="closed", pnl=round(pnl, 2))
            charges = self.record_pnl(account, symbol, st, pnl, units, now)
            self.alert(account, symbol, f"Closed ({st['exit_reason']}): P&L Rs {pnl:,.0f}, charges Rs {charges:,.0f}, net Rs {pnl - charges:,.0f} | "
                                        f"PE {st['long_strike']} {float(st['long_price']):.2f}->{float(st['close_long_price']):.2f}, "
                                        f"2x PE {st['short_strike']} {float(st['short_price']):.2f}->{float(st['close_short_price']):.2f}", throttle=False)

    @staticmethod
    def record_pnl(account, symbol, st, pnl, units, now):
        """Append the closed trade to pnl/consolidated_pnl_<MM>.csv (same columns as NiftyPositionalStrategy).
        Returns the charges (brokerage, STT, exchange, GST, stamp) for both legs."""
        charges = 0.0
        try:
            charges = brokrage_calculator.calculate_equity_options(
                float(st["long_price"]), float(st["close_long_price"]), units)["total_charges"] + \
                brokrage_calculator.calculate_equity_options(
                    float(st["close_short_price"]), float(st["short_price"]), 2 * units)["total_charges"]
            row = {"Date": now.strftime("%Y-%m-%d"), "Account": account, "Symbol": symbol, "Quantity": int(st["qty"]),
                   "NumberofTrade": 1, "TotalPNL": round(pnl, 2), "Brokarge": round(charges, 2),
                   "CloseTime": now.strftime("%Y-%m-%d %H:%M:%S"), "Stratergy": f"{symbol.lower()}_{STRATERGY}",
                   "NetPNL": round(pnl - charges, 2)}
            os.makedirs("pnl", exist_ok=True)
            file_name = f"pnl/consolidated_pnl_{now.strftime('%m')}.csv"
            df = pd.DataFrame([row])
            if os.path.exists(file_name):
                df = pd.concat([pd.read_csv(file_name), df], ignore_index=True)
            df.to_csv(file_name, index=False)
        except Exception as e:  # P&L bookkeeping must never block the exit
            logging.error("Put ratio P&L record failed for %s %s: %s", account, symbol, e)
        return charges
