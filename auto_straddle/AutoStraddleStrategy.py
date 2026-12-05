"""Module providing a function for far cell"""

# pylint: disable=W1203
# pylint: disable=W0718
# pylint: disable=C0301
# pylint: disable=C0116
# pylint: disable=C0115
# pylint: disable=C0103
# pylint: disable=W0105
# pylint: disable=C0302



import traceback
from datetime import datetime, time, timedelta
import os
import logging
import time as t
#from PlaceOrder import PlaceOrder
import pandas as pd
import TelegramSend
import configuration
from exchange_state import ExchangeData
import brokrage_calculator

#from OptionChainData import OptionChainData
#from pathlib import Path
#from PlaceOrder import PlaceOrder




# Set up logging
logger = logging.getLogger(__name__)

# For nifty return 50, for bank nifty return 100, for finnifty return 50
def get_strike_interval(symbol):
    if symbol == "NIFTY":
        return 50
    if symbol == "BANKNIFTY":
        return 100
    if symbol == "FINNIFTY":
        return 50
    if symbol == "MIDCPNIFTY":
        return 25
    if symbol == "SENSEX":
        return 100
    return 0


class AutoStraddleStrategy:
    # Single-leg trades sell this many strikes from ATM. SENSEX uses 3 (300 pts, ~0.4%) to match NIFTY's 2 x 50 in %.
    NEXT_STRIKES = {'SENSEX': 3}

    def next_strikes(self, symbol):
        return self.NEXT_STRIKES.get(symbol, 2)

    def next_offset(self, symbol):
        return self.next_strikes(symbol) * get_strike_interval(symbol)

    @staticmethod
    def trend_symbol(symbol):
        """Index whose Alligator trend gates entries. SENSEX has no Alligator feed; it moves with NIFTY."""
        return "NIFTY" if symbol == "SENSEX" else symbol

    def __init__(self, accounts, symbols):
        self.accounts = accounts
        self.symbols = symbols
        # Variable stores if NSO is open or not
        self.nso_open = None
        # Cache for expiry dates
        self.expiry_dates = {}
        # Tracks (account, symbol) already alerted about an order still pending at window close
        self.pending_alert_sent = set()
        self._fetch_expiry_dates()

    def loss_limit(self, symbol):
        if symbol == "NIFTY":
            return -2000
        if symbol == "BANKNIFTY":
            return -2000
        if symbol == "FINNIFTY":
            return -2000
        if symbol == "MIDCPNIFTY":
            return -750
        if symbol == "SENSEX":
            return -2000
        logging.error(f"Symbol {symbol} not found in loss limit")
        return -2000

    def _fetch_expiry_dates(self):
        """Fetch expiry dates from Upstox API and cache them"""
        try:
            fileurl = 'https://assets.upstox.com/market-quote/instruments/exchange/complete.json.gz'
            symboldf = pd.read_json(fileurl)

            # Filter for NSE FO segment
            nse_fo = symboldf[(symboldf['exchange'] == 'NSE') & (symboldf['segment'] == 'NSE_FO')]

            # Get expiry dates for each symbol
            for symbol in ["NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"]:
                symbol_data = nse_fo[nse_fo['trading_symbol'].str.startswith(symbol)]
                if not symbol_data.empty:
                    expiry_dates = sorted(symbol_data['expiry'].unique())
                    if expiry_dates:
                        # Convert to datetime and get the nearest expiry
                        nearest_expiry = pd.to_datetime(expiry_dates[0], unit='ms').date()
                        self.expiry_dates[symbol] = nearest_expiry
                        logging.info(f"Fetched expiry for {symbol}: {nearest_expiry}")

            # SENSEX weekly options trade on BSE (regex excludes SENSEX50)
            bse_fo = symboldf[(symboldf['exchange'] == 'BSE') & (symboldf['segment'] == 'BSE_FO')]
            sensex = bse_fo[bse_fo['trading_symbol'].str.match(r'SENSEX\b')]
            if not sensex.empty:
                self.expiry_dates["SENSEX"] = pd.to_datetime(sorted(sensex['expiry'].unique())[0], unit='ms').date()
                logging.info(f"Fetched expiry for SENSEX: {self.expiry_dates['SENSEX']}")

        except Exception as e:
            logging.error(f"Error fetching expiry dates: {e}")
            # Fallback to empty dict, will use weekday-based logic as backup

    def is_expiry_day(self, symbol):
        """Check if today is expiry day for the given symbol"""
        today = datetime.now().date()
        expiry_date = self.expiry_dates.get(symbol)
        if expiry_date:
            return today == expiry_date
        # Fallback to weekday-based check if API fetch failed
        expiry_weekday = {"NIFTY": 3, "BANKNIFTY": 2, "FINNIFTY": 1, "MIDCPNIFTY": 0}
        return datetime.now().weekday() == expiry_weekday.get(symbol, -1)

    def can_enter_new_trade(self, symbol):
        """Check if new trades can be entered based on time restrictions"""
        if configuration.ConfigurationLoader.is_hard_stop():
            logging.info(f"{symbol}: hardstop is on, no AutoStraddle entry")
            return False
        # Expiry days only (5-year backtest, ml_test/oos_5y.py: every other day type loses after costs).
        # Uses the fetched expiry only; the weekday fallback in is_expiry_day is out of date (NIFTY moved to Tuesday).
        if self.expiry_dates.get(symbol) != datetime.now().date():
            logging.debug(f"{symbol}: not expiry day ({self.expiry_dates.get(symbol)}), no AutoStraddle entry")
            return False
        current_time = datetime.now().time()
        if self.is_expiry_day(symbol):
            # On expiry day, don't enter after 1:30 PM
            if current_time > time(13, 30):
                logging.info(f"Not entering new trade for {symbol} - expiry day after 1:30 PM")
                return False
        else:
            # On other days, don't enter after 1:00 PM
            if current_time > time(13, 0):
                logging.info(f"Not entering new trade for {symbol} - after 1:00 PM")
                return False
        return True

    def isBearish(self, option_chain_analyzer):
        if option_chain_analyzer['pe_to_ce_ratio'] < 0.7:
            return True
        return False

    def isBullish(self, option_chain_analyzer):
        if option_chain_analyzer['pe_to_ce_ratio'] > 1.4:
            return True
        return False

    def send_error_message(self, account, symbol, error_message):
        sold_options_file_path = self.get_sold_options_file_path(account, symbol)

        x = TelegramSend.telegram_send_api()

        telegram_group = account + "_telegram"

        id1 = configuration.ConfigurationLoader.get_configuration().get(telegram_group)

        # Send profit loss over telegramsend send_message
        x.send_message(id1, f"❌ Auto Straddle: {symbol} | {error_message}")

        if os.path.exists(sold_options_file_path):
            # Since trade is closed rename the file to sold_options_info_error
            os.rename(sold_options_file_path,
                    sold_options_file_path.replace("sold_options_info", "sold_options_info_error"))
        else:
            # In sold_options_file_path append error
            error_options_file_path = self.get_error_options_file_path(account, symbol)

            # Create empty file error_options_file_path with UTF-8 encoding
            with open(error_options_file_path, 'w', encoding='utf-8') as _:
                pass

    def send_pending_order_alert(self, account, symbol):
        """Alert that an order is still unfilled as the strategy window closes.

        Unlike send_error_message this leaves the sold options file untouched, so
        the order keeps being tracked.
        """
        x = TelegramSend.telegram_send_api()

        telegram_group = account + "_telegram"

        id1 = configuration.ConfigurationLoader.get_configuration().get(telegram_group)

        x.send_message(id1, f"⏳ Auto Straddle: {symbol} | order still unfilled at window close | check manually")

    def check_if_trade_is_executed(self, account, symbol, place_order_obj):

        error_path = self.get_error_options_file_path(account, symbol)
        if os.path.exists(error_path):
            return False

        # Check if the trade is executed
        # Example: Check if the order is executed by calling get_order_status
        # order_id = place_order_obj.place_orders(account, atm_ce_strike, pe_ce, symbol, qty)
        # status, price = place_order_obj.get_order_status(order_id)
        # return True if the order is executed, else False
        error_in_order = False
        error_messages = []
        pending_order = False
        sold_options_file_path = self.get_sold_options_file_path(account, symbol)
        if os.path.exists(sold_options_file_path):
            # If the file exists, read its contents and populate sold_options_info
            existing_sold_options_info = self.read_existing_sold_options_info(sold_options_file_path)
            if existing_sold_options_info.iloc[-1]['pe_open_state'] == 'open':
                order_status, price = place_order_obj.order_status(account,
                            existing_sold_options_info.iloc[-1]['pe_open_order_id'],
                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'atm_pe_price'])
                if order_status == 'Complete':
                    existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'pe_open_state'] = 'closed'
                    existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'atm_pe_price'] = price
                elif order_status == 'Open':
                    # Order is resting at the exchange, not a failure - re-check next loop
                    pending_order = True
                else:
                    error_in_order = True
                    pe_strike = existing_sold_options_info.iloc[-1]['atm_pe_strike']
                    error_messages.append(f"PE Entry {order_status} | Strike: {pe_strike}")

            if existing_sold_options_info.iloc[-1]['ce_open_state'] == 'open':

                t.sleep(3) # Sleep for 3 seconds
                order_status, price = place_order_obj.order_status(account,
                            existing_sold_options_info.iloc[-1]['ce_open_order_id'],
                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'atm_ce_price'])
                if order_status == 'Complete':
                    existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'ce_open_state'] = 'closed'
                    existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'atm_ce_price'] = price
                elif order_status == 'Open':
                    # Order is resting at the exchange, not a failure - re-check next loop
                    pending_order = True
                else:
                    error_in_order = True
                    ce_strike = existing_sold_options_info.iloc[-1]['atm_ce_strike']
                    error_messages.append(f"CE Entry {order_status} | Strike: {ce_strike}")

            if existing_sold_options_info.iloc[-1]['pe_close_state'] == 'open':
                order_status, price = place_order_obj.order_status(account,
                        existing_sold_options_info.iloc[-1]['pe_close_order_id'],
                        existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'atm_pe_close_price'])
                if order_status == 'Complete':
                    existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'pe_close_state'] = 'closed'
                    existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'atm_pe_close_price'] = price
                elif order_status == 'Open':
                    # Order is resting at the exchange, not a failure - re-check next loop
                    pending_order = True
                else:
                    error_in_order = True
                    pe_strike = existing_sold_options_info.iloc[-1]['atm_pe_strike']
                    error_messages.append(f"PE Exit {order_status} | Strike: {pe_strike}")

            if existing_sold_options_info.iloc[-1]['ce_close_state'] == 'open':
                t.sleep(3) # Sleep for 3 seconds
                order_status, price = place_order_obj.order_status(account,
                        existing_sold_options_info.iloc[-1]['ce_close_order_id'],
                        existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'atm_ce_close_price'])
                if order_status == 'Complete':
                    existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'ce_close_state'] = 'closed'
                    existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'atm_ce_close_price'] = price
                elif order_status == 'Open':
                    # Order is resting at the exchange, not a failure - re-check next loop
                    pending_order = True
                else:
                    error_in_order = True
                    ce_strike = existing_sold_options_info.iloc[-1]['atm_ce_strike']
                    error_messages.append(f"CE Exit {order_status} | Strike: {ce_strike}")

            if error_in_order:

                self.store_sold_options_info(existing_sold_options_info, account, symbol)

                error_message = " | ".join(error_messages)
                self.send_error_message(account, symbol, error_message)
                # If there was an error in order, rename the file so that it doesn't block future trades
                if os.path.exists(sold_options_file_path):
                    os.rename(sold_options_file_path,
                             sold_options_file_path.replace("sold_options_info", "sold_options_info_error"))
                return False

            self.store_sold_options_info(existing_sold_options_info, account, symbol)

            if pending_order:
                # A leg is still open at the exchange - keep the file intact and
                # re-check on the next loop instead of alerting
                logging.info(f"Order still open for account {account} {symbol}, will re-check next loop")

                # Option strategy window ends at 15:29, so this is the last chance to
                # flag an order that never filled. File is left alone either way.
                if (datetime.now().time() > time(15, 27)
                        and (account, symbol) not in self.pending_alert_sent):
                    self.pending_alert_sent.add((account, symbol))
                    logging.warning(f"Order still unfilled at window close for {account} {symbol}")
                    self.send_pending_order_alert(account, symbol)

                return False

            return True

        return True

    def execute_strategy(self, option_chain_analyzer, symbol, account, quantity, place_order_obj, index_future_stratergy):
        try:
            if account not in self.accounts:
                raise ValueError(f"Error: Account '{account}' not valid. Choose from {self.accounts}")

            start_hour = configuration.ConfigurationLoader.get_configuration().get("autostraddle_hour")
            start_min = configuration.ConfigurationLoader.get_configuration().get("autostraddle_min")

            # Extract relevant information from option_chain_analyzer
            spot_price = option_chain_analyzer['spot_price']
            atm_ce_strike = option_chain_analyzer['atm_strike']
            atm_pe_strike = option_chain_analyzer['atm_strike']

            # Implement your auto straddle strategy logic here
            # Example: Sell ATM call and put options after 9:30 AM
            current_time = datetime.now().time()

            check_if_trade_is_executed = self.check_if_trade_is_executed(account, symbol, place_order_obj)
            if not check_if_trade_is_executed:
                print(f"Trade is not executed for account {account} {symbol}")
                return

            if current_time > time(15, 10):
                sold_options_file_path = self.get_sold_options_file_path(account, symbol)
                if os.path.exists(sold_options_file_path):
                    # If the file exists, read its contents and populate sold_options_info
                    existing_sold_options_info = self.read_existing_sold_options_info(sold_options_file_path)

                    # Close all trade as market is about to close
                    if existing_sold_options_info.iloc[-1]['trade_state'] == 'open':

                        # Close the trade
                        existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'ce_close_order_id'], \
                        existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'pe_close_order_id'] = \
                        self.close_trade(account, existing_sold_options_info.iloc[-1]['atm_pe_strike'], \
                                         existing_sold_options_info.iloc[-1]['atm_ce_strike'],\
                                              existing_sold_options_info.iloc[-1]['atm_pe_price'],
                                         existing_sold_options_info.iloc[-1]['atm_ce_price'], symbol, place_order_obj, quantity, "Market Closing")

                        existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'pe_close_state'] = 'open'
                        existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'ce_close_state'] = 'open'

                        if existing_sold_options_info.iloc[-1]['atm_ce_price'] == -1:
                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'ce_close_state'] = 'closed'

                        if existing_sold_options_info.iloc[-1]['atm_pe_price'] == -1:
                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'pe_close_state'] = 'closed'

                        if existing_sold_options_info.iloc[-1]['atm_ce_price'] == -1 or \
                                existing_sold_options_info.iloc[-1]['atm_pe_price'] == -1:
                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'atm_ce_close_price'] = \
                                option_chain_analyzer['prev_atm_next_ce_price']
                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'atm_pe_close_price'] = \
                                option_chain_analyzer['prev_atm_next_pe_price']
                        else:
                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'atm_ce_close_price'] = \
                                option_chain_analyzer['prev_atm_ce_price']
                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'atm_pe_close_price'] = \
                                option_chain_analyzer['prev_atm_pe_price']

                        existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'trade_state'] = \
                            'closed'
                        existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'close_time'] = \
                            datetime.now()
                        print(f"Auto Straddle trade closed for account {account}")
                        logging.info(
                            f"Auto Straddle trade closed for account {account} {symbol} {option_chain_analyzer['spot_price']}\
                                {option_chain_analyzer['pe_to_ce_ratio']}")

                        # Store the information in a file with account and symbol in the name
                        self.store_sold_options_info(existing_sold_options_info, account, symbol)

                    else:
                        compute_profit_loss = self.compute_profit_loss(existing_sold_options_info, symbol)

                        x = TelegramSend.telegram_send_api()

                        telegram_group = account + "_telegram"

                        id2 = configuration.ConfigurationLoader.get_configuration().get(telegram_group)

                        # Send profit loss over telegramsend send_message
                        x.send_message(id2, f"Profit or loss for {account} {symbol} is {compute_profit_loss * quantity} \
                                       and brokarage is {self.compute_brokrage(existing_sold_options_info, symbol, quantity)}")

                        # Store the information in a file with account and symbol in the name
                        self.store_sold_options_info(existing_sold_options_info, account, symbol)
                        x.send_file(id2, sold_options_file_path)

                        # Since trade is closed rename the file to sold_options_info_closed
                        os.rename(sold_options_file_path,
                                  sold_options_file_path.replace("sold_options_info", "sold_options_info_closed"))

                        pl_dict = {
                            'Date': datetime.now().strftime("%Y-%m-%d"),
                            'Account': account,
                            'Symbol': symbol,
                            'Quantity': quantity,
                            'NumberofTrade': existing_sold_options_info.shape[0],
                            'TotalPNL': compute_profit_loss * quantity,
                            'Brokarge': self.compute_brokrage(existing_sold_options_info, symbol, quantity),
                            'CloseTime': existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'close_time'],
                            'Stratergy': 'AutoStraddle',
                            'NetPNL': compute_profit_loss * quantity - self.compute_brokrage(existing_sold_options_info, symbol, quantity)
                        }

                        current_month = datetime.now().strftime("%m")
                        file_name = f"pnl/consolidated_pnl_{current_month}.csv"
                        if os.path.exists(file_name):
                            df = pd.read_csv(file_name)
                            df = pd.concat([df, pd.DataFrame([pl_dict])], ignore_index=True)
                            df.to_csv(file_name, index=False)
                        else:
                            df = pd.DataFrame([pl_dict])
                            df.to_csv(file_name, index=False)
                return
            if current_time > time(start_hour, start_min):
                # Execute strategy only after 9:55 AM

                # Check NFO market is open or not
                if self.nso_open is None:
                    exchange_data = ExchangeData()
                    exchange_data_var = exchange_data.is_nfo_open()
                    if exchange_data_var is False:
                        print("NFO market is closed")
                        self.nso_open = False
                        return
                    else:
                        self.nso_open = True

                elif self.nso_open is False:
                    return

                # Example: Print a message for demonstration purposes
                # logging.info(f"Selling ATM call and put options for account {account} and symbol {symbol}")

                # Check if the file exists for the given account, symbol, and date
                sold_options_file_path = self.get_sold_options_file_path(account, symbol)
                if os.path.exists(sold_options_file_path):
                    # If the file exists, read its contents and populate sold_options_info
                    existing_sold_options_info = self.read_existing_sold_options_info(sold_options_file_path)

                    # If the trade is closed, check if the conditions to re-enter the trade are met
                    if existing_sold_options_info.iloc[-1]['trade_state'] == 'open':
                        # logging.info(f"Auto Straddle CE trade is still open for account {option_chain_analyzer['given_ce_strike']}")
                        # logging.info(f"Auto Straddle PE trade is still open for account {option_chain_analyzer['given_pe_strike']}")
                        if existing_sold_options_info.iloc[-1]['atm_ce_price'] == -1 or \
                                existing_sold_options_info.iloc[-1]['atm_pe_price'] == -1:
                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'atm_ce_close_price'] = \
                                option_chain_analyzer['prev_atm_next_ce_price']
                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'atm_pe_close_price'] = \
                                option_chain_analyzer['prev_atm_next_pe_price']

                        else:
                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'atm_ce_close_price'] = \
                                option_chain_analyzer['prev_atm_ce_price']
                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'atm_pe_close_price'] = \
                                option_chain_analyzer['prev_atm_pe_price']

                        profit_or_loss = self.compute_profit_loss(existing_sold_options_info, symbol)

                        # Check if the conditions to close the trade are met
                        should_close, reason = self.should_close_trade(option_chain_analyzer, existing_sold_options_info.iloc[-1], symbol)
                        if not should_close and profit_or_loss < self.loss_limit(symbol):
                            should_close = True
                            reason = "Total Loss Limit Reached"

                        if should_close:
                            # Close the trade
                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'ce_close_order_id'], \
                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'pe_close_order_id'] = \
                                self.close_trade(account, existing_sold_options_info.iloc[-1]['atm_pe_strike'], \
                                             existing_sold_options_info.iloc[-1]['atm_ce_strike'], \
                                                existing_sold_options_info.iloc[-1]['atm_pe_price'],
                                             existing_sold_options_info.iloc[-1]['atm_ce_price'], symbol, place_order_obj, quantity, reason)

                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'pe_close_state'] = 'open'
                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'ce_close_state'] = 'open'

                            if existing_sold_options_info.iloc[-1]['atm_ce_price'] == -1:
                                existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'ce_close_state'] = 'closed'

                            if existing_sold_options_info.iloc[-1]['atm_pe_price'] == -1:
                                existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'pe_close_state'] = 'closed'

                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'trade_state'] = \
                                'closed'
                            existing_sold_options_info.loc[existing_sold_options_info.index[-1], 'close_time'] = \
                                datetime.now()
                            logging.info(f"Auto Straddle trade closed for account {account} {symbol} \
                                {option_chain_analyzer['spot_price']} {option_chain_analyzer['pe_to_ce_ratio']}")
                    elif existing_sold_options_info.iloc[-1]['trade_state'] == 'closed':
                        # Check time restrictions before re-entering
                        if not self.can_enter_new_trade(symbol):
                            self.store_sold_options_info(existing_sold_options_info, account, symbol)
                            return
                        # Check if the conditions to re-enter the trade are met
                        if self.should_reenter_trade(existing_sold_options_info, index_future_stratergy, option_chain_analyzer):
                            # Re-enter the trade
                            sold_options_info = {
                                'account': account,
                                'symbol': symbol,
                                'atm_strike': spot_price,
                                'atm_ce_price': self.get_option_price(option_chain_analyzer, 'CE', symbol),
                                'atm_pe_price': self.get_option_price(option_chain_analyzer, 'PE', symbol),
                                'trade_state': 'open',
                                'open_time': datetime.now(),
                                'close_time': None,
                                'atm_ce_strike': self.get_option_strike(option_chain_analyzer, 'CE', symbol),
                                'atm_pe_strike': self.get_option_strike(option_chain_analyzer, 'PE', symbol),
                                'atm_ce_close_price': self.get_option_price(option_chain_analyzer, 'CE', symbol),
                                'atm_pe_close_price': self.get_option_price(option_chain_analyzer, 'PE', symbol),
                                'pe_open_order_id': -1,
                                'ce_open_order_id': -1,
                                'pe_close_order_id': -1,
                                'ce_close_order_id': -1,
                                'pe_open_state': 'open',
                                'ce_open_state': 'open',
                                'pe_close_state': 'None',
                                'ce_close_state': 'None'
                            }

                            # Place orders for ATM CE and ATM PE, if pe is less than 0.7 place only CE order and\
                            # if pe greater than 1.4 place only PE order else place both orders
                            if self.check_bearish_option_chain(option_chain_analyzer, symbol):
                                # Place only CE order
                                sold_options_info['atm_pe_price'] = -1
                                ce_strike = atm_ce_strike + self.next_offset(symbol)
                                sold_options_info['ce_open_order_id'] = place_order_obj.place_orders(account, ce_strike, 'CE', symbol, quantity)

                                if sold_options_info['ce_open_order_id'] == -1:
                                    error_message = f"Re-entry CE Order Failed | Strike: {ce_strike} | Qty: {quantity} | Bearish"
                                    self.send_error_message(account, symbol, error_message)
                                    return
                                sold_options_info['pe_open_order_id'] = -1
                                sold_options_info['pe_open_state'] = 'closed'

                            elif self.check_bullish_option_chain(option_chain_analyzer, symbol):
                                # Place only PE order
                                sold_options_info['atm_ce_price'] = -1
                                pe_strike = atm_pe_strike - self.next_offset(symbol)
                                sold_options_info['pe_open_order_id'] = place_order_obj.place_orders(account, pe_strike, 'PE', symbol, quantity)

                                if sold_options_info['pe_open_order_id'] == -1:
                                    error_message = f"Re-entry PE Order Failed | Strike: {pe_strike} | Qty: {quantity} | Bullish"
                                    self.send_error_message(account, symbol, error_message)
                                    return
                                sold_options_info['ce_open_order_id'] = -1
                                sold_options_info['ce_open_state'] = 'closed'

                            else:
                                # Place both CE and PE orders
                                sold_options_info['ce_open_order_id'] = place_order_obj.place_orders(account, atm_ce_strike, 'CE', symbol, quantity)

                                if sold_options_info['ce_open_order_id'] == -1:
                                    error_message = f"Re-entry CE Order Failed | Strike: {atm_ce_strike} | Qty: {quantity} | Neutral"
                                    self.send_error_message(account, symbol, error_message)
                                    return
                                t.sleep(2) # Sleep for 2 seconds

                                sold_options_info['pe_open_order_id'] = place_order_obj.place_orders(account, atm_pe_strike, 'PE', symbol, quantity)
                                if sold_options_info['pe_open_order_id'] == -1:
                                    error_message = f"Re-entry PE Order Failed | Strike: {atm_pe_strike} | Qty: {quantity} | Neutral"
                                    self.send_error_message(account, symbol, error_message)
                                    return

                            print(f"Auto Straddle trade re-entered for account {account}")
                            logging.info(f"Auto Straddle trade re-entered for account {account} \
                                         {option_chain_analyzer['pe_to_ce_ratio']} {symbol} {option_chain_analyzer['spot_price']}")
                            logging.info(f"Auto Straddle {self.get_option_price(option_chain_analyzer, 'CE', symbol)} \
                                    {self.get_option_price(option_chain_analyzer, 'PE', symbol)}")
                            existing_sold_options_info = pd.concat(
                                [existing_sold_options_info, pd.DataFrame([sold_options_info])], ignore_index=True)

                else:
                    # Check time restrictions before entering new trade
                    if not self.can_enter_new_trade(symbol):
                        return

                    try:
                        index_trend = index_future_stratergy.get_index_trend(self.trend_symbol(symbol))
                        if self.check_bullish_option_chain(option_chain_analyzer, symbol):
                            option_chain_trend = "uptrend"
                        elif self.check_bearish_option_chain(option_chain_analyzer, symbol):
                            option_chain_trend = "downtrend"
                        else:
                            option_chain_trend = "sideways"

                        if index_trend != option_chain_trend:
                            return
                    except Exception as e:
                        print(f"Error in getting index trend: {e}")
                        logging.error(f"Error in getting index trend: {e}")

                    # If the file doesn't exist, create a new sold_options_info
                    existing_sold_options_info = pd.DataFrame()
                    sold_options_info = {
                        'account': account,
                        'symbol': symbol,
                        'atm_strike': spot_price,
                        'atm_ce_price': self.get_option_price(option_chain_analyzer, 'CE', symbol),
                        'atm_pe_price': self.get_option_price(option_chain_analyzer, 'PE', symbol),
                        'trade_state': 'open',
                        'open_time': datetime.now(),
                        'close_time': None,
                        'atm_ce_strike': self.get_option_strike(option_chain_analyzer, 'CE', symbol),
                        'atm_pe_strike': self.get_option_strike(option_chain_analyzer, 'PE', symbol),
                        'atm_ce_close_price': self.get_option_price(option_chain_analyzer, 'CE', symbol),
                        'atm_pe_close_price': self.get_option_price(option_chain_analyzer, 'PE', symbol),
                        'pe_open_order_id': 0,
                        'ce_open_order_id': 0,
                        'pe_close_order_id': 0,
                        'ce_close_order_id': 0,
                        'pe_open_state': 'open',
                        'ce_open_state': 'open',
                        'pe_close_state': 'None',
                        'ce_close_state': 'None'
                    }

                    # Place orders for ATM CE and ATM PE, if pe is less than 0.7 place only CE order
                    # and if pe greater than 1.4 place only PE order else place both orders
                    logging.info(f"Auto Straddle {symbol} {self.get_option_price(option_chain_analyzer, 'CE', symbol)} \
                                 {self.get_option_price(option_chain_analyzer, 'PE', symbol)}")
                    logging.info(f"Auto Straddle {option_chain_analyzer['pe_to_ce_ratio']} {symbol} \
                                 {option_chain_analyzer['spot_price']}")
                    if self.check_bearish_option_chain(option_chain_analyzer, symbol):
                        # Place only CE order
                        sold_options_info['atm_pe_price'] = -1
                        ce_strike = atm_ce_strike + self.next_offset(symbol)
                        sold_options_info['ce_open_order_id'] = place_order_obj.place_orders(account, ce_strike, 'CE', symbol, quantity)
                        if sold_options_info['ce_open_order_id'] == -1:
                            error_message = f"Entry CE Order Failed | Strike: {ce_strike} | Qty: {quantity} | Bearish"
                            self.send_error_message(account, symbol, error_message)
                            return
                        sold_options_info['pe_open_order_id'] = -1
                        sold_options_info['pe_open_state'] = 'closed'
                    elif self.check_bullish_option_chain(option_chain_analyzer, symbol):
                        # Place only PE order
                        sold_options_info['atm_ce_price'] = -1
                        pe_strike = atm_pe_strike - self.next_offset(symbol)
                        sold_options_info['pe_open_order_id'] = place_order_obj.place_orders(account, pe_strike, 'PE', symbol, quantity)
                        if sold_options_info['pe_open_order_id'] == -1:
                            error_message = f"Entry PE Order Failed | Strike: {pe_strike} | Qty: {quantity} | Bullish"
                            self.send_error_message(account, symbol, error_message)
                            return
                        sold_options_info['ce_open_order_id'] = -1
                        sold_options_info['ce_open_state'] = 'closed'
                    else:
                        # Place both CE and PE orders
                        sold_options_info['pe_open_order_id'] = place_order_obj.place_orders(account, atm_pe_strike, 'PE', symbol, quantity)
                        if sold_options_info['pe_open_order_id'] == -1:
                            error_message = f"Entry PE Order Failed | Strike: {atm_pe_strike} | Qty: {quantity} | Neutral"
                            self.send_error_message(account, symbol, error_message)
                            return
                        t.sleep(2) # Sleep for 2 seconds

                        sold_options_info['ce_open_order_id'] = place_order_obj.place_orders(account, atm_ce_strike, 'CE', symbol, quantity)
                        if sold_options_info['ce_open_order_id'] == -1:
                            error_message = f"Entry CE Order Failed | Strike: {atm_ce_strike} | Qty: {quantity} | Neutral"
                            self.send_error_message(account, symbol, error_message)
                            return

                    # convert store_sold_options_info to dataframe
                    existing_sold_options_info = pd.concat([existing_sold_options_info,
                                                            pd.DataFrame([sold_options_info])], ignore_index=True)

                # Store the information in a file with account and symbol in the name
                self.store_sold_options_info(existing_sold_options_info, account, symbol)

        except Exception as e:
            logging.error(''.join(traceback.format_exception(type(e), e, e.__traceback__)))
            print(''.join(traceback.format_exception(type(e), e, e.__traceback__)))
            print(f"Error executing Auto Straddle Strategy: {e}")
            logging.error(f"Error executing Auto Straddle Strategy: {e}")

            # send telegram message
            x = TelegramSend.telegram_send_api()
            telegram_group = account + "_telegram"
            id1 = configuration.ConfigurationLoader.get_configuration().get(telegram_group)
            # Send error message over telegramsend send_message
            x.send_message(id1, f"Auto Straddle critical error {account} {symbol} {e}")

    def get_sold_options_file_path(self, account, symbol):
        current_date = datetime.now().strftime("%Y-%m-%d")
        file_name = f"csv/as_sold_options_info_{current_date}_{account}_{symbol}.csv"
        return file_name

    def get_error_options_file_path(self, account, symbol):
        current_date = datetime.now().strftime("%Y-%m-%d")
        file_name = f"csv/as_sold_options_info_error_{current_date}_{account}_{symbol}.csv"
        return file_name

    # Function computes profit or loss of existing_sold_options_info by subtracting each row of
    # atm_ce_price and atm_pe_price from atm_ce_close_price and atm_pe_close_price respectively
    def compute_profit_loss(self, existing_sold_options_info, symbol):
        try:
            # Define multiplication factors based on the symbol
            multiplication_factor = {
                'NIFTY': 65,
                'BANKNIFTY': 30,
                'FINNIFTY': 65,
                'MIDCPNIFTY': 50,
                'SENSEX': 20
            }

            # Add symbol validation
            if symbol not in multiplication_factor:
                error_msg = f"Invalid symbol: {symbol}. Must be one of {list(multiplication_factor.keys())}"
                logging.error(error_msg)
                print(error_msg)
                return 0  # Return 0 instead of using default multiplier

            total_profit_loss = 0

            # Iterate over all rows and compute profit/loss for each row
            for _, row in existing_sold_options_info.iterrows():
                # Extract relevant columns from the current row
                atm_ce_price = row['atm_ce_price']
                atm_pe_price = row['atm_pe_price']
                atm_ce_close_price = row['atm_ce_close_price']
                atm_pe_close_price = row['atm_pe_close_price']
                profit_loss_ce = 0
                profit_loss_pe = 0

                # Compute profit or loss for the current row
                if atm_ce_price != -1:
                    # CE order was placed
                    profit_loss_ce = atm_ce_price - atm_ce_close_price

                if atm_pe_price != -1:
                    # PE order was placed
                    profit_loss_pe = atm_pe_price - atm_pe_close_price

                # Sum up the profit or loss for the current row
                total_profit_loss = total_profit_loss + profit_loss_ce + profit_loss_pe

            # Multiply the total profit or loss by the factor based on the symbol
            total_profit_loss *= multiplication_factor[symbol]  # Use direct lookup instead of .get()

            return total_profit_loss

        except Exception as e:
            logging.error(''.join(traceback.format_exception(type(e), e, e.__traceback__)))
            print(''.join(traceback.format_exception(type(e), e, e.__traceback__)))
            print(f"Error computing profit or loss: {e}")
            logging.error(f"Error computing profit or loss: {e}")
            return 0  # Return 0 on error

    # Function computes profit or loss of existing_sold_options_info by subtracting each row of
    # atm_ce_price and atm_pe_price from atm_ce_close_price and atm_pe_close_price respectively
    def compute_brokrage(self, existing_sold_options_info, symbol, quantity):
        try:
            # Define multiplication factors based on the symbol
            multiplication_factor = {
                'NIFTY': 65,
                'BANKNIFTY': 30,
                'FINNIFTY': 65,
                'MIDCPNIFTY': 50,
                'SENSEX': 20
            }

            # Add symbol validation
            if symbol not in multiplication_factor:
                error_msg = f"Invalid symbol: {symbol}. Must be one of {list(multiplication_factor.keys())}"
                logging.error(error_msg)
                print(error_msg)
                return 0  # Return 0 instead of using default multiplier

            total_brokrage = 0

            # Iterate over all rows and compute profit/loss for each row
            for _, row in existing_sold_options_info.iterrows():
                # Extract relevant columns from the current row
                atm_ce_price = row['atm_ce_price']
                atm_pe_price = row['atm_pe_price']
                atm_ce_close_price = row['atm_ce_close_price']
                atm_pe_close_price = row['atm_pe_close_price']
                brokrage_ce = 0
                brokrage_pe = 0

                # Compute profit or loss for the current row
                if atm_ce_price != -1:
                    # CE order was not placed
                    brokrage_ce = brokrage_calculator.calculate_equity_options(atm_ce_close_price, atm_ce_price,\
                                                                               quantity * multiplication_factor.get(symbol, 1))['total_charges']

                if atm_pe_price != -1:
                    # PE order was not placed
                    brokrage_pe = brokrage_calculator.calculate_equity_options(atm_pe_close_price, atm_pe_price,\
                                                                               quantity * multiplication_factor.get(symbol, 1))['total_charges']

                # Sum up the profit or loss for the current row
                total_brokrage = total_brokrage + brokrage_pe + brokrage_ce

            return total_brokrage

        except Exception as e:
            # Updated error handling with consistent traceback format
            logging.error(''.join(traceback.format_exception(type(e), e, e.__traceback__)))
            print(''.join(traceback.format_exception(type(e), e, e.__traceback__)))
            print(f"Error computing brokerage: {e}")
            logging.error(f"Error computing brokerage: {e}")
            return 0  # Return 0 on error


    def read_existing_sold_options_info(self, file_path):
        try:
            # Read existing content from the CSV file into a DataFrame
            if os.path.exists(file_path):
                df = pd.read_csv(file_path)
                return df
            else:
                print(f"Warning: File '{file_path}' does not exist.")
                logging.warning(f"Warning: File '{file_path}' does not exist.")
                return None

        except Exception as e:
            print(f"Error reading sold options information: {e}")
            logging.error(f"Error reading sold options information: {e}")
            return None

    def should_close_trade(self, option_chain_analyzer, sold_options_info, symbol):
        # Implement conditions to close the trade based on spot price movement
        # Example: Close the trade if NIFTY spot_price has moved by 60, FINNIFTY by 60, and BANKNIFTY by 120
        nifty_movement = 60
        finnifty_movement = 60
        banknifty_movement = 120
        midcpnifty_movement = 35
        sensex_movement = 200   # ~0.25% of SENSEX, like NIFTY's 60

        # function to return movement depending on symbol
        def get_movement(symbol):
            if symbol == "NIFTY":
                return nifty_movement
            if symbol == "BANKNIFTY":
                return banknifty_movement
            if symbol == "FINNIFTY":
                return finnifty_movement
            if symbol == "MIDCPNIFTY":
                return midcpnifty_movement
            if symbol == "SENSEX":
                return sensex_movement
            return 0

        multiplication_factor = {
            'NIFTY': 65,
            'BANKNIFTY': 30,
            'FINNIFTY': 65,
            'MIDCPNIFTY': 50,
            'SENSEX': 20
        }

        if sold_options_info['atm_ce_price'] != -1 and sold_options_info['atm_pe_price'] != -1:
            if abs(option_chain_analyzer['spot_price'] - sold_options_info['atm_strike']) >= get_movement(symbol):
                logging.info(
                    f"Closing the trade for account {symbol} {option_chain_analyzer['spot_price']} from {sold_options_info['atm_strike']}")
                return True, "Spot Price Movement"

            if (((sold_options_info['atm_ce_price'] - sold_options_info['atm_ce_close_price']) + \
            (sold_options_info['atm_pe_price'] - sold_options_info['atm_pe_close_price'])) * multiplication_factor.get(symbol)) \
                  < (self.loss_limit(symbol) / 3):
                return True, "Partial Loss Limit Reached"

        if sold_options_info['atm_ce_price'] == -1:
            if (sold_options_info['atm_strike'] - option_chain_analyzer['spot_price'] ) > get_movement(symbol):
                return True, "Spot Price Movement"
            if (option_chain_analyzer['spot_price'] - sold_options_info['atm_strike']) >= 2 * get_movement(symbol):
                return True, "Spot Price Movement"

            if ((sold_options_info['atm_pe_price'] - sold_options_info['atm_pe_close_price']) * multiplication_factor.get(symbol)) \
                  < (self.loss_limit(symbol) / 3):
                return True, "Partial Loss Limit Reached"

            return False, ""

        if sold_options_info['atm_pe_price'] == -1:
            if (option_chain_analyzer['spot_price'] - sold_options_info['atm_strike']) > get_movement(symbol):
                return True, "Spot Price Movement"
            if (sold_options_info['atm_strike'] - option_chain_analyzer['spot_price']) >= 2 * get_movement(symbol):
                return True, "Spot Price Movement"

            if ((sold_options_info['atm_ce_price'] - sold_options_info['atm_ce_close_price']) * multiplication_factor.get(symbol)) \
                  < (self.loss_limit(symbol) / 3):
                return True, "Partial Loss Limit Reached"

        return False, ""

    def close_trade(self, account, pe_strike, ce_strike, pe_price, ce_price, symbol, place_order_obj, qty, reason="Unknown"):
        # Close the trade logic goes here
        print(f"Closing the trade for account {account} Reason: {reason}" , str(symbol) , str(pe_price) , str(ce_price) , str(ce_strike) , str(pe_strike))
        logging.info(f"Closing the trade for account {account} Reason: {reason}")
        ce_order_id = -1
        pe_order_id = -1
        if pe_price != -1:
            pe_order_id = place_order_obj.close_orders(account, pe_strike, 'PE', symbol, qty)
            if pe_order_id == -1:
                error_message = f"Exit PE Order Failed | Strike: {pe_strike} | Qty: {qty}"
                self.send_error_message(account, symbol, error_message)
                return -1, -1
        if ce_price != -1:
            ce_order_id = place_order_obj.close_orders(account, ce_strike, 'CE', symbol, qty)
            if ce_order_id == -1:
                error_message = f"Exit CE Order Failed | Strike: {ce_strike} | Qty: {qty}"
                self.send_error_message(account, symbol, error_message)
                return -1, -1
        # Update the trade state
        return ce_order_id, pe_order_id


    def store_sold_options_info(self, info, account, symbol):
        try:
            file_name = self.get_sold_options_file_path(account, symbol)

            # Save data_frame to CSV with the current date appended to the symbol
            info.to_csv(file_name, index=False)


        except Exception as e:
            print(f"Error storing sold options information: {e}")
            logging.error(f"Error storing sold options information: {e}")

    def get_strike_price(self, accounts, symbol):
        # logging.info(f"Getting strike price for account {account} and symbol {symbol}")

        for account in accounts:
            file_name = self.get_sold_options_file_path(account, symbol)
            if os.path.exists(file_name):
                existing_sold_options_info = self.read_existing_sold_options_info(file_name)
                if existing_sold_options_info.iloc[-1]['trade_state'] == 'open':
                    if existing_sold_options_info.iloc[-1]['atm_pe_price'] == -1:
                        return existing_sold_options_info.iloc[-1]['atm_pe_strike']
                    elif existing_sold_options_info.iloc[-1]['atm_ce_price'] == -1:
                        return existing_sold_options_info.iloc[-1]['atm_ce_strike']
                    else:
                        return existing_sold_options_info.iloc[-1]['atm_ce_strike']
        return 0

    def should_reenter_trade(self, sold_options_info, index_future_stratergy, option_chain_analyzer):
        """
        Determines if a new trade should be entered based on certain conditions.
        
        Args:
            sold_options_info (pd.DataFrame): DataFrame containing trade history
            
        Returns:
            bool: True if conditions for re-entering trade are met, False otherwise
        """
        # Get the symbol and check if loss limit is exceeded
        symbol = sold_options_info.iloc[-1]['symbol']
        profit_amount = self.compute_profit_loss(sold_options_info, symbol)
        if profit_amount < self.loss_limit(symbol):
            return False

        # Check maximum number of trades limit
        MAX_TRADES = 2
        if sold_options_info.shape[0] >= MAX_TRADES:
            return False

        # Check if enough time has passed since last trade
        WAIT_MINUTES = 10
        last_trade = sold_options_info.iloc[-1]

        if not (last_trade['close_time'] and last_trade['trade_state'] == 'closed'):
            return False

        time_since_close = datetime.now() - datetime.strptime(last_trade['close_time'], '%Y-%m-%d %H:%M:%S.%f')
        # Check wait time between trades
        if time_since_close < timedelta(minutes=WAIT_MINUTES):
            return False


        if self.check_bullish_option_chain(option_chain_analyzer, symbol):
            option_chain_trend = "uptrend"
        elif self.check_bearish_option_chain(option_chain_analyzer, symbol):
            option_chain_trend = "downtrend"
        else:
            option_chain_trend = "sideways"

        index_trend = index_future_stratergy.get_index_trend(self.trend_symbol(symbol))

        if sold_options_info.shape[0] == 0:
            if index_trend == option_chain_trend:
                logging.info(f"{symbol} index_trend: {index_trend}, option_chain_trend: {option_chain_trend}")
                return True
            return False

        # If sold_options_info.shape[0] is 1 and loss greater than 0.2 times of self.loss_limit(symbol)
        # then reenter only if index_trend is in the same direction as option_chain_trend
        if sold_options_info.shape[0] == 1:
            if profit_amount < 0.2 * self.loss_limit(symbol):
                if index_trend == option_chain_trend:
                    logging.info(f"{symbol} index_trend: {index_trend}, option_chain_trend: {option_chain_trend}, \
                                 profit_amount: {profit_amount}, loss_limit: {self.loss_limit(symbol)}")
                    return True
                return False
            return True

        # If sold_options_info.shape[0] is 2 or more and loss greater than 0.4 times of self.loss_limit(symbol)
        # then reenter only if index_trend is in the same direction as option_chain_trend
        if sold_options_info.shape[0] >= 2:
            if profit_amount < 0.4 * self.loss_limit(symbol):
                if index_trend == option_chain_trend:
                    logging.info(f"{symbol} index_trend: {index_trend}, option_chain_trend: {option_chain_trend}, \
                                 profit_amount: {profit_amount}, loss_limit: {self.loss_limit(symbol)}")
                    return True
                return False
            return True

        return False


    def get_option_price(self, option_chain_analyzer, option_type, symbol):
        # Implement your logic to get the option price based on strike price and type (CE/PE)
        # You can extract this information from option_chain_analyzer
        # For example, option_chain_analyzer['CE'] and option_chain_analyzer['PE']
        # return option_price from option_chain_analyzer
        if option_type == 'CE':
            if self.check_bearish_option_chain(option_chain_analyzer, symbol):
                return option_chain_analyzer['atm_next_ce_price']
            return option_chain_analyzer['atm_current_ce_price']
        elif option_type == 'PE':
            if self.check_bullish_option_chain(option_chain_analyzer, symbol):
                return option_chain_analyzer['atm_next_pe_price']
            return option_chain_analyzer['atm_current_pe_price']


    def get_option_strike(self, option_chain_analyzer, option_type, symbol):
        # Implement your logic to get the option price based on strike price and type (CE/PE)
        # You can extract this information from option_chain_analyzer
        # For example, option_chain_analyzer['CE'] and option_chain_analyzer['PE']
        # return option_price from option_chain_analyzer
        if option_type == 'CE':
            if self.check_bearish_option_chain(option_chain_analyzer, symbol):
                return option_chain_analyzer['atm_strike'] + self.next_offset(symbol)
            return option_chain_analyzer['atm_strike']
        elif option_type == 'PE':
            if self.check_bullish_option_chain(option_chain_analyzer, symbol):
                return option_chain_analyzer['atm_strike'] - self.next_offset(symbol)
            return option_chain_analyzer['atm_strike']

    def check_bullish_option_chain(self, option_chain_info, symbol):
        if option_chain_info is None:
            return False

        current_date = datetime.now().strftime("%Y-%m-%d")
        file_name = f"csv/options_chain_{symbol}_{current_date}.csv"

        # Check file exists, if read from file and append new data
        # if not create a new file and write data

        if os.path.exists(file_name):
            data_frame = pd.read_csv(file_name)
        else:
            return False

        # Get lowest pe_to_ce_ratio from the data_frame
        min_pe_to_ce_ratio = data_frame['pe_to_ce_ratio'].min()

        if (option_chain_info['pe_to_ce_ratio'] - min_pe_to_ce_ratio) > 0.2:
            return True

        if option_chain_info['pe_to_ce_ratio']  > 1.4:
            return True

        return False

    def check_bearish_option_chain(self, option_chain_info, symbol):
        if option_chain_info is None:
            return False

        current_date = datetime.now().strftime("%Y-%m-%d")
        file_name = f"csv/options_chain_{symbol}_{current_date}.csv"

        # Check file exists, if read from file and append new data
        # if not create a new file and write data

        if os.path.exists(file_name):
            data_frame = pd.read_csv(file_name)
        else:
            return False

        # Get highest pe_to_ce_ratio from the data_frame
        max_pe_to_ce_ratio = data_frame['pe_to_ce_ratio'].max()

        if (max_pe_to_ce_ratio - option_chain_info['pe_to_ce_ratio']) > 0.2:
            return True

        if option_chain_info['pe_to_ce_ratio'] < 0.7:
            return True

        return False


"""
from pathlib import Path
from PlaceOrder import PlaceOrder
from OptionChainData import OptionChainData
from IndexFutureStratergy   import IndexFutureStratergy


import logging_config  # This sets up the logging

#accounts = ["dummy", "deepti", "leelu"]
accounts = ["dummy"]
symbols = ["BANKNIFTY"]

place_order = PlaceOrder()

# Get home directory
dir = Path.home()
# Add /temp/data_collection to the home directory
dir = dir / 'temp' / 'data_collection'
# Create the directory if it does not exist
dir.mkdir(parents=True, exist_ok=True)

#Change the current working directory to the directory
os.chdir(dir)

index_path = 'https://docs.google.com/spreadsheets/d/e/2PACX-1vSt9M_2rCWQqiDtbBY4hn7oCfRLpWpbdHonYbqiQmDznXWSK_0DTgtV3q2TtK1fnslRDjd0NpccSDZU/pub?output=csv'
index_account_details = pd.read_csv(index_path)

index_future_stratergy = IndexFutureStratergy(accounts)
index_future_stratergy.execute_strategy(accounts, place_order, index_account_details)


# Initalize all accounts
for account in accounts:
    place_order.init_account(account)

for symbol in symbols:
    option_chain_analyzer = OptionChainData(symbol)

    auto_straddle_strategy = AutoStraddleStrategy(accounts, symbol)
    strike_data = auto_straddle_strategy.get_strike_price(accounts, symbol)
    print(f"Strike data: {strike_data}")
    # If symbol is nifty, use the following line to get the option chain data
    option_chain_info = option_chain_analyzer.get_option_chain_info(strike_data, 0, 0, symbol)
    #print(f"Option chain info: {option_chain_info}")

    if option_chain_info is not None:
        option_chain_info['pe_to_ce_ratio'] = 1.5
        print(f"pe_to_ce_ratio: {option_chain_info['pe_to_ce_ratio']}")        
        #auto_straddle_strategy.execute_strategy(option_chain_info, symbol, "deepti", 1, place_order)
        auto_straddle_strategy.execute_strategy(option_chain_info, symbol, "dummy", 1, place_order, index_future_stratergy)
        #auto_straddle_strategy.execute_strategy(option_chain_info, symbol, "leelu", 1, place_order)
    else:
        print(f"Option chain information not available for symbol {symbol}")
"""
