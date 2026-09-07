import datetime
import glob
import json
import os
import subprocess
import sys

sys.path.append(os.path.dirname(__file__))
sys.path.append(os.path.dirname(os.path.dirname(__file__)))

import ledger
import scan_control
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
OUTPUT_DIR = os.path.join(BASE_DIR, "scraper", "output")
VERIFY_SCRIPT = os.path.join(BASE_DIR, "verify", "title_checker.py")

PIPELINE_STAGES = ["Scraped", "Title verified (unchanged)", "Filed", "Defaulted",
                    "Ownership transferred", "Assigned to LLC", "Secured by trust"]

# ---- county / lead status ----


@app.route("/api/status")
def status():
    counties = {}
    for path in glob.glob(f"{OUTPUT_DIR}/*.json"):
        if path.endswith("_summary.json"):
            continue
        with open(path) as f:
            data = json.load(f)
        counties[data["county"]] = {
            "status": data.get("status"),
            "lead_count": len(data.get("rows", [])),
            "qualified": sum(1 for r in data.get("rows", []) if r.get("title_status") == "QUALIFIED"),
        }
    return jsonify(counties)


@app.route("/api/lead/<county>")
def lead_detail(county):
    """Returns the first qualifying lead for a county, for the lead-detail modal.
    Extend to return a list if a county has multiple leads worth showing."""
    path = os.path.join(OUTPUT_DIR, f"{county}.json")
    try:
        with open(path) as f:
            data = json.load(f)
    except FileNotFoundError:
        return jsonify({"error": "not scraped yet"}), 404
    rows = data.get("rows", [])
    if not rows:
        return jsonify({"error": "no leads"}), 404
    return jsonify(rows[0])


# ---- per-county confirm-usable action: kicks off title verification ----


@app.route("/api/confirm/<county>", methods=["POST"])
def confirm_county(county):
    ledger.log(f"{county}: manually confirmed by Bizzy B -- queuing title verification.")
    subprocess.Popen(["python3", VERIFY_SCRIPT, "--county", county])
    return jsonify({"status": "title_check_queued", "county": county})


# ---- manual scan control ----


@app.route("/api/scan/start", methods=["POST"])
def scan_start():
    result = scan_control.start()
    ledger.log("Manual scan started by Bizzy B.")
    return jsonify(result)


@app.route("/api/scan/stop", methods=["POST"])
def scan_stop():
    result = scan_control.stop()
    ledger.log("Manual scan stopped by Bizzy B.", level="warn")
    return jsonify(result)


@app.route("/api/scan/status")
def scan_status():
    return jsonify({"running": scan_control.is_running()})


# ---- pipeline, filtered by window ----


@app.route("/api/pipeline")
def pipeline():
    window = request.args.get("window", "daily")
    since = {
        "daily": datetime.timedelta(days=1),
        "weekly": datetime.timedelta(weeks=1),
        "monthly": datetime.timedelta(days=30),
        "quarterly": datetime.timedelta(days=90),
        "annually": datetime.timedelta(days=365),
    }.get(window, datetime.timedelta(days=1))
    cutoff = (datetime.datetime.utcnow() - since).isoformat()
    counts = ledger.pipeline_counts_since(cutoff, PIPELINE_STAGES)
    return jsonify({"stages": PIPELINE_STAGES, "counts": counts})


# ---- ledger tabs ----


@app.route("/api/log")
def api_log():
    return jsonify(ledger.recent_log())


@app.route("/api/history")
def api_history():
    return jsonify(ledger.recent_history())


@app.route("/api/history/chart")
def api_history_chart():
    return jsonify(ledger.history_chart())


@app.route("/api/mechanics")
def api_mechanics():
    return jsonify(ledger.recent_mechanics())


@app.route("/")
def dashboard():
    return render_template("dashboard.html")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8093)
