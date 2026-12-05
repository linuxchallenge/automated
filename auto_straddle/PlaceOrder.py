"""Module providing a function for main function """

# pylint: disable=W1203
# pylint: disable=W1201
# pylint: disable=W1202
# pylint: disable=W0718
# pylint: disable=C0301
# pylint: disable=C0116
# pylint: disable=C0115
# pylint: disable=C0103
# pylint: disable=C0325
# pylint: disable=W0201
# pylint: disable=W0621

import logging
import time
import pandas as pd
import angel_one.angelone_api as angel_api
import fivepaisa.fivepaise_api as fivepaise_module
import zerodha.zerodha_api as zerodha_module
import TelegramSend
import configuration

logger = logging.getLogger(__name__)

# Exchange freeze quantity limits (units per single order)
freeze_qty_limit = {
    'NIFTY': 1800,
    'BANKNIFTY': 900,
    'FINNIFTY': 1800,
    'MIDCPNIFTY': 4200,
    'SENSEX': 1000,
}

# Map commoidity to symbol
commodity_to_symbol = {
    'CRUDEOIL': 'CRUDEOILM',
    'NATURALGAS': 'NATGASMINI',
    'COPPER': 'COPPER',
    'GOLD': 'GOLDM',
    'LEAD': 'LEADMINI',
    'SILVER': 'SILVERM',
    'ZINC': 'ZINCMINI',
    'ALUMINIUM': 'ALUMINI',
}

class PlaceOrder:

    def __init__(self):
        # Instance variables - not shared across instances
        self.obj_1 = None
        self.obj_2 = None
        self.obj_3 = None
        self.obj_4 = None
        self.account_id = None
        self.partial_reject_alerted = set()

    def init_account(self, account):
        self.account_id = account
        if account == 'deepti':
            self.obj_1 = angel_api.angelone_api()
        if account == 'leelu':
            self.obj_2 = fivepaise_module.fivepaise_api(account)
        if account == 'avanthi':
            self.obj_3 = zerodha_module.zerodha_api()
        if account == 'kite':
            self.obj_4 = zerodha_module.zerodha_api()


    def place_buy_orders_commodity(self, account, symbol, qty, expiry=None, isCommodity=True):

        # Implementation of commodity buy orders
        # Convert qty to integer
        qty = int(qty)

        print(f"Placing Buy order for account {account}: commodity {symbol}")
        logging.info(f"Placing Buy order for commodity account {account} {symbol}")
        order_id = 0
        expiry_ret = '2021-07-29'

        if account == 'deepti':
            order_id, expiry_ret = self.obj_1.place_order_commodity(symbol, qty, 'BUY', expiry, isCommodity)
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Order placement failed with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(2)
                order_id, expiry_ret = self.obj_1.place_order_commodity(symbol, qty, 'BUY', expiry, isCommodity)

        if (account == 'leelu'):
            order_id, expiry_ret = self.obj_2.place_order_commodity(symbol, qty, 'BUY', expiry, isCommodity)
            # Retry up to 1 time if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 1:
                retry_count += 1
                logging.warning(f"Order placement failed with order_id={order_id}, retry {retry_count}/1...")
                time.sleep(2)
                order_id, expiry_ret = self.obj_2.place_order_commodity(symbol, qty, 'BUY', expiry, isCommodity)

        if (account == 'avanthi'):
            order_id, expiry_ret = self.obj_3.place_order_commodity(symbol, qty, 'BUY', expiry, isCommodity)
            # Retry up to 1 time if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 1:
                retry_count += 1
                logging.warning(f"Order placement failed with order_id={order_id}, retry {retry_count}/1...")
                time.sleep(2)
                order_id, expiry_ret = self.obj_3.place_order_commodity(symbol, qty, 'BUY', expiry, isCommodity)

        if (account == 'kite'):
            order_id, expiry_ret = self.obj_4.place_order_commodity(symbol, qty, 'BUY', expiry, isCommodity)
            # Retry up to 1 time if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 1:
                retry_count += 1
                logging.warning(f"Order placement failed with order_id={order_id}, retry {retry_count}/1...")
                time.sleep(2)
                order_id, expiry_ret = self.obj_4.place_order_commodity(symbol, qty, 'BUY', expiry, isCommodity)

        logging.info(f"Order id for account: {order_id}")
        return order_id, expiry_ret

    def place_sell_orders_commodity(self, account, symbol, qty, expiry=None, isCommodity=True):
        # Implementation of commodity sell orders
        # Convert qty to integer
        qty = int(qty)

        print(f"Placing Sell order for account {account}: commodity {symbol}")
        logging.info(f"Placing Sell order for commodity account {account} {symbol}")
        order_id = 0
        expiry_ret = '2021-07-29'

        if account == 'deepti':
            order_id, expiry_ret = self.obj_1.place_order_commodity(symbol, qty, 'SELL', expiry, isCommodity)
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Order placement failed with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)
                order_id, expiry_ret = self.obj_1.place_order_commodity(symbol, qty, 'SELL', expiry, isCommodity)

        if (account == 'leelu'):
            order_id, expiry_ret = self.obj_2.place_order_commodity(symbol, qty, 'SELL', expiry, isCommodity)
            # Retry up to 1 time if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 1:
                retry_count += 1
                logging.warning(f"Order placement failed with order_id={order_id}, retry {retry_count}/1...")
                time.sleep(2)
                order_id, expiry_ret = self.obj_2.place_order_commodity(symbol, qty, 'SELL', expiry, isCommodity)

        if (account == 'avanthi'):
            order_id, expiry_ret = self.obj_3.place_order_commodity(symbol, qty, 'SELL', expiry, isCommodity)
            # Retry up to 1 time if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 1:
                retry_count += 1
                logging.warning(f"Order placement failed with order_id={order_id}, retry {retry_count}/1...")
                time.sleep(2)
                order_id, expiry_ret = self.obj_3.place_order_commodity(symbol, qty, 'SELL', expiry, isCommodity)

        if (account == 'kite'):
            order_id, expiry_ret = self.obj_4.place_order_commodity(symbol, qty, 'SELL', expiry, isCommodity)
            # Retry up to 1 time if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 1:
                retry_count += 1
                logging.warning(f"Order placement failed with order_id={order_id}, retry {retry_count}/1...")
                time.sleep(2)
                order_id, expiry_ret = self.obj_4.place_order_commodity(symbol, qty, 'SELL', expiry, isCommodity)

        logging.info(f"Order id for account: {order_id}")
        return order_id, expiry_ret


    def send_telegram_alert(self, account, message):
        """Send a Telegram alert to the account's configured group"""
        try:
            telegram_api = TelegramSend.telegram_send_api()
            telegram_group = account + "_telegram"
            chat_id = configuration.ConfigurationLoader.get_configuration().get(telegram_group)
            telegram_api.send_message(chat_id, message)
        except Exception as e:
            logging.error(f"Failed to send Telegram alert for {account}: {e}")

    def split_order_by_freeze_limit(self, order_func, rollback_func, account, strike, pe_ce, symbol, qty, intraday, multiplier, freeze_limit):
        """Split an order whose total units exceed the exchange freeze limit into
        multiple orders. qty is in lots. Returns comma-joined order ids, or -1 if
        any chunk fails (already-placed chunks are rolled back via rollback_func)."""
        max_lots = freeze_limit // multiplier
        if max_lots <= 0:
            logging.error(f"Freeze limit {freeze_limit} smaller than lot size {multiplier} for {symbol}, cannot split")
            return -1
        remaining = int(qty)
        order_ids = []
        placed_lots = 0
        logging.info(f"Splitting order for {account} {symbol} {strike} {pe_ce}: {remaining} lots exceeds freeze limit {freeze_limit} units, max {max_lots} lots per order")
        while remaining > 0:
            chunk = min(remaining, max_lots)
            order_id = order_func(account, strike, pe_ce, symbol, chunk, intraday)
            if order_id == -1:
                logging.error(f"Split order chunk failed for {account} {symbol} {strike} {pe_ce} after {placed_lots} lots placed (order ids: {order_ids})")
                rollback_msg = ""
                if placed_lots > 0:
                    rollback_id = rollback_func(account, strike, pe_ce, symbol, placed_lots, intraday)
                    if rollback_id == -1:
                        rollback_msg = f" Rollback FAILED - {placed_lots} lots (order ids: {','.join(order_ids)}) are LIVE and untracked, square off manually!"
                    else:
                        rollback_msg = f" Rolled back {placed_lots} lots (rollback order id: {rollback_id})."
                self.send_telegram_alert(account, f"❌ Split order chunk failed | {symbol} {strike} {pe_ce} | Qty: {qty} lots.{rollback_msg}")
                return -1
            order_ids.append(str(order_id))
            placed_lots += chunk
            remaining -= chunk
            time.sleep(1)
        logging.info(f"Split order complete for {account} {symbol} {strike} {pe_ce}: order ids {order_ids}")
        return ','.join(order_ids)

    def place_orders(self, account, atm_ce_strike, pe_ce, symbol, qty, intraday=True):
        multiplication_factor = {
            'NIFTY': 65,
            'BANKNIFTY': 30,
            'FINNIFTY': 65,
            'MIDCPNIFTY': 50,
            'SENSEX': 20
        }
        # Use .get() with default value of 1
        multiplier = multiplication_factor.get(symbol, 1)
        qty = qty * multiplier

        # Add try/except for type conversion
        try:
            qty = int(qty)
        except (ValueError, TypeError) as e:
            logging.error(f"Invalid quantity value: {qty}. Error: {e}")
            return -1

        freeze_limit = freeze_qty_limit.get(symbol)
        if freeze_limit and qty > freeze_limit:
            return self.split_order_by_freeze_limit(self.place_orders, self.close_orders,
                account, atm_ce_strike, pe_ce, symbol, qty // multiplier, intraday, multiplier, freeze_limit)

        print(f"Placing Sell order for account {account}: option with strike price {atm_ce_strike}")
        logging.info(f"Placing Sell order for account {account} {symbol}:  option with strike price {atm_ce_strike}")
        order_id = -1
        if account == 'deepti' and hasattr(self, 'obj_1') and self.obj_1 is not None:
            order_id = self.obj_1.place_order(symbol, qty, 'SELL', atm_ce_strike, pe_ce, intraday)
            logging.info(f"API Response for {account} open order: {order_id}")
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Order placement failed for {account} with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)
                order_id = self.obj_1.place_order(symbol, qty, 'SELL', atm_ce_strike, pe_ce, intraday)
                logging.info(f"Retry {retry_count} API Response for {account} open order: {order_id}")
        elif account == 'leelu' and hasattr(self, 'obj_2') and self.obj_2 is not None:
            order_id, _ = self.obj_2.place_order(symbol, qty, 'SELL', atm_ce_strike, pe_ce, intraday)
            # Retry up to 1 time if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 1:
                retry_count += 1
                logging.warning(f"Order placement failed for {account} with order_id={order_id}, retry {retry_count}/1...")
                time.sleep(2)
                order_id, _ = self.obj_2.place_order(symbol, qty, 'SELL', atm_ce_strike, pe_ce, intraday)
        elif account == 'avanthi' and hasattr(self, 'obj_3') and self.obj_3 is not None:
            order_id = self.obj_3.place_order(symbol, qty, 'SELL', atm_ce_strike, pe_ce, intraday)
            # Retry up to 1 time if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 1:
                retry_count += 1
                logging.warning(f"Order placement failed for {account} with order_id={order_id}, retry {retry_count}/1...")
                time.sleep(2)
                order_id = self.obj_3.place_order(symbol, qty, 'SELL', atm_ce_strike, pe_ce, intraday)
        elif account == 'kite' and hasattr(self, 'obj_4') and self.obj_4 is not None:
            order_id = self.obj_4.place_order(symbol, qty, 'SELL', atm_ce_strike, pe_ce, intraday)
            # Retry up to 1 time if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 1:
                retry_count += 1
                logging.warning(f"Order placement failed for {account} with order_id={order_id}, retry {retry_count}/1...")
                time.sleep(2)
                order_id = self.obj_4.place_order(symbol, qty, 'SELL', atm_ce_strike, pe_ce, intraday)
        elif (account == 'dummy'):
            order_id = 987654321
        else:
            logging.error(f"Invalid account or API object not initialized: {account}")
            return -1

        # Standardize result check
        if order_id == -1 or order_id == 0 or order_id is None or pd.isna(order_id):
            logging.error(f"Order failed to generate a valid ID for {account}")
            return -1

        logging.info(f"Order id for account: {order_id}")
        print(f"Order id for account: {order_id}")
        return order_id

    def buy_hedge_orders(self, account, strike, pe_ce, symbol, qty, intraday=True):
        """Buy hedge options (protective OTM options for short strangle)"""
        multiplication_factor = {
            'NIFTY': 65,
            'BANKNIFTY': 30,
            'FINNIFTY': 65,
            'MIDCPNIFTY': 50,
            'SENSEX': 20
        }
        # Use .get() with default value of 1
        multiplier = multiplication_factor.get(symbol, 1)
        qty = qty * multiplier

        # Add try/except for type conversion
        try:
            qty = int(qty)
        except (ValueError, TypeError) as e:
            logging.error(f"Invalid quantity value: {qty}. Error: {e}")
            return -1

        freeze_limit = freeze_qty_limit.get(symbol)
        if freeze_limit and qty > freeze_limit:
            return self.split_order_by_freeze_limit(self.buy_hedge_orders, self.close_hedge_orders,
                account, strike, pe_ce, symbol, qty // multiplier, intraday, multiplier, freeze_limit)

        print(f"Placing Buy hedge order for account {account}: option with strike price {strike}")
        logging.info(f"Placing Buy hedge order for account {account} {symbol}: option with strike price {strike}")
        order_id = -1
        if account == 'deepti' and hasattr(self, 'obj_1') and self.obj_1 is not None:
            order_id = self.obj_1.place_order(symbol, qty, 'BUY', strike, pe_ce, intraday)
            logging.info(f"API Response for {account} hedge order: {order_id}")
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Hedge order placement failed for {account} with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)
                order_id = self.obj_1.place_order(symbol, qty, 'BUY', strike, pe_ce, intraday)
                logging.info(f"Retry {retry_count} API Response for {account} hedge order: {order_id}")
        elif account == 'leelu' and hasattr(self, 'obj_2') and self.obj_2 is not None:
            order_id, _ = self.obj_2.place_order(symbol, qty, 'BUY', strike, pe_ce, intraday)
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Hedge order placement failed for {account} with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)
                order_id, _ = self.obj_2.place_order(symbol, qty, 'BUY', strike, pe_ce, intraday)
        elif account == 'avanthi' and hasattr(self, 'obj_3') and self.obj_3 is not None:
            order_id = self.obj_3.place_order(symbol, qty, 'BUY', strike, pe_ce, intraday)
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Hedge order placement failed for {account} with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)
                order_id = self.obj_3.place_order(symbol, qty, 'BUY', strike, pe_ce, intraday)
        elif account == 'kite' and hasattr(self, 'obj_4') and self.obj_4 is not None:
            order_id = self.obj_4.place_order(symbol, qty, 'BUY', strike, pe_ce, intraday)
            # Retry up to 1 time if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 1:
                retry_count += 1
                logging.warning(f"Hedge order placement failed for {account} with order_id={order_id}, retry {retry_count}/1...")
                time.sleep(1)
                order_id = self.obj_4.place_order(symbol, qty, 'BUY', strike, pe_ce, intraday)
        elif (account == 'dummy'):
            order_id = 987654322
        else:
            logging.error(f"Invalid account or API object not initialized: {account}")
            return -1

        # Standardize result check
        if order_id == -1 or order_id == 0 or order_id is None or pd.isna(order_id):
            logging.error(f"Hedge order failed to generate a valid ID for {account}")
            return -1

        logging.info(f"Hedge order id for account: {order_id}")
        print(f"Hedge order id for account: {order_id}")
        return order_id

    def close_hedge_orders(self, account, strike, pe_ce, symbol, qty, intraday=True):
        """Close hedge options (sell back the protective options)"""
        multiplication_factor = {
            'NIFTY': 65,
            'BANKNIFTY': 30,
            'FINNIFTY': 65,
            'MIDCPNIFTY': 50,
            'SENSEX': 20
        }
        qty = qty * multiplication_factor[symbol]

        # Convert qty to integer
        qty = int(qty)

        multiplier = multiplication_factor[symbol]
        freeze_limit = freeze_qty_limit.get(symbol)
        if freeze_limit and qty > freeze_limit:
            return self.split_order_by_freeze_limit(self.close_hedge_orders, self.buy_hedge_orders,
                account, strike, pe_ce, symbol, qty // multiplier, intraday, multiplier, freeze_limit)

        print(f"Closing hedge order for account {account}: option with strike price {strike}")
        logging.info(f"Closing hedge order for account {account}: option with strike price {strike} {symbol}")
        order_id = -1
        if (account == 'deepti' and hasattr(self, 'obj_1') and self.obj_1 is not None):
            order_id = self.obj_1.place_order(symbol, qty, 'SELL', strike, pe_ce, intraday)
            logging.info(f"API Response for {account} hedge close order: {order_id}")
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Hedge close order placement failed for {account} with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)
                order_id = self.obj_1.place_order(symbol, qty, 'SELL', strike, pe_ce, intraday)
                logging.info(f"Retry {retry_count} API Response for {account} hedge close order: {order_id}")

        elif (account == 'leelu' and hasattr(self, 'obj_2') and self.obj_2 is not None):
            order_id, _ = self.obj_2.place_order(symbol, qty, 'SELL', strike, pe_ce, intraday)
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Hedge close order placement failed for {account} with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)
                order_id, _ = self.obj_2.place_order(symbol, qty, 'SELL', strike, pe_ce, intraday)

        elif (account == 'avanthi' and hasattr(self, 'obj_3') and self.obj_3 is not None):
            order_id = self.obj_3.place_order(symbol, qty, 'SELL', strike, pe_ce, intraday)
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Hedge close order placement failed for {account} with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)
                order_id = self.obj_3.place_order(symbol, qty, 'SELL', strike, pe_ce, intraday)
        elif (account == 'kite' and hasattr(self, 'obj_4') and self.obj_4 is not None):
            order_id = self.obj_4.place_order(symbol, qty, 'SELL', strike, pe_ce, intraday)
            # Retry up to 1 time if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 1:
                retry_count += 1
                logging.warning(f"Hedge close order placement failed for {account} with order_id={order_id}, retry {retry_count}/1...")
                time.sleep(1)
                order_id = self.obj_4.place_order(symbol, qty, 'SELL', strike, pe_ce, intraday)
        elif (account == 'dummy'):
            order_id = 123456790

        # Standardize result check
        if order_id == -1 or order_id == 0 or order_id is None or pd.isna(order_id):
            logging.error(f"Hedge close order failed to generate a valid ID for {account}")
            return -1

        logging.info(f"Hedge close order id for account: {order_id}")
        return order_id

    def place_order_synthetic_future(self, account, symbol, qty, buy_sell, strike_price, pe_ce, expiry=None):
        multiplication_factor = {
            'NIFTY': 65,
            'BANKNIFTY': 30,
            'FINNIFTY': 65,
            'MIDCPNIFTY': 50
        }
        qty = qty * multiplication_factor[symbol]

        # Convert qty to integer
        qty = int(qty)

        print(f"Placing Sell order for account {account}: option with strike price {strike_price}")
        logging.info(f"Placing Sell order for account {account} {symbol}:  option with strike price {strike_price}")
        order_id = 0
        expiry_ret = None

        if account == 'deepti':
            order_id, expiry_ret = self.obj_1.place_order_synthetic_future(symbol, qty, buy_sell, strike_price, pe_ce, expiry)
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Synthetic future order placement failed with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)
                order_id, expiry_ret = self.obj_1.place_order_synthetic_future(symbol, qty, buy_sell, strike_price, pe_ce, expiry)

        if account == 'leelu':
            order_id, expiry_ret = self.obj_2.place_order_synthetic_future(symbol, qty, buy_sell, strike_price, pe_ce, expiry)
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Synthetic future order placement failed with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)
                order_id, expiry_ret = self.obj_2.place_order_synthetic_future(symbol, qty, buy_sell, strike_price, pe_ce, expiry)

        if account == 'avanthi':
            order_id, expiry_ret = self.obj_3.place_order_synthetic_future(symbol, qty, buy_sell, strike_price, pe_ce, expiry)
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Synthetic future order placement failed with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)
                order_id, expiry_ret = self.obj_3.place_order_synthetic_future(symbol, qty, buy_sell, strike_price, pe_ce, expiry)

        if account == 'kite':
            order_id, expiry_ret = self.obj_4.place_order_synthetic_future(symbol, qty, buy_sell, strike_price, pe_ce, expiry)
            # Retry up to 1 time if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 1:
                retry_count += 1
                logging.warning(f"Synthetic future order placement failed with order_id={order_id}, retry {retry_count}/1...")
                time.sleep(1)
                order_id, expiry_ret = self.obj_4.place_order_synthetic_future(symbol, qty, buy_sell, strike_price, pe_ce, expiry)

        return order_id, expiry_ret

    def place_orders_option_buy(self, account, atm_ce_strike, pe_ce, symbol, qty, buy_sell):
        multiplication_factor = {
            'NIFTY': 65,
            'BANKNIFTY': 30,
            'FINNIFTY': 65,
            'MIDCPNIFTY': 50
        }
        qty = qty * multiplication_factor[symbol]

        # Convert qty to integer
        qty = int(qty)

        print(f"Placing Sell order for account {account}: option with strike price {atm_ce_strike}")
        logging.info(f"Placing Sell order for account {account} {symbol}:  option with strike price {atm_ce_strike}")
        order_id = 0

        if account == 'deepti':
            order_id = self.obj_1.place_order_option_buy(symbol, qty, buy_sell, atm_ce_strike, pe_ce)
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Option buy order placement failed with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)
                order_id = self.obj_1.place_order_option_buy(symbol, qty, buy_sell, atm_ce_strike, pe_ce)

        if (account == 'leelu'):
            order_id = self.obj_2.place_order(symbol, qty, buy_sell, atm_ce_strike, pe_ce)
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Option buy order placement failed with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)
                order_id = self.obj_2.place_order(symbol, qty, buy_sell, atm_ce_strike, pe_ce)

        if (account == 'avanthi'):
            order_id = self.obj_3.place_order(symbol, qty, buy_sell, atm_ce_strike, pe_ce)
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Option buy order placement failed with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)
                order_id = self.obj_3.place_order(symbol, qty, buy_sell, atm_ce_strike, pe_ce)

        if (account == 'kite'):
            order_id = self.obj_4.place_order_option_buy(symbol, qty, buy_sell, atm_ce_strike, pe_ce)
            # Retry up to 1 time if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 1:
                retry_count += 1
                logging.warning(f"Option buy order placement failed with order_id={order_id}, retry {retry_count}/1...")
                time.sleep(1)
                order_id = self.obj_4.place_order_option_buy(symbol, qty, buy_sell, atm_ce_strike, pe_ce)

        logging.info(f"Order id for account: {order_id}")
        return order_id


    def close_orders(self, account, atm_ce_strike, pe_ce, symbol, qty, intraday=True):
        multiplication_factor = {
            'NIFTY': 65,
            'BANKNIFTY': 30,
            'FINNIFTY': 65,
            'MIDCPNIFTY': 50,
            'SENSEX': 20
        }
        qty = qty * multiplication_factor[symbol]

        # Convert qty to integer
        qty = int(qty)

        multiplier = multiplication_factor[symbol]
        freeze_limit = freeze_qty_limit.get(symbol)
        if freeze_limit and qty > freeze_limit:
            return self.split_order_by_freeze_limit(self.close_orders, self.place_orders,
                account, atm_ce_strike, pe_ce, symbol, qty // multiplier, intraday, multiplier, freeze_limit)

        print(f"Closing order for account {account}: option with strike price {atm_ce_strike}")
        logging.info(f"Closing order for account {account}: option with strike price {atm_ce_strike} {symbol}")
        order_id = -1
        if (account == 'deepti' and hasattr(self, 'obj_1') and self.obj_1 is not None):
            order_id = self.obj_1.place_order(symbol, qty, 'BUY', atm_ce_strike, pe_ce, intraday)
            logging.info(f"API Response for {account} close order: {order_id}")
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Close order placement failed for {account} with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)  # Brief delay between retries
                order_id = self.obj_1.place_order(symbol, qty, 'BUY', atm_ce_strike, pe_ce, intraday)
                logging.info(f"Retry {retry_count} API Response for {account} close order: {order_id}")

        elif (account == 'leelu' and hasattr(self, 'obj_2') and self.obj_2 is not None):
            order_id, _ = self.obj_2.place_order(symbol, qty, 'BUY', atm_ce_strike, pe_ce, intraday)
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Close order placement failed for {account} with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)  # Brief delay between retries
                order_id, _ = self.obj_2.place_order(symbol, qty, 'BUY', atm_ce_strike, pe_ce, intraday)

        elif (account == 'avanthi' and hasattr(self, 'obj_3') and self.obj_3 is not None):
            order_id = self.obj_3.place_order(symbol, qty, 'BUY', atm_ce_strike, pe_ce, intraday)
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Close order placement failed for {account} with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)  # Brief delay between retries
                order_id = self.obj_3.place_order(symbol, qty, 'BUY', atm_ce_strike, pe_ce, intraday)
        elif (account == 'kite' and hasattr(self, 'obj_4') and self.obj_4 is not None):
            order_id = self.obj_4.place_order(symbol, qty, 'BUY', atm_ce_strike, pe_ce, intraday)
            # Retry up to 1 time if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 1:
                retry_count += 1
                logging.warning(f"Close order placement failed for {account} with order_id={order_id}, retry {retry_count}/1...")
                time.sleep(1)  # Brief delay between retries
                order_id = self.obj_4.place_order(symbol, qty, 'BUY', atm_ce_strike, pe_ce, intraday)
        elif (account == 'dummy'):
            order_id = 123456789

        # Standardize result check - ensure we don't return NaN/None to the strategy
        if order_id == -1 or order_id == 0 or order_id is None or pd.isna(order_id):
            logging.error(f"Close order failed to generate a valid ID for {account}")
            return -1

        logging.info(f"Order id for close account: {order_id}")
        return order_id

    def get_ledger_balance(self, account):
        """Get the ledger balance for a specific account"""
        print(f"Fetching ledger balance for account: {account}")
        balance = 0.0
        if account == 'deepti' and hasattr(self, 'obj_1') and self.obj_1 is not None:
            balance = self.obj_1.get_ledger_balance()
        elif account == 'leelu' and hasattr(self, 'obj_2') and self.obj_2 is not None:
            balance = self.obj_2.get_ledger_balance()
        elif account == 'avanthi' and hasattr(self, 'obj_3') and self.obj_3 is not None:
            balance = self.obj_3.get_ledger_balance()
        elif account == 'kite' and hasattr(self, 'obj_4') and self.obj_4 is not None:
            balance = self.obj_4.get_ledger_balance()
        elif account == 'dummy':
            balance = 100000.0
        else:
            logging.error(f"Invalid account or API object not initialized: {account}")
            return 0.0

        print(f"Ledger balance for {account}: {balance}")
        return balance

    def get_fund_details(self, account):
        """Get fund details for a specific account (cash, collateral, margin, holdings)"""
        if account == 'deepti' and hasattr(self, 'obj_1') and self.obj_1 is not None:
            return self.obj_1.get_fund_details()
        elif account == 'leelu' and hasattr(self, 'obj_2') and self.obj_2 is not None:
            return self.obj_2.get_fund_details()
        elif account == 'avanthi' and hasattr(self, 'obj_3') and self.obj_3 is not None:
            return self.obj_3.get_fund_details()
        elif account == 'kite' and hasattr(self, 'obj_4') and self.obj_4 is not None:
            return self.obj_4.get_fund_details()
        elif account == 'dummy':
            return {
                'cash_balance': 100000.0, 'collateral': 0.0, 'margin_used': 0.0,
                'margin_available': 100000.0, 'holdings_value': 0.0, 'net_balance': 100000.0,
            }
        else:
            logging.error(f"Invalid account or API object not initialized: {account}")
            return None

    def _broker(self, account):
        return {'deepti': self.obj_1, 'leelu': self.obj_2, 'avanthi': self.obj_3, 'kite': self.obj_4}.get(account)

    def place_sl_buy(self, account, strike, pe_ce, symbol, qty, trigger_price, limit_price, intraday=False):
        """Broker-side stop-loss limit BUY for a sold option leg. qty is in lots.
        Splits at the exchange freeze limit like place_orders. Returns the order id
        (comma-joined if split) or -1; chunks already placed are cancelled on failure."""
        multiplier = {'NIFTY': 65, 'BANKNIFTY': 30, 'FINNIFTY': 65, 'MIDCPNIFTY': 50, 'SENSEX': 20}.get(symbol, 1)
        broker = self._broker(account)
        if broker is None or not hasattr(broker, 'place_sl_buy_order'):
            logging.error(f"place_sl_buy: no broker connection for {account}")
            return -1
        freeze = freeze_qty_limit.get(symbol)
        max_lots = max(1, (freeze // multiplier)) if freeze else int(qty)
        remaining, ids = int(qty), []
        while remaining > 0:
            chunk = min(remaining, max_lots)
            order_id = broker.place_sl_buy_order(symbol, chunk * multiplier, strike, pe_ce, trigger_price, limit_price, intraday)
            if order_id in (-1, 0, None, ''):
                logging.error(f"place_sl_buy failed for {account} {symbol} {strike} {pe_ce} after ids {ids}")
                if ids:
                    self.cancel_order(account, ','.join(ids))
                return -1
            ids.append(str(order_id))
            remaining -= chunk
            if remaining > 0:
                time.sleep(1)
        logging.info(f"SL buy for {account} {symbol} {strike} {pe_ce}: {qty} lots trigger {trigger_price} limit {limit_price} ids {ids}")
        return ','.join(ids)

    def cancel_order(self, account, order_id):
        """Cancel an open order (comma-joined ids for split orders). True only if every cancel was accepted."""
        broker = self._broker(account)
        if broker is None or not hasattr(broker, 'cancel_order'):
            logging.error(f"cancel_order: no broker connection for {account}")
            return False
        results = [broker.cancel_order(i.strip()) for i in str(order_id).split(',') if i.strip()]
        return bool(results) and all(results)

    def order_status(self, account, order_id, old_price):
        # Split orders store multiple ids as a comma-joined string; poll each and aggregate
        if isinstance(order_id, str) and ',' in order_id:
            statuses = []
            prices = []
            for chunk_id in order_id.split(','):
                chunk_status, chunk_price = self.order_status(account, chunk_id.strip(), old_price)
                statuses.append(chunk_status)
                prices.append(chunk_price)
            logging.info(f"Aggregated split order statuses for {account} {order_id}: {statuses}")
            if any(s in (-1, 'APIError') for s in statuses):
                return 'APIError', -1
            if any(s == 'NotFound' for s in statuses):
                return 'NotFound', -1
            if all(s == 'Complete' for s in statuses):
                return 'Complete', sum(prices) / len(prices)
            if all(s == 'Rejected' for s in statuses):
                return 'Rejected', -1
            if 'Rejected' in statuses:
                # Some chunks filled, some rejected: never auto-retry full qty
                if order_id not in self.partial_reject_alerted:
                    self.partial_reject_alerted.add(order_id)
                    self.send_telegram_alert(account, f"⚠️ Split order partially rejected | order ids: {order_id} | statuses: {statuses} | manual intervention needed")
                return 'PartialRejected', -1
            return 'Open', old_price

        print(f"Order status for order id {order_id}")
        logging.info(f"Order status for order id {order_id}")
        order_status = ''
        average_price = 0
        if (account == 'deepti'):
            order_status, average_price = self.obj_1.get_order_status(order_id)
            if (order_status == -1):
                time.sleep(1)  # Angel's orderBook is limited to ~1 request/second
                order_status, average_price = self.obj_1.get_order_status(order_id)
                if (order_status == -1):
                    # API failed twice - return error status instead of assuming Complete
                    logging.error(f"Failed to get order status for {account} order_id={order_id} after 2 retries")
                    order_status = 'APIError'
                    average_price = -1

        if (account == 'leelu'):
            order_status, average_price = self.obj_2.get_order_status(order_id)
            if (order_status == -1):
                order_status, average_price = self.obj_2.get_order_status(order_id)
                if (order_status == -1):
                    # API failed twice - return error status instead of assuming Complete
                    logging.error(f"Failed to get order status for {account} order_id={order_id} after 2 retries")
                    order_status = 'APIError'
                    average_price = -1
        if (account == 'avanthi'):
            order_status, average_price = self.obj_3.get_order_status(order_id)
            if (order_status == -1):
                order_status, average_price = self.obj_3.get_order_status(order_id)
                if (order_status == -1):
                    # API failed twice - return error status instead of assuming Complete
                    logging.error(f"Failed to get order status for {account} order_id={order_id} after 2 retries")
                    order_status = 'APIError'
                    average_price = -1

        if (account == 'kite'):
            order_status, average_price = self.obj_4.get_order_status(order_id)
            if (order_status == -1):
                order_status, average_price = self.obj_4.get_order_status(order_id)
                if (order_status == -1):
                    # API failed twice - return error status instead of assuming Complete
                    logging.error(f"Failed to get order status for {account} order_id={order_id} after 2 retries")
                    order_status = 'APIError'
                    average_price = -1

        if (account == 'dummy'):
            order_status = 'Complete'
            average_price = old_price
        return order_status, average_price

    def get_option_leg_positions(self, account, symbol, strike_price, expiry):
        """Open CE/PE legs for a synthetic-future strike: list ([] = flat) or None = unverified.

        Only implemented for Angel One (deepti); every other account returns None, which
        callers must treat as "could not verify", not as "no position".
        """
        if account == 'deepti' and getattr(self, 'obj_1', None) is not None:
            return self.obj_1.get_option_leg_positions(symbol, strike_price, expiry)
        logging.warning(f"get_option_leg_positions: not implemented for account {account}")
        return None

    def get_commodity_position(self, account, symbol, trade_type):
        """Check if there is an open commodity position at the broker matching the intended trade.

        Returns:
            (trade_type, avg_price) if a matching position is found, (None, 0) otherwise.
        """
        if account == 'deepti' and hasattr(self, 'obj_1') and self.obj_1 is not None:
            return self.obj_1.get_commodity_position(symbol, trade_type)
        elif account == 'leelu' and hasattr(self, 'obj_2') and self.obj_2 is not None:
            return self.obj_2.get_commodity_position(symbol, trade_type)
        elif account == 'avanthi' and hasattr(self, 'obj_3') and self.obj_3 is not None:
            return self.obj_3.get_commodity_position(symbol, trade_type)
        elif account == 'kite' and hasattr(self, 'obj_4') and self.obj_4 is not None:
            return self.obj_4.get_commodity_position(symbol, trade_type)
        elif account == 'dummy':
            return None, 0
        logging.error(f"get_commodity_position: invalid account or API not initialized: {account}")
        return None, 0

    def place_cash_order(self, account, symbol, quantity, side):
        print(f"Placing order for account {account}: symbol {symbol}")
        logging.info(f"Placing order for account {account} {symbol}")
        order_id = 0

        if account == 'deepti':
            order_id = self.obj_1.place_order_cash(symbol, quantity, side)
            # Retry up to 3 times if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 3:
                retry_count += 1
                logging.warning(f"Cash order placement failed with order_id={order_id}, retry {retry_count}/3...")
                time.sleep(1)
                order_id = self.obj_1.place_order_cash(symbol, quantity, side)

        if account == 'leelu':
            # Single attempt: the EW strategy already retries, and 5paisa has no
            # order-dedupe, so no extra inner retry here.
            order_id = self.obj_2.place_order_cash(symbol, quantity, side)

        if account == 'kite':
            order_id = self.obj_4.place_order_cash(symbol, quantity, side)
            # Retry up to 1 time if order_id is invalid (0, -1, or None)
            retry_count = 0
            while (order_id == -1 or order_id == 0 or order_id is None) and retry_count < 1:
                retry_count += 1
                logging.warning(f"Cash order placement failed with order_id={order_id}, retry {retry_count}/1...")
                time.sleep(1)
                order_id = self.obj_4.place_order_cash(symbol, quantity, side)

        elif account == 'dummy':
            order_id = 1122334455

        logging.info(f"Order id for account: {order_id}")
        return order_id


# Test code to simulate session expiry error
if __name__ == "__main__":
    print("\n" + "="*80)
    print("SESSION EXPIRY SIMULATION TEST")
    print("="*80 + "\n")

    print("Step 1: Creating PlaceOrder object and initializing accounts...")
    place_order = PlaceOrder()
    place_order.init_account('leelu')
    place_order.init_account('avanthi')
    print("✓ Both accounts initialized successfully\n")

    print("Step 2: Placing immediate orders (should work)...")
    print("\n--- Testing avanthi account (immediate order) ---")
    # place_orders(account, atm_ce_strike, pe_ce, symbol, qty, intraday=True)
    order_id = place_order.place_orders('avanthi', 57000, 'PE', 'BANKNIFTY', 30)
    print(f"Order ID: {order_id}")
    if order_id > 0:
        status, price = place_order.obj_3.get_order_status(order_id)
        print(f"Order Status: {status}, Price: {price}")
    else:
        print(f"❌ Order failed with order_id: {order_id}")

    print("\n--- Testing leelu account (immediate order) ---")
    # place_orders(account, atm_ce_strike, pe_ce, symbol, qty, intraday=True)
    order_id = place_order.place_orders('leelu', 57000, 'PE', 'BANKNIFTY', 30)
    print(f"Order ID: {order_id}")
    if order_id > 0:
        status, price = place_order.obj_2.get_order_status(order_id)
        print(f"Order Status: {status}, Price: {price}")
    else:
        print(f"❌ Order failed with order_id: {order_id}")

    print("\n" + "="*80)
    print("NOTE: To simulate session expiry error:")
    print("1. Wait 60+ minutes after login")
    print("2. Or manually set session to expire in fivepaise_api.py")
    print("3. Then try placing orders again")
    print("="*80 + "\n")

    # Uncomment the following to wait and test session expiry
    print("Waiting 5 seconds to simulate delay...")
    time.sleep(5)
    print("\nStep 3: Placing orders after delay...")
    order_id = place_order.place_orders('leelu', 57000, 'PE', 'BANKNIFTY', 30)
    print(f"Order ID after delay: {order_id}")
    if order_id > 0:
        status, price = place_order.obj_2.get_order_status(order_id)
        print(f"Order Status: {status}, Price: {price}")
    else:
        print(f"❌ Session expired! Order failed with order_id: {order_id}")


    time.sleep(10)
    print("\nStep 4: Placing orders after delay...")
    order_id = place_order.place_orders('avanthi', 57000, 'PE', 'BANKNIFTY', 30)
    print(f"Order ID after delay: {order_id}")
    if order_id > 0:
        status, price = place_order.obj_2.get_order_status(order_id)
        print(f"Order Status: {status}, Price: {price}")
    else:
        print(f"❌ Session expired! Order failed with order_id: {order_id}")
