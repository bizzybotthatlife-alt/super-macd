"""
BOT 01 — DATA BOT (Super MacD / Adaptive Risk Model V2)
Pulls 1-minute price bars from the Moomoo API via a local/cloud OpenD
gateway and publishes them to the shared state bus. This bot does ONE
job: fetch, normalize, publish. It does not evaluate MACD and does not
make trading decisions — that's macd_bot.py's job.

Bars are kept at 1-minute resolution (the finest Moomoo supports) so
the dashboard can resample them into any of its intraday timeframe
toggle options (1m up through 12h) on the fly. MACD itself still runs
off the same 1-minute closes — see MACD_FAST/SLOW/SIGNAL in config.py
if you want the trading signal itself to run on a coarser resolution
than the chart.

Requires: pip install moomoo-api
Requires: Moomoo OpenD running and reachable at MOOMOO_HOST:MOOMOO_PORT
"""

import sys
import os
import time
import datetime

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from config import MOOMOO_HOST, MOOMOO_PORT, WATCHLIST, BAR_TIMEFRAME, BAR_LOOKBACK, POLL_INTERVAL
from state_bus import set_bot_status, update_state

from moomoo import OpenQuoteContext, KLType, AuType, RET_OK

TIMEFRAME_MAP = {
    "1min": KLType.K_1M,
    "5min": KLType.K_5M,
    "15min": KLType.K_15M,
}


def _to_epoch(time_key):
    """Moomoo returns time_key as 'YYYY-MM-DD HH:MM:SS' — convert to unix
    epoch seconds so the dashboard can resample/format it directly."""
    try:
        return datetime.datetime.strptime(time_key, "%Y-%m-%d %H:%M:%S").timestamp()
    except (ValueError, TypeError):
        return time.time()


def fetch_bars(quote_ctx, symbol, timeframe=BAR_TIMEFRAME, lookback=BAR_LOOKBACK):
    """Pull recent bars for one symbol from Moomoo's quote API."""
    kl_type = TIMEFRAME_MAP.get(timeframe, KLType.K_1M)
    ret, data = quote_ctx.get_cur_kline(symbol, lookback, kl_type, AuType.QFQ)
    if ret != RET_OK:
        raise RuntimeError(f"Moomoo bar fetch failed for {symbol}: {data}")
    bars = []
    for _, row in data.iterrows():
        bars.append({
            "ts": _to_epoch(row["time_key"]),
            "time": row["time_key"],
            "open": float(row["open"]),
            "high": float(row["high"]),
            "low": float(row["low"]),
            "close": float(row["close"]),
            "volume": float(row["volume"]),
        })
    return bars


def run():
    set_bot_status("data_bot", "starting")
    quote_ctx = OpenQuoteContext(host=MOOMOO_HOST, port=MOOMOO_PORT)
    # Subscribe once so cur_kline pulls are fast on every poll
    quote_ctx.subscribe(WATCHLIST, [TIMEFRAME_MAP.get(BAR_TIMEFRAME, KLType.K_1M)])

    set_bot_status("data_bot", "running")
    while True:
        try:
            for symbol in WATCHLIST:
                bars = fetch_bars(quote_ctx, symbol)
                update_state(f"bars:{symbol}", bars)
            set_bot_status("data_bot", "running", detail=f"last pull ok, {len(WATCHLIST)} symbols")
        except Exception as e:
            set_bot_status("data_bot", "error", detail=str(e))
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    run()
