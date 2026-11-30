"""Module recording every strike of each option chain snapshot, for backtests """

# pylint: disable=W1203
# pylint: disable=W0718
# pylint: disable=C0301
# pylint: disable=C0116
# pylint: disable=C0103
# OptionChainData calls record() with the full chain (all strikes of the expiry it
# fetched, not just the strikes it keeps). At most one snapshot per symbol per minute
# is kept; during the day it is appended to
#   csv/option_chain_full_<SYMBOL>_<YYYY-MM-DD>.csv
# and finalize() (main loop, 15:45) turns each of the day's files into
#   csv/option_chain_full_<SYMBOL>_<YYYY-MM-DD>.parquet
# and removes the CSV. Parquet files cannot be appended to, so writing them once a
# day is what keeps a crash from losing the day. Without pyarrow the CSV is kept.
# Columns follow the free 1-minute option data (ml_test/convert_free_options.py):
#   timestamp (snapshot minute), open/high/low/close (all = last traded price, a
#   snapshot has no bar), volume (the day's cumulative volume as the source reports
#   it, blank if the source has none), oi, strike, option_type, contract_expiry,
#   plus spot, time (exact snapshot time) and source (nse / groww / bse).
# Recording must never break a strategy: every error is logged and swallowed.
import glob
import logging
import os
from datetime import datetime
import pandas as pd

logger = logging.getLogger(__name__)

CSV_DIR = 'csv'
COLUMNS = ['timestamp', 'open', 'high', 'low', 'close', 'volume', 'oi', 'strike', 'option_type',
           'contract_expiry', 'spot', 'time', 'source']
SESSION = ('09:15', '15:30')
SKIP_SYMBOLS = {'SENSEX'}  # not recorded (user choice, 2026-11-29)
_last_minute = {}  # symbol -> last minute recorded, shared by every OptionChainData instance


def record(symbol, source, expiry, spot, rows, now=None, csv_dir=CSV_DIR):
    """rows: iterable of dicts with strike, option_type ('CE'/'PE'), ltp, oi, volume (may be None)."""
    try:
        now = now or datetime.now()
        minute = now.replace(second=0, microsecond=0)
        if symbol in SKIP_SYMBOLS or not SESSION[0] <= now.strftime('%H:%M') <= SESSION[1] or _last_minute.get(symbol) == minute:
            return 0
        df = pd.DataFrame(list(rows), columns=['strike', 'option_type', 'ltp', 'oi', 'volume'])
        if df.empty:
            return 0
        for c in ('open', 'high', 'low', 'close'):
            df[c] = pd.to_numeric(df['ltp'], errors='coerce')
        df['timestamp'] = minute.strftime('%Y-%m-%d %H:%M:%S')
        df['contract_expiry'] = pd.Timestamp(expiry).strftime('%Y-%m-%d') if expiry is not None else ''
        df['spot'] = spot
        df['time'] = now.strftime('%Y-%m-%d %H:%M:%S')
        df['source'] = source
        path = os.path.join(csv_dir, f"option_chain_full_{symbol}_{now.strftime('%Y-%m-%d')}.csv")
        df[COLUMNS].to_csv(path, mode='a', header=not os.path.exists(path), index=False)
        _last_minute[symbol] = minute
        return len(df)
    except Exception as e:
        logger.error(f"Option chain record failed for {symbol}: {e}")
        return 0


def finalize(day=None, csv_dir=CSV_DIR):
    """Convert the day's CSVs to Parquet and delete each CSV once its Parquet reads back complete."""
    day = (day or datetime.now()).strftime('%Y-%m-%d')
    done = {}
    for path in glob.glob(os.path.join(csv_dir, f"option_chain_full_*_{day}.csv")):
        try:
            df = pd.read_csv(path)
            df['timestamp'] = pd.to_datetime(df['timestamp'])
            df['time'] = pd.to_datetime(df['time'])
            for c in ('open', 'high', 'low', 'close', 'spot', 'strike'):
                df[c] = pd.to_numeric(df[c], errors='coerce').astype('float32' if c != 'spot' else 'float64')
            for c in ('volume', 'oi'):
                df[c] = pd.to_numeric(df[c], errors='coerce')  # float: blank volume stays NaN
            out = path[:-4] + '.parquet'
            df.to_parquet(out, index=False)
            if len(pd.read_parquet(out, columns=['strike'])) != len(df):
                raise IOError(f"{out} row count does not match {path}")
            os.remove(path)
            done[os.path.basename(out)] = len(df)
        except ImportError as e:
            logger.warning(f"No Parquet engine ({e}); keeping {path}")
        except Exception as e:
            logger.error(f"Parquet conversion failed for {path}: {e}", exc_info=True)
    logger.info(f"Option chain parquet {day}: {done}")
    return done


def rows_from_frame(df, option_type, strike_col, ltp_col, oi_col, volume_col=None):
    """record() rows from one side (CE or PE) of a parsed chain frame."""
    if df is None or df.empty:
        return []
    volume = df[volume_col] if volume_col and volume_col in df.columns else [None] * len(df)
    return [{'strike': k, 'option_type': option_type, 'ltp': p, 'oi': o, 'volume': v}
            for k, p, o, v in zip(df[strike_col], df[ltp_col], df[oi_col], volume)]
