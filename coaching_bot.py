"""
BOT 06 — COACHING BOT (Super MacD / Beginner Plan)
Reviews closed trades after each session, tracks the real win rate
against the 65% target, and flags recurring loss patterns. Run this
at the end of the trading window, not continuously.
"""

import sys
import os
import statistics

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from config import TARGET_WIN_RATE, TRADE_LOG_FILE
from state_bus import set_bot_status, read_jsonl

RECOMMENDATIONS_FILE = os.path.join(os.path.dirname(TRADE_LOG_FILE), "coaching_recommendations.txt")


def analyze(trades):
    closed = [t for t in trades if t.get("side") == "SELL"]
    if not closed:
        return {"message": "No closed trades yet — nothing to review."}

    wins = [t for t in closed if t.get("pnl", 0) > 0]
    losses = [t for t in closed if t.get("pnl", 0) <= 0]
    win_rate = len(wins) / len(closed)

    avg_win_pct = statistics.mean(
        [t["pnl"] / t["allocation"] for t in wins]
    ) if wins else 0
    avg_loss_pct = statistics.mean(
        [t["pnl"] / t["allocation"] for t in losses]
    ) if losses else 0

    stop_loss_exits = [t for t in losses if t.get("reason") == "STOP_LOSS"]
    take_profit_exits = [t for t in wins if t.get("reason") == "TAKE_PROFIT"]
    macd_exits = [t for t in closed if t.get("reason") == "MACD_CROSSOVER"]

    notes = []
    if win_rate < TARGET_WIN_RATE:
        notes.append(
            f"Win rate {win_rate:.0%} is below the {TARGET_WIN_RATE:.0%} target — "
            f"{len(stop_loss_exits)} of {len(closed)} trades hit the hard stop-loss."
        )
    if len(macd_exits) > len(stop_loss_exits) + len(take_profit_exits):
        notes.append("Most exits are coming from MACD crossovers rather than the TP/SL backstop — expected for this bot.")

    return {
        "total_trades": len(closed),
        "win_rate": round(win_rate, 4),
        "avg_win_pct": round(avg_win_pct, 4),
        "avg_loss_pct": round(avg_loss_pct, 4),
        "stop_loss_exits": len(stop_loss_exits),
        "take_profit_exits": len(take_profit_exits),
        "macd_crossover_exits": len(macd_exits),
        "notes": notes,
    }


def run():
    set_bot_status("coaching_bot", "running")
    trades = read_jsonl(TRADE_LOG_FILE)
    report = analyze(trades)

    with open(RECOMMENDATIONS_FILE, "w") as f:
        f.write("SUPER MACD — SESSION REVIEW\n")
        f.write("=" * 40 + "\n")
        for key, value in report.items():
            f.write(f"{key}: {value}\n")

    set_bot_status("coaching_bot", "done", detail=f"report written to {RECOMMENDATIONS_FILE}")
    print(report)


if __name__ == "__main__":
    run()
