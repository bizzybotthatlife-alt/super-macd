"""
BOT 05 — MECHANIC BOT (Super MacD / Beginner Plan)
Watches all other Super MacD bots for crashes, stalled data, or auth
errors, and restarts them automatically. Runs each bot as a subprocess
and relaunches any that die. This is the only bot that touches process
management — it never places trades or evaluates signals itself.
Same 5-restarts/hour cap as Twin Swinger's mechanic_bot.py.
"""

import subprocess
import time
import sys
import os

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from state_bus import set_bot_status, update_state, log_journal

BOT_DIR = os.path.dirname(os.path.abspath(__file__))

MANAGED_BOTS = {
    "data_bot": "data_bot.py",
    "macd_bot": "macd_bot.py",
    "transaction_bot": "transaction_bot.py",
    "dashboard_bot": "dashboard_bot.py",
    # coaching_bot runs on its own schedule (end of session), not continuously
}

MAX_RESTARTS_PER_HOUR = 5
CHECK_INTERVAL = 10  # seconds

_processes = {}
_restart_counts = {}  # bot_name -> list of restart timestamps


def _prune_old_restarts(name):
    cutoff = time.time() - 3600
    _restart_counts[name] = [t for t in _restart_counts.get(name, []) if t > cutoff]


def _start(name, script):
    proc = subprocess.Popen(
        [sys.executable, os.path.join(BOT_DIR, script)],
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
    )
    _processes[name] = proc


def run():
    set_bot_status("mechanic_bot", "starting")
    for name, script in MANAGED_BOTS.items():
        _start(name, script)
        _restart_counts[name] = []

    set_bot_status("mechanic_bot", "running")
    while True:
        for name, script in MANAGED_BOTS.items():
            proc = _processes.get(name)
            if proc and proc.poll() is not None:  # process has died
                # Pull the last bit of stderr so the journal can say *why*, not just *that*
                reason = ""
                try:
                    err = proc.stderr.read()
                    if err:
                        reason = err.decode(errors="ignore").strip().splitlines()[-1][:300]
                except Exception:
                    pass
                set_bot_status(name, "crashed", detail=reason or "process exited unexpectedly")
                log_journal(name, "crashed", reason or "process exited unexpectedly")

                _prune_old_restarts(name)
                if len(_restart_counts[name]) >= MAX_RESTARTS_PER_HOUR:
                    set_bot_status(name, "halted", detail="restart cap hit — check logs before manual restart")
                    log_journal(name, "halted", f"hit {MAX_RESTARTS_PER_HOUR} restarts/hour cap — needs manual restart")
                    continue
                _start(name, script)
                _restart_counts[name].append(time.time())
                set_bot_status(name, "running", detail="restarted by mechanic_bot")
                set_bot_status("mechanic_bot", "running", detail=f"restarted {name}")
                log_journal(name, "restarted", f"auto-restarted by mechanic_bot ({len(_restart_counts[name])}/{MAX_RESTARTS_PER_HOUR} this hour)")
        time.sleep(CHECK_INTERVAL)


if __name__ == "__main__":
    run()
