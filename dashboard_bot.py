"""
BOT 04 — DASHBOARD BOT (Super MacD / Beginner Plan)
Aggregates state from every other bot and serves it as JSON. Read-only
with respect to trading — never places or influences trades, only
reports. Runs on its own port so it never collides with Twin Swinger's
dashboard (8090).

Endpoints:
  /state    -> bot health lights, open position, recent trades/signals
  /chart    -> price bars + MACD + Bollinger Bands + RSI + volume for
               whichever symbol currently has the open trade (falls
               back to the first watchlist symbol if nothing's open)
  /journal  -> the "Journey" log — crash/restart/halt history

Run with:  python dashboard_bot.py
Then point the dashboard.html page's fetch() at http://<droplet-ip>:8091
"""

import sys
import os
import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

import datetime
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from state_bus import set_bot_status, read_state, read_jsonl
from config import (
    TRADE_LOG_FILE, SIGNAL_LOG_FILE, JOURNAL_LOG_FILE, WATCHLIST,
    TARGET_TRADES_PER_DAY, TARGET_WIN_RATE,
    ALLOCATION_TAPER, ROUND_TP_SL, CHART_TIMEFRAMES,
    MOOMOO_HOST, MOOMOO_PORT, DRAW_PCT, DRAW_WEEKDAY,
)
from moomoo import OpenQuoteContext, KLType, AuType, RET_OK

MAX_ROUND = max(ROUND_TP_SL.keys())

# Chart timeframe toggle -> either a whole number of minutes to resample
# the live 1-minute buffer into, or a Moomoo daily+ KLType to pull fresh
# history for directly (that history runs well past what the rolling
# 1-minute buffer holds, so those spans aren't resampled — they're fetched).
TIMEFRAME_MINUTES = {
    "30s": 1,   # Moomoo's finest native bar is 1-minute — 30s shows the raw 1m buffer
    "1m": 1, "3m": 3, "5m": 5, "10m": 10, "15m": 15, "20m": 20, "30m": 30, "45m": 45,
    "1h": 60, "2h": 120, "4h": 240, "8h": 480, "12h": 720,
}
TIMEFRAME_DAILY_KLTYPE = {
    "1d": (KLType.K_DAY, 60),      # ~60 daily candles = roughly a quarter
    "5d": (KLType.K_DAY, 5),
    "1mo": (KLType.K_DAY, 30),
    "1qtr": (KLType.K_WEEK, 13),   # 13 weekly candles = a quarter
    "1yr": (KLType.K_WEEK, 52),
    "all-time": (KLType.K_MON, 240),  # 20 years of monthly candles
}


def _taper_pct(trade_number):
    for start, end, pct in ALLOCATION_TAPER:
        if start <= trade_number <= end:
            return pct
    return ALLOCATION_TAPER[-1][2]


def _round_number(trade_number):
    rnd = ((max(trade_number, 1) - 1) // 4) + 1
    return min(rnd, MAX_ROUND)
from macd_bot import compute_macd
from indicators import compute_bollinger_bands, compute_rsi, resample_bars

PORT = 8091  # Twin Swinger uses 8090 — kept separate on purpose

# The bots this dashboard tracks health lights for. Order shown in the sidebar.
TRACKED_BOTS = [
    "data_bot", "macd_bot", "transaction_bot",
    "dashboard_bot", "mechanic_bot", "coaching_bot",
]

# Status -> light color. Anything not in here defaults to yellow (unknown/starting).
LIGHT_MAP = {
    "running": "green",
    "starting": "yellow",
    "error": "yellow",
    "crashed": "red",
    "halted": "red",
}


def _bot_lights():
    bots_state = read_state("bots") or {}
    lights = []
    green_count = 0
    for name in TRACKED_BOTS:
        info = bots_state.get(name, {})
        status = info.get("status", "unknown")
        color = LIGHT_MAP.get(status, "yellow")
        if color == "green":
            green_count += 1
        lights.append({
            "bot": name,
            "status": status,
            "detail": info.get("detail", ""),
            "light": color,
            "last_update": info.get("ts"),
        })
    health_pct = round((green_count / len(TRACKED_BOTS)) * 100) if TRACKED_BOTS else 0
    return lights, health_pct


def _active_symbol():
    """Whichever symbol currently has the open trade — Super MacD only
    ever holds one position at a time. Falls back to the first watchlist
    symbol (chart still useful to look at pre-trade)."""
    open_positions = read_state("open_positions") or {}
    if isinstance(open_positions, dict) and open_positions:
        return next(iter(open_positions.keys())), open_positions
    return (WATCHLIST[0] if WATCHLIST else None), {}


def _fetch_daily_history(symbol, tf):
    """Pull daily/weekly/monthly candles straight from Moomoo for chart
    timeframes that run past what the 1-minute rolling buffer holds.
    Opens a short-lived quote context just for this one request rather
    than sharing data_bot.py's persistent subscription."""
    kl_type, count = TIMEFRAME_DAILY_KLTYPE.get(tf, (KLType.K_DAY, 60))
    quote_ctx = OpenQuoteContext(host=MOOMOO_HOST, port=MOOMOO_PORT)
    try:
        ret, data = quote_ctx.get_cur_kline(symbol, count, kl_type, AuType.QFQ)
        if ret != RET_OK:
            return []
        bars = []
        for _, row in data.iterrows():
            try:
                ts = datetime.datetime.strptime(row["time_key"], "%Y-%m-%d %H:%M:%S").timestamp()
            except (ValueError, TypeError):
                ts = None
            bars.append({
                "ts": ts, "open": float(row["open"]), "high": float(row["high"]),
                "low": float(row["low"]), "close": float(row["close"]),
                "volume": float(row["volume"]),
            })
        return bars
    finally:
        quote_ctx.close()


def _chart_payload(tf="5m"):
    symbol, open_positions = _active_symbol()
    if not symbol:
        return {"symbol": None, "timeframe": tf, "timestamps": [], "closes": [], "volumes": [],
                "macd": {"line": None, "signal": None}, "bollinger": {"upper": [], "middle": [], "lower": []}, "rsi": []}

    if tf in TIMEFRAME_DAILY_KLTYPE:
        bars = _fetch_daily_history(symbol, tf)
    else:
        raw_bars = read_state(f"bars:{symbol}") or []
        bars = resample_bars(raw_bars, TIMEFRAME_MINUTES.get(tf, 5))

    closes = [b["close"] for b in bars]
    volumes = [b.get("volume", 0) for b in bars]
    timestamps = [b.get("ts") for b in bars]

    macd_line, signal_line = compute_macd(closes)
    upper, middle, lower = compute_bollinger_bands(closes)
    rsi = compute_rsi(closes)

    return {
        "symbol": symbol,
        "timeframe": tf,
        "position": open_positions.get(symbol),
        "timestamps": timestamps,
        "closes": closes,
        "volumes": volumes,
        "macd": {"line": macd_line, "signal": signal_line},
        "bollinger": {"upper": upper, "middle": middle, "lower": lower},
        "rsi": rsi,
    }


def _draw_status():
    """Biweekly draw: 15% of balance is flagged due on Friday of an even
    ISO week. Moomoo has no API to move cash to a bank, so this is purely
    informational — the dashboard flags it, the withdrawal is manual."""
    today = datetime.date.today()
    is_draw_weekday = today.weekday() == DRAW_WEEKDAY
    is_even_week = (today.isocalendar()[1] % 2) == 0
    due_today = is_draw_weekday and is_even_week
    # Days until the next Friday-of-an-even-week (0 if due today).
    days_ahead = 0
    d = today
    while not (d.weekday() == DRAW_WEEKDAY and (d.isocalendar()[1] % 2) == 0):
        d += datetime.timedelta(days=1)
        days_ahead += 1
        if days_ahead > 14:  # safety cap — should never actually hit this
            break
    return {"draw_pct": DRAW_PCT, "draw_due_today": due_today, "days_until_draw": days_ahead}


def _is_today(ts):
    a = datetime.datetime.fromtimestamp(ts)
    b = datetime.datetime.now()
    return a.date() == b.date()


def _day_str(ts):
    return datetime.datetime.fromtimestamp(ts).strftime("%a %m/%d")


def _overview_payload():
    all_trades = read_jsonl(TRADE_LOG_FILE)
    sells = [t for t in all_trades if t.get("side") == "SELL"]

    # --- Today / cycle tracker ---
    sells_today = [t for t in sells if _is_today(t["ts"])]
    wins_today = [t for t in sells_today if t.get("pnl", 0) > 0]
    realized_today = sum(t.get("pnl", 0) for t in sells_today)
    trade_count_today = len(sells_today)
    win_rate_today = (len(wins_today) / trade_count_today) if trade_count_today else None

    cycle_slots = []
    for i in range(TARGET_TRADES_PER_DAY):
        if i < len(sells_today):
            cycle_slots.append("win" if sells_today[i].get("pnl", 0) > 0 else "loss")
        elif i == len(sells_today):
            cycle_slots.append("active")
        else:
            cycle_slots.append("empty")

    # --- Open position live P&L + TP/SL progress ---
    symbol, open_positions = _active_symbol()
    live = None
    if symbol and open_positions.get(symbol):
        pos = open_positions[symbol]
        bars = read_state(f"bars:{symbol}") or []
        current_price = bars[-1]["close"] if bars else pos["entry_price"]
        entry = pos["entry_price"]
        qty = pos["qty"]
        unrealized = (current_price - entry) * qty
        tp_pct = pos.get("tp_pct") or ROUND_TP_SL.get(pos.get("round"), ROUND_TP_SL[MAX_ROUND])[0]
        sl_pct = pos.get("sl_pct") or ROUND_TP_SL.get(pos.get("round"), ROUND_TP_SL[MAX_ROUND])[1]
        tp_price = entry * (1 + tp_pct)
        sl_price = entry * (1 - sl_pct)
        progress_pct = 0
        if tp_price != entry:
            progress_pct = max(0, min(100, ((current_price - entry) / (tp_price - entry)) * 100))
        live = {
            "symbol": symbol, "entry_price": entry, "current_price": current_price,
            "qty": qty, "unrealized_pnl": unrealized, "tp_price": tp_price,
            "sl_price": sl_price, "progress_pct": round(progress_pct, 1),
        }

    # --- Risk rounds today (Round 1, 2, 3 -- 4 trades each, TP/SL tiers) ---
    # Every closed (SELL) trade was tagged with the round its TP/SL was
    # locked from. Group today's closes by round so the dashboard can show
    # each round's trades/wins/win rate alongside that round's TP/SL %.
    cycle_state = read_state("trade_cycle") or {}
    trade_number_today = cycle_state.get("trade_number", 0)
    next_trade_number = trade_number_today + 1
    current_round_num = _round_number(next_trade_number)

    rounds_by_num = {}
    for t in sells_today:
        rnd = t.get("round")
        if rnd is None:
            continue
        tp_pct, sl_pct = ROUND_TP_SL.get(rnd, ROUND_TP_SL[MAX_ROUND])
        r = rounds_by_num.setdefault(rnd, {
            "round": rnd, "trades": 0, "wins": 0,
            "tp_pct": t.get("tp_pct", tp_pct), "sl_pct": t.get("sl_pct", sl_pct),
        })
        r["trades"] += 1
        if t.get("pnl", 0) > 0:
            r["wins"] += 1

    # Make sure the in-progress round shows up even before its first trade closes.
    cur_tp_pct, cur_sl_pct = ROUND_TP_SL.get(current_round_num, ROUND_TP_SL[MAX_ROUND])
    rounds_by_num.setdefault(current_round_num, {
        "round": current_round_num, "trades": 0, "wins": 0,
        "tp_pct": cur_tp_pct, "sl_pct": cur_sl_pct,
    })

    rounds_today = []
    for rnd in sorted(rounds_by_num.keys()):
        r = rounds_by_num[rnd]
        win_rate = round((r["wins"] / r["trades"]) * 100) if r["trades"] else None
        rounds_today.append({
            "round": r["round"],
            "trades": r["trades"],
            "wins": r["wins"],
            "win_rate": win_rate,
            "tp_pct": round(r["tp_pct"] * 100, 1),
            "sl_pct": round(r["sl_pct"] * 100, 1),
            "is_current": r["round"] == current_round_num,
        })

    # --- Purchase Power Taper today (six fixed trade-pair tiers) ---
    # Independent of win/loss — purely a function of which trade number of
    # the day each closed trade was. Shows how much of the daily buying
    # power schedule has been used and how each tier performed.
    taper_tiers = []
    for start, end, pct in ALLOCATION_TAPER:
        tier_trades = [t for t in sells_today if t.get("trade_number") and start <= t["trade_number"] <= end]
        tier_wins = [t for t in tier_trades if t.get("pnl", 0) > 0]
        is_current = start <= next_trade_number <= end or (
            next_trade_number > ALLOCATION_TAPER[-1][1] and end == ALLOCATION_TAPER[-1][1]
        )
        taper_tiers.append({
            "range": f"{start}-{end}",
            "pct": round(pct * 100),
            "trades": len(tier_trades),
            "wins": len(tier_wins),
            "win_rate": round(len(tier_wins) / len(tier_trades) * 100) if tier_trades else None,
            "is_current": is_current,
        })

    current_allocation_pct = round(_taper_pct(next_trade_number) * 100)

    # --- Daily performance table (last 10 trading days that have activity) ---
    by_day = {}
    for t in sells:
        d = _day_str(t["ts"])
        by_day.setdefault(d, {"trades": 0, "wins": 0, "pnl": 0.0})
        by_day[d]["trades"] += 1
        by_day[d]["wins"] += 1 if t.get("pnl", 0) > 0 else 0
        by_day[d]["pnl"] += t.get("pnl", 0)
    days = [{"day": d, **v, "win_rate": round(v["wins"] / v["trades"] * 100)} for d, v in by_day.items()]
    days = days[-10:]

    # --- Gross profit / gross loss today (for the P&L donut) ---
    gross_profit_today = sum(t.get("pnl", 0) for t in sells_today if t.get("pnl", 0) > 0)
    gross_loss_today = sum(-t.get("pnl", 0) for t in sells_today if t.get("pnl", 0) < 0)
    profit_factor = round(gross_profit_today / gross_loss_today, 2) if gross_loss_today else None

    best_trade = max((t.get("pnl", 0) for t in sells_today), default=None)
    worst_trade = min((t.get("pnl", 0) for t in sells_today), default=None)

    account_balance = read_state("account_balance")
    this_trade_dollars = None
    if account_balance is not None:
        this_trade_dollars = round(account_balance * (current_allocation_pct / 100), 2)

    return {
        "account_balance": account_balance,
        "realized_pnl_today": realized_today,
        "gross_profit_today": gross_profit_today,
        "gross_loss_today": gross_loss_today,
        "profit_factor_today": profit_factor,
        "best_trade_today": best_trade,
        "worst_trade_today": worst_trade,
        "trade_count_today": trade_count_today,
        "win_rate_today": win_rate_today,
        "target_trades_per_day": TARGET_TRADES_PER_DAY,
        "target_win_rate": TARGET_WIN_RATE,
        "cycle_slots": cycle_slots,
        "live_position": live,
        "rounds_today": rounds_today,
        "taper_tiers": taper_tiers,
        "current_allocation_pct": current_allocation_pct,
        "this_trade_dollars": this_trade_dollars,
        "current_round": current_round_num,
        "trade_number_today": trade_number_today,
        "daily_performance": days,
        **_draw_status(),
    }


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        params = parse_qs(parsed.query)

        if path == "/state":
            lights, health_pct = _bot_lights()
            self._send_json({
                "bots": lights,
                "health_pct": health_pct,
                "open_positions": read_state("open_positions") or {},
                "recent_trades": read_jsonl(TRADE_LOG_FILE)[-25:],
                "recent_signals": read_jsonl(SIGNAL_LOG_FILE)[-25:],
            })
        elif path == "/chart":
            tf = params.get("tf", ["5m"])[0]
            if tf not in CHART_TIMEFRAMES:
                tf = "5m"
            self._send_json(_chart_payload(tf))
        elif path == "/timeframes":
            self._send_json({"timeframes": CHART_TIMEFRAMES})
        elif path == "/overview":
            self._send_json(_overview_payload())
        elif path == "/journal":
            entries = read_jsonl(JOURNAL_LOG_FILE)[-100:]
            entries.reverse()  # newest first, like Metatrader's journal tab
            self._send_json({"entries": entries})
        else:
            self._send_json({"error": "not found"}, status=404)

    def log_message(self, format, *args):
        pass  # keep the console quiet, state.json + trade_log already track everything


def run():
    set_bot_status("dashboard_bot", "starting")
    server = HTTPServer(("0.0.0.0", PORT), Handler)
    set_bot_status("dashboard_bot", "running", detail=f"serving on :{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    run()
