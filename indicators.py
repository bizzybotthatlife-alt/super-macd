"""
INDICATORS — shared technical indicator math for the dashboard chart.
MACD itself lives in macd_bot.py (that's the trading logic bot) — this
file only holds the extra indicators the dashboard displays alongside
it: Bollinger Bands and RSI. Volume is just read straight off the bars.
resample_bars() aggregates the 1-minute rolling buffer into whatever
coarser timeframe the dashboard's chart toggle asks for.
"""


def resample_bars(bars, minutes):
    """Aggregate a list of {"ts","open","high","low","close","volume"}
    bars (1-minute resolution, ascending by ts) into candles `minutes`
    long. Candle boundaries are anchored to minutes-since-epoch buckets
    so they land on consistent lines across refreshes rather than
    drifting based on where the buffer happens to start.
    `minutes <= 1` (or an empty buffer) returns the bars unchanged —
    that's the native 1-minute resolution, nothing to aggregate."""
    if not bars or minutes is None or minutes <= 1:
        return bars

    bucket_seconds = minutes * 60
    out = []
    current_bucket = None
    candle = None
    for b in bars:
        ts = b.get("ts")
        if ts is None:
            continue
        bucket = int(ts // bucket_seconds) * bucket_seconds
        if bucket != current_bucket:
            if candle:
                out.append(candle)
            candle = {
                "ts": bucket, "open": b["open"], "high": b["high"],
                "low": b["low"], "close": b["close"], "volume": b.get("volume", 0),
            }
            current_bucket = bucket
        else:
            candle["high"] = max(candle["high"], b["high"])
            candle["low"] = min(candle["low"], b["low"])
            candle["close"] = b["close"]
            candle["volume"] += b.get("volume", 0)
    if candle:
        out.append(candle)
    return out


def compute_bollinger_bands(closes, period=20, num_std=2):
    """
    Returns (upper_band, middle_band, lower_band) lists, aligned to the
    tail of `closes` (shorter than closes by `period - 1`).
    Middle band = simple moving average. Upper/lower = SMA +/- N std devs.
    """
    if len(closes) < period:
        return [], [], []

    upper, middle, lower = [], [], []
    for i in range(period - 1, len(closes)):
        window = closes[i - period + 1:i + 1]
        sma = sum(window) / period
        variance = sum((p - sma) ** 2 for p in window) / period
        std = variance ** 0.5
        middle.append(sma)
        upper.append(sma + num_std * std)
        lower.append(sma - num_std * std)

    return upper, middle, lower


def compute_rsi(closes, period=14):
    """
    Standard Wilder RSI. Returns a list aligned to the tail of `closes`
    (shorter by `period`). Values run 0-100; >70 overbought, <30 oversold.
    """
    if len(closes) < period + 1:
        return []

    gains, losses = [], []
    for i in range(1, len(closes)):
        change = closes[i] - closes[i - 1]
        gains.append(max(change, 0))
        losses.append(max(-change, 0))

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    rsi_vals = []

    def _rsi_from_avgs(ag, al):
        if al == 0:
            return 100.0
        rs = ag / al
        return 100 - (100 / (1 + rs))

    rsi_vals.append(_rsi_from_avgs(avg_gain, avg_loss))

    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
        rsi_vals.append(_rsi_from_avgs(avg_gain, avg_loss))

    return rsi_vals
