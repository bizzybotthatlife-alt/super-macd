"""
Writes scraped + verified leads into the matching per-county tab of
OK_Border_Counties_Lead_Tracker.xlsx. Appends only -- never clears or
overwrites existing rows/notes, manually entered or otherwise.
"""
import glob
import json
import os

from openpyxl import load_workbook

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
TRACKER_PATH = os.path.join(BASE_DIR, "tracker", "OK_Border_Counties_Lead_Tracker.xlsx")
OUTPUT_DIR = os.path.join(BASE_DIR, "scraper", "output")

COLS = ["Owner Name", "Situs Address", "City", "County", "Tax ID/Parcel",
        "Legal Description", "Years Delinquent", "Total Amount Due",
        "Resale Date", "County Owned Y/N", "Status", "Notes"]


def write_county(ws, rows):
    next_row = ws.max_row + 1
    for lead in rows:
        values = [
            lead.get("owner_name"), lead.get("situs_address"), lead.get("city"),
            lead.get("county"), lead.get("tax_id_parcel"), lead.get("legal_description"),
            lead.get("years_delinquent"), lead.get("total_amount_due"),
            lead.get("resale_date"), "N", lead.get("title_status", "UNVERIFIED"),
            f"auto-imported {lead.get('scraped_at', '')}",
        ]
        for col_idx, val in enumerate(values, start=1):
            ws.cell(row=next_row, column=col_idx, value=val)
        next_row += 1


def update_master_tracker(ws_master, county, summary):
    for row in ws_master.iter_rows(min_row=2):
        if row[0].value == county:
            row[1].value = summary.get("status")           # oktaxrolls Status
            row[5].value = summary.get("lead_count", 0)     # Properties Pulled Into Pipeline
            break


def run():
    if not os.path.exists(TRACKER_PATH):
        raise SystemExit(
            f"{TRACKER_PATH} not found -- run tracker/build_tracker.py first "
            f"(or copy the real tracker into place per RECON_RUNBOOK.md)."
        )

    wb = load_workbook(TRACKER_PATH)
    ws_master = wb["Master Tracker"]
    for path in glob.glob(f"{OUTPUT_DIR}/*.json"):
        if path.endswith("_summary.json"):
            continue
        with open(path) as f:
            data = json.load(f)
        county = data["county"]
        if county not in wb.sheetnames:
            continue
        if data.get("rows"):
            write_county(wb[county], data["rows"])
        update_master_tracker(ws_master, county, {
            "status": data.get("status"), "lead_count": len(data.get("rows", [])),
        })
    wb.save(TRACKER_PATH)


if __name__ == "__main__":
    run()
