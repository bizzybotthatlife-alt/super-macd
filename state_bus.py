"""
SUPER MACD — STATE BUS
Same shared-state pattern as Twin Swinger. A single JSON file holds live
status for every bot, plus append-only JSONL logs for signals and trades.
No database needed — this keeps the whole system readable on the droplet
with just `cat state.json`.
"""

import json
import os
import time
from config import STATE_FILE, TRADE_LOG_FILE, SIGNAL_LOG_FILE, JOURNAL_LOG_FILE

_LOCK_RETRY = 0.05


def _read_all():
    if not os.path.exists(STATE_FILE):
        return {}
    try:
        with open(STATE_FILE, "r") as f:
            return json.load(f)
    except (json.JSONDecodeError, FileNotFoundError):
        return {}


def _write_all(data):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, STATE_FILE)  # atomic swap, avoids partial reads


def update_state(key, value):
    data = _read_all()
    data[key] = value
    data["_last_update"] = time.time()
    _write_all(data)


def read_state(key=None):
    data = _read_all()
    if key is None:
        return data
    return data.get(key)


def set_bot_status(bot_name, status, detail=""):
    data = _read_all()
    bots = data.get("bots", {})
    bots[bot_name] = {"status": status, "detail": detail, "ts": time.time()}
    data["bots"] = bots
    _write_all(data)


def log_signal(symbol, signal, meta=None):
    entry = {"ts": time.time(), "symbol": symbol, "signal": signal, "meta": meta or {}}
    with open(SIGNAL_LOG_FILE, "a") as f:
        f.write(json.dumps(entry) + "\n")


def log_trade(entry):
    entry["ts"] = entry.get("ts", time.time())
    with open(TRADE_LOG_FILE, "a") as f:
        f.write(json.dumps(entry) + "\n")


def log_journal(bot_name, event, detail=""):
    """
    Plain-English event log for the dashboard's Journey tab — every
    crash, restart, and halt gets a line here so you can see what
    happened and why without digging through raw bot statuses.
    event examples: "crashed", "restarted", "halted", "recovered"
    """
    entry = {
        "ts": time.time(),
        "bot": bot_name,
        "event": event,
        "detail": detail,
    }
    with open(JOURNAL_LOG_FILE, "a") as f:
        f.write(json.dumps(entry) + "\n")


def read_jsonl(path):
    if not os.path.exists(path):
        return []
    out = []
    with open(path, "r") as f:
        for line in f:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out
