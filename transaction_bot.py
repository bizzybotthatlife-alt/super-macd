"""
BOT 03 — TRANSACTION BOT (Super MacD / Adaptive Risk Model V2)
The ONLY bot authorized to place orders. Fires on macd_bot.py's BUY
signal, exits on SELL signal OR the hard TP/SL backstop, whichever
hits first. No stacking — one open position per symbol, but re-entry
is allowed the next time a fresh BUY signal fires.

ALLOCATION RULE — fixed pair-based taper, not win/loss driven:
Every trade of the day gets a trade number (1-12+). The % of buying
power used is looked up straight from ALLOCATION_TAPER by that trade
number — trades 1-2 use 80%, 3-4 use 60%, and so on down to 5% for
trade 11 onward. It never adjusts based on whether prior trades won
or lost; it only moves with the calendar of the trading day.

RISK RULE — round-based TP/SL, locked at entry:
The same trade number also maps to a "round" (1-4 = Round 1, 5-8 =
Round 2, 9-12 = Round 3), and each round has its own take-profit/
stop-loss pair from ROUND_TP_SL. Both the taper % and the TP/SL pair
are locked in on the position the moment it's opened, so a trade that
happens to still be open when the round rolls over keeps the numbers
it entered with.

DRAW RULE: on Friday close of an even ISO week, if a draw hasn't
already been flagged this week, log a DRAW_DUE journal entry for 15%
of the current balance. Moomoo has no automated withdrawal API, so
this is a flag for you to act on manually, not an automatic transfer.
"""

import sys
import os
import time
import datetime

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from config import (
    MOOMOO_HOST, MOOMOO_PORT, MOOMOO_TRADE_PWD, MOOMOO_ACC_ID,
    WATCHLIST, ALLOCATION_TAPER, ROUND_TP_SL,
    SETTLEMENT_WAIT_SECONDS, POLL_INTERVAL,
    DRAW_PCT, DRAW_WEEKDAY,
)
from state_bus import set_bot_status, update_state, read_state, log_trade, log_journal

from moomoo import OpenSecTradeContext, TrdEnv, TrdMarket, SecurityFirm, TrdSide, OrderType, RET_OK

MAX_ROUND = max(ROUND_TP_SL.keys())

# open_positions: symbol -> {entry_price, qty, allocation, allocation_pct,
#                            trade_number, round, tp_pct, sl_pct}
open_positions = {}

# --- Trade-cycle state (persisted to state.json so a restart doesn't lose progress) ---
_cycle_state = {
    "day": None,           # date string this cycle belongs to — resets fresh each trading day
    "trade_number": 0,     # count of trades OPENED so far today (0 before the first trade)
}


def _today_str():
    return datetime.date.today().isoformat()


def _taper_pct(trade_number):
    """Look up the fixed buying-power % for a given trade number. Anything
    past the last defined tier holds at that tier's %, rather than erroring."""
    for start, end, pct in ALLOCATION_TAPER:
        if start <= trade_number <= end:
            return pct
    return ALLOCATION_TAPER[-1][2]


def _round_number(trade_number):
    """Trades 1-4 -> Round 1, 5-8 -> Round 2, 9-12 -> Round 3. Anything past
    trade 12 holds at the final round rather than erroring."""
    rnd = ((max(trade_number, 1) - 1) // 4) + 1
    return min(rnd, MAX_ROUND)


def _tp_sl_for_round(round_number):
    return ROUND_TP_SL.get(round_number, ROUND_TP_SL[MAX_ROUND])


def _load_cycle_state():
    """Pull persisted cycle state on startup so a bot restart mid-day doesn't reset the taper/round."""
    saved = read_state("trade_cycle")
    if saved and saved.get("day") == _today_str():
        _cycle_state.update(saved)
    else:
        _cycle_state.update({"day": _today_str(), "trade_number": 0})
    _persist_cycle_state()


def _persist_cycle_state():
    update_state("trade_cycle", dict(_cycle_state))


def _roll_day_if_needed():
    if _cycle_state["day"] != _today_str():
        _cycle_state.update({"day": _today_str(), "trade_number": 0})
        _persist_cycle_state()


def _check_biweekly_draw(balance):
    """Even ISO week + Friday + not already flagged this week -> log a draw-due entry."""
    today = datetime.date.today()
    iso_year, iso_week, iso_weekday = today.isocalendar()
    is_even_week = (iso_week % 2 == 0)
    is_draw_day = (today.weekday() == DRAW_WEEKDAY)
    if not (is_even_week and is_draw_day):
        return
    week_key = f"{iso_year}-W{iso_week}"
    if read_state("last_draw_week_flagged") == week_key:
        return
    draw_amount = balance * DRAW_PCT
    log_journal(
        "transaction_bot", "draw_due",
        f"15% biweekly draw due — ${draw_amount:,.2f} of ${balance:,.2f} balance "
        f"(ISO week {iso_week}). Moomoo can't auto-withdraw — pull this manually.",
    )
    update_state("last_draw_week_flagged", week_key)


def get_account_balance(trade_ctx):
    ret, data = trade_ctx.accinfo_query(trd_env=TrdEnv.REAL, acc_id=MOOMOO_ACC_ID)
    if ret != RET_OK:
        raise RuntimeError(f"Moomoo balance fetch failed: {data}")
    return float(data["power"][0])  # buying power on the margin account


def get_last_price(quote_symbol_state):
    bars = quote_symbol_state or []
    if not bars:
        return None
    return bars[-1]["close"]


def place_buy(trade_ctx, symbol, balance):
    _roll_day_if_needed()
    trade_number = _cycle_state["trade_number"] + 1
    allocation_pct = _taper_pct(trade_number)
    round_number = _round_number(trade_number)
    tp_pct, sl_pct = _tp_sl_for_round(round_number)

    allocation = balance * allocation_pct
    last_price = get_last_price(read_state(f"bars:{symbol}"))
    if not last_price:
        return
    qty = int(allocation // last_price)
    if qty <= 0:
        return

    ret, data = trade_ctx.place_order(
        price=last_price, qty=qty, code=symbol,
        trd_side=TrdSide.BUY, order_type=OrderType.MARKET,
        trd_env=TrdEnv.REAL, acc_id=MOOMOO_ACC_ID,
    )
    if ret != RET_OK:
        set_bot_status("transaction_bot", "error", detail=f"buy failed {symbol}: {data}")
        return

    open_positions[symbol] = {
        "entry_price": last_price, "qty": qty, "allocation": allocation,
        "allocation_pct": allocation_pct, "trade_number": trade_number,
        "round": round_number, "tp_pct": tp_pct, "sl_pct": sl_pct,
    }
    log_trade({
        "symbol": symbol, "side": "BUY", "price": last_price, "qty": qty,
        "allocation": allocation, "allocation_pct": allocation_pct,
        "trade_number": trade_number, "round": round_number,
        "tp_pct": tp_pct, "sl_pct": sl_pct,
    })

    _cycle_state["trade_number"] = trade_number
    _persist_cycle_state()


def place_sell(trade_ctx, symbol, reason):
    pos = open_positions.get(symbol)
    if not pos:
        return
    last_price = get_last_price(read_state(f"bars:{symbol}"))
    if not last_price:
        return

    ret, data = trade_ctx.place_order(
        price=last_price, qty=pos["qty"], code=symbol,
        trd_side=TrdSide.SELL, order_type=OrderType.MARKET,
        trd_env=TrdEnv.REAL, acc_id=MOOMOO_ACC_ID,
    )
    if ret != RET_OK:
        set_bot_status("transaction_bot", "error", detail=f"sell failed {symbol}: {data}")
        return

    pnl = (last_price - pos["entry_price"]) * pos["qty"]
    won = pnl > 0
    log_trade({
        "symbol": symbol, "side": "SELL", "price": last_price, "qty": pos["qty"],
        "allocation": pos["allocation"], "allocation_pct": pos["allocation_pct"],
        "trade_number": pos["trade_number"], "round": pos["round"],
        "tp_pct": pos["tp_pct"], "sl_pct": pos["sl_pct"],
        "pnl": pnl, "reason": reason,
    })

    # Round-boundary note — informational only, does not change any numbers.
    prior_round = _round_number(pos["trade_number"])
    next_round = _round_number(pos["trade_number"] + 1)
    if next_round != prior_round:
        tp_next, sl_next = _tp_sl_for_round(next_round)
        log_journal(
            "transaction_bot", "round_advanced",
            f"Trade {pos['trade_number']} closed ({'WIN' if won else 'LOSS'}) — "
            f"entering Round {next_round}, TP/SL now {int(tp_next*100)}%/{int(sl_next*100)}%",
        )

    del open_positions[symbol]
    time.sleep(SETTLEMENT_WAIT_SECONDS)  # let the sale post before re-pulling balance


def check_backstop(symbol):
    """Hard TP / hard SL for the round this position was opened in — checked
    every poll regardless of MACD state. The TP/SL % is locked to the
    position at entry, so it doesn't shift if the round rolls over mid-trade."""
    pos = open_positions.get(symbol)
    if not pos:
        return None
    last_price = get_last_price(read_state(f"bars:{symbol}"))
    if not last_price:
        return None
    change_pct = (last_price - pos["entry_price"]) / pos["entry_price"]
    if change_pct >= pos["tp_pct"]:
        return "TAKE_PROFIT"
    if change_pct <= -pos["sl_pct"]:
        return "STOP_LOSS"
    return None


def run():
    set_bot_status("transaction_bot", "starting")
    _load_cycle_state()
    trade_ctx = OpenSecTradeContext(
        filter_trdmarket=TrdMarket.US, host=MOOMOO_HOST, port=MOOMOO_PORT,
        security_firm=SecurityFirm.FUTUSECURITIES,
    )
    trade_ctx.unlock_trade(MOOMOO_TRADE_PWD)

    set_bot_status("transaction_bot", "running")
    while True:
        try:
            _roll_day_if_needed()
            balance = get_account_balance(trade_ctx)
            _check_biweekly_draw(balance)

            for symbol in WATCHLIST:
                backstop = check_backstop(symbol)
                if backstop:
                    place_sell(trade_ctx, symbol, reason=backstop)
                    continue

                signal = read_state(f"signal:{symbol}")
                if signal == "BUY" and symbol not in open_positions:
                    place_buy(trade_ctx, symbol, balance)
                elif signal == "SELL" and symbol in open_positions:
                    place_sell(trade_ctx, symbol, reason="MACD_CROSSOVER")

            next_trade_number = _cycle_state["trade_number"] + 1
            next_pct = _taper_pct(next_trade_number)
            next_round = _round_number(next_trade_number)

            update_state("open_positions", open_positions)
            update_state("account_balance", balance)
            set_bot_status(
                "transaction_bot", "running",
                detail=(
                    f"balance ${balance:,.2f} | trade {_cycle_state['trade_number']}/12 "
                    f"| next: Round {next_round} @ {int(next_pct*100)}% buying power"
                ),
            )
        except Exception as e:
            set_bot_status("transaction_bot", "error", detail=str(e))
        time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    run()
