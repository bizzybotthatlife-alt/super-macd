"""
BOT 02 — MACD BOT (Super MacD / Beginner Plan)
Computes MACD(12,26,9) off the bars data_bot.py publishes to shared
state. This replaces order_book_bot.py + momentum_bot.py combined —
there's no Level 2 feed at this tier, so MACD crossover is the only
signal. Output: BUY / SELL / NEUTRAL per symbol.

Entry logic: MACD line crosses above signal line -> BUY
Exit logic:  MACD line crosses below signal line -> SELL
"""

import sys
import os
import time

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from config import WATCHLIST, MACD_FAST, MACD_SLOW, MACD_SIGNAL, POLL_INTERVAL
from state_bus import set_bot_status, update_state, read_state, log_signal

# Tracks the previous MACD-vs-signal relationship per symbol so we only
# fire on the actual crossover moment, not on every poll while above/below.
_last_relationship = {}


def _ema(values, period):
    """Standard exponential moving average."""
    if len(values) < period:
        return []
    k = 2 / (period + 1)
    ema_vals = [sum(values[:period]) / period]  # seed with SMA
    for price in values[period:]:
        ema_vals.append(price * k + ema_vals[-1] * (1 - k))
    return ema_vals


def compute_macd(closes, fast=MACD_FAST, slow=MACD_SLOW, signal=MACD_SIGNAL):
    """
    Returns (macd_line, signal_line) as the two most recent values,
    or (None, None) if there isn't enough bar history yet.
    """
    if len(closes) < slow + signal:
        return None, None

    ema_fast = _ema(closes, fast)
    ema_slow = _ema(closes, slow)

    # Align lengths — ema_fast starts earlier than ema_slow since it seeds sooner
    offset = len(ema_fast) - len(ema_slow)
    macd_series = [f - s for f, s in zip(ema_fast[offset:], ema_slow)]

    signal_series = _ema(macd_series, signal)
    if not signal_series:
        return None, None

    return macd_series[-1], signal_series[-1]


def evaluate(symbol, bars):
    if not bars or len(bars) < MACD_SLOW + MACD_SIGNAL:
        return "NEUTRAL"

    closes = [b["close"] for b in bars]
    macd_line, signal_line = compute_macd(closes)
    if macd_line is None:
        return "NEUTRAL"

    current_rel = "above" if macd_line > signal_line else "below"
    prev_rel = _last_relationship.get(symbol)
    _last_relationship[symbol] = current_rel

    if prev_rel is None:
        return "NEUTRAL"  # first read, no crossover to compare yet

    if prev_rel == "below" and current_rel == "above":
        return "BUY"
    if prev_rel == "above" and current_rel == "below":
        return "SELL"
    return "NEUTRAL"


def run():
    set_bot_status("macd_bot", "starting")
    set_bot_status("macd_bot", "running")
    while True:
        try:
            for symbol in WATCHLIST:
                bars = read_state(f"bars:{symbol}")
                signal = evaluate(symbol, bars)
                update_state(f"signal:{symbol}", signal)
                if signal != "NEUTRAL":
                    log_signal(symbol, signal)
            set_bot_status("macd_bot", "running", detail="last eval ok")
        except Exception as e:
            set_bot_status("macd_bot", "error", detail=str(e))
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    run()
