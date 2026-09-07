"""
One-time builder for a fresh OK_Border_Counties_Lead_Tracker.xlsx.

Run this ONCE. If a real tracker with Bizzy B's manually-confirmed notes
already exists, do NOT run this again over it -- copy the real file into
this directory instead (see ../RECON_RUNBOOK.md) and skip straight to
excel_writer.py, which only appends rows and never recreates the workbook.
"""
import json
import os

from openpyxl import Workbook

TRACKER_PATH = os.path.join(os.path.dirname(__file__), "OK_Border_Counties_Lead_Tracker.xlsx")
CONFIG_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "scraper", "county_config.json")

COUNTIES = [
    "Blaine", "Kingfisher", "Payne", "Logan", "Lincoln", "Canadian", "Cleveland",
    "McClain", "Pottawatomie", "Seminole", "Caddo", "Grady", "Garvin", "Pontotoc",
    "Comanche", "Stephens", "Murray", "Cotton", "Jefferson", "Carter", "Johnston",
    "Love", "Marshall",
]

MASTER_HEADERS = [
    "County", "oktaxrolls Status", "List Type Found", "PDF Link/Source",
    "Date Checked", "Properties Pulled Into Pipeline", "Assessor Recon Status", "Notes",
]

COUNTY_TAB_HEADERS = [
    "Owner Name", "Situs Address", "City", "County", "Tax ID/Parcel",
    "Legal Description", "Years Delinquent", "Total Amount Due",
    "Resale Date", "County Owned Y/N", "Status", "Notes",
]


def build():
    if os.path.exists(TRACKER_PATH):
        raise SystemExit(
            f"{TRACKER_PATH} already exists -- refusing to overwrite. "
            f"Delete it first if you really want a fresh one."
        )

    with open(CONFIG_PATH) as f:
        county_config = json.load(f)

    wb = Workbook()
    ws_master = wb.active
    ws_master.title = "Master Tracker"
    ws_master.append(MASTER_HEADERS)

    for county in COUNTIES:
        cfg = county_config.get(county, {})
        ws_master.append([
            county,
            cfg.get("list_type_found", "PENDING_RECON"),
            cfg.get("list_type_found", "PENDING_RECON"),
            cfg.get("source_link") or "",
            cfg.get("last_checked") or "",
            0,
            "PENDING_RECON",
            cfg.get("notes", ""),
        ])

        ws_county = wb.create_sheet(title=county[:31])
        ws_county.append(COUNTY_TAB_HEADERS)

    wb.save(TRACKER_PATH)
    print(f"Built {TRACKER_PATH} with Master Tracker + {len(COUNTIES)} county tabs.")


if __name__ == "__main__":
    build()
