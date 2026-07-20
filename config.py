"""
SUPER MACD — CONFIG
Beginner Plan bot. All data + execution flows through the Moomoo API —
no Alpaca, no Polygon, no order book leg. Fill in your real Moomoo
OpenD connection details and watchlist below.
"""

import os

# --- Moomoo OpenD connection ---
# OpenD is the local/cloud gateway app Moomoo requires you to run.
# Defaults below match a standard OpenD install on the same droplet.
MOOMOO_HOST = os.getenv("MOOMOO_HOST", "127.0.0.1")
MOOMOO_PORT = int(os.getenv("MOOMOO_PORT", "11111"))

# Moomoo account credentials — set these as environment variables on the
# droplet, never hardcode real keys in this file before pushing to GitHub.
MOOMOO_TRADE_PWD = os.getenv("MOOMOO_TRADE_PWD", "")
MOOMOO_ACC_ID = os.getenv("MOOMOO_ACC_ID", "")  # your margin account ID

# --- Watchlist ---
WATCHLIST = [
    "US.AAPL",
    "US.TSLA",
    "US.NVDA",
    "US.AMD",
    "US.SPY",
]

# --- MACD settings ---
MACD_FAST = 12
MACD_SLOW = 26
MACD_SIGNAL = 9
BAR_TIMEFRAME = "1min"
# 780 one-minute bars = a full 13-hour rolling window — enough for the
# dashboard to resample up through the 12h chart timeframe toggle and
# still leave headroom for MACD(12,26,9) to settle.
BAR_LOOKBACK = 780

# --- Dashboard chart timeframe toggle ---
# Resolutions the dashboard lets you switch the chart between. Anything
# up to "12h" is resampled on the fly from the 1-minute rolling buffer
# above. "1d" and longer pull directly from Moomoo's own daily/weekly
# history since they run past what the rolling buffer holds.
CHART_TIMEFRAMES = [
    "30s", "1m", "3m", "5m", "10m", "15m", "20m", "30m", "45m",
    "1h", "2h", "4h", "8h", "12h",
    "1d", "5d", "1mo", "1qtr", "1yr", "all-time",
]

# --- Position sizing: FIXED PAIR-BASED TAPER ---
# Buying power is set purely by which pair of trades the day is on —
# NOT by whether prior trades won or lost. Locked in at entry, tied to
# the day's liquidity curve: heaviest right at the 6:30-8:30 AM open,
# thinning out by late morning.
# (start_trade_number, end_trade_number, purchasing_power_pct)
ALLOCATION_TAPER = [
    (1, 2, 0.80),
    (3, 4, 0.60),
    (5, 6, 0.40),
    (7, 8, 0.20),
    (9, 10, 0.10),
    (11, 12, 0.05),
]
SETTLEMENT_WAIT_SECONDS = 60

# --- Exit backstop: ROUND-BASED TP/SL (2:1 reward:risk every round) ---
# Round = which group of 4 trades the day is on (1-4, 5-8, 9-12).
# Round 1 runs the widest TP/SL since liquidity is best right at the
# open; Round 3 tightens up as liquidity thins into late morning.
# round_number -> (take_profit_pct, stop_loss_pct)
ROUND_TP_SL = {
    1: (0.15, 0.075),
    2: (0.10, 0.05),
    3: (0.05, 0.025),
}

# --- Biweekly draw (withdrawal) ---
# 15% of current balance is drawn every 2 weeks, on the even week.
# Moomoo has no API for moving money to a bank, so the bot can't pull
# cash out on its own — instead it flags the draw as due in the
# journal log on the scheduled day so you can pull it manually.
DRAW_PCT = 0.15
DRAW_WEEKDAY = 4  # 0=Monday ... 4=Friday. Draw is flagged at Friday close of an even week.

# --- Cadence ---
POLL_INTERVAL = 15  # seconds
TARGET_TRADES_PER_DAY = 12

# --- Shared state / logs ---
STATE_FILE = os.path.join(os.path.dirname(__file__), "state.json")
TRADE_LOG_FILE = os.path.join(os.path.dirname(__file__), "trade_log.jsonl")
SIGNAL_LOG_FILE = os.path.join(os.path.dirname(__file__), "signal_log.jsonl")
JOURNAL_LOG_FILE = os.path.join(os.path.dirname(__file__), "journal.jsonl")  # dashboard "journey" tab

TARGET_WIN_RATE = 0.65
