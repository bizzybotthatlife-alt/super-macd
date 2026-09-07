"""
Shared ledger store -- three tables: log (live feed), history (one row per
completed scan run, expandable), mechanics (bot health / error events).
Both the scraper/checker scripts and the dashboard import this.
"""
import datetime
import json
import os
import sqlite3

DB_PATH = os.path.join(os.path.dirname(__file__), "ledger.db")


def _conn():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""CREATE TABLE IF NOT EXISTS log
        (id INTEGER PRIMARY KEY, ts TEXT, message TEXT, level TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS history
        (id INTEGER PRIMARY KEY, ts TEXT, summary TEXT, counties_checked INTEGER,
         counties_usable INTEGER, leads_pulled INTEGER, detail_json TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS mechanics
        (id INTEGER PRIMARY KEY, ts TEXT, status TEXT, message TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS stage_events
        (id INTEGER PRIMARY KEY, ts TEXT, county TEXT, stage TEXT)""")
    return conn


def log(message, level="info"):
    with _conn() as c:
        c.execute("INSERT INTO log (ts, message, level) VALUES (?,?,?)",
                   (datetime.datetime.utcnow().isoformat(), message, level))


def mechanics(status, message):
    with _conn() as c:
        c.execute("INSERT INTO mechanics (ts, status, message) VALUES (?,?,?)",
                   (datetime.datetime.utcnow().isoformat(), status, message))


def record_scan(summary_text, counties_checked, counties_usable, leads_pulled, detail):
    with _conn() as c:
        c.execute("""INSERT INTO history
            (ts, summary, counties_checked, counties_usable, leads_pulled, detail_json)
            VALUES (?,?,?,?,?,?)""",
            (datetime.datetime.utcnow().isoformat(), summary_text, counties_checked,
             counties_usable, leads_pulled, json.dumps(detail)))


def record_stage_event(county, stage):
    with _conn() as c:
        c.execute("INSERT INTO stage_events (ts, county, stage) VALUES (?,?,?)",
                   (datetime.datetime.utcnow().isoformat(), county, stage))


def recent_log(limit=50):
    with _conn() as c:
        rows = c.execute("SELECT ts, message, level FROM log ORDER BY id DESC LIMIT ?", (limit,))
        return [{"ts": r[0], "message": r[1], "level": r[2]} for r in rows]


def recent_history(limit=30):
    with _conn() as c:
        rows = c.execute("""SELECT ts, summary, counties_checked, counties_usable,
            leads_pulled, detail_json FROM history ORDER BY id DESC LIMIT ?""", (limit,))
        return [{"ts": r[0], "summary": r[1], "counties_checked": r[2], "counties_usable": r[3],
                  "leads_pulled": r[4], "detail": json.loads(r[5])} for r in rows]


def recent_mechanics(limit=30):
    with _conn() as c:
        rows = c.execute("SELECT ts, status, message FROM mechanics ORDER BY id DESC LIMIT ?", (limit,))
        return [{"ts": r[0], "status": r[1], "message": r[2]} for r in rows]


def history_chart(days=7):
    """Leads pulled per day, most recent `days` days, for the History-tab bar chart."""
    with _conn() as c:
        rows = c.execute("""SELECT substr(ts,1,10) as day, SUM(leads_pulled)
            FROM history GROUP BY day ORDER BY day DESC LIMIT ?""", (days,))
        return list(reversed([{"day": r[0], "leads": r[1]} for r in rows]))


def pipeline_counts_since(cutoff_iso, stages):
    with _conn() as c:
        rows = c.execute(
            "SELECT stage, COUNT(*) FROM stage_events WHERE ts >= ? GROUP BY stage",
            (cutoff_iso,),
        )
        counts = {stage: 0 for stage in stages}
        for stage, n in rows:
            if stage in counts:
                counts[stage] = n
        return [counts[stage] for stage in stages]
