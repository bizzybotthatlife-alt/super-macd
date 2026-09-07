"""
Bot That Property -- county resale-list scraper.

Reads scraper/county_config.json (built during Phase 1 recon -- see
RECON_RUNBOOK.md), pulls each county's current Resale List, and writes
normalized rows to scraper/output/<county>.json.

Only counties whose county_config.json entry has list_type_found ==
"resale_list" AND a real source_link are scraped. Everything else is
recorded with a status explaining why it wasn't (PENDING_RECON,
WRONG_LIST_TYPE, NEEDS_LINK) -- these are expected, not errors.
"""
import argparse
import datetime
import glob
import json
import logging
import os

import requests

LOG = logging.getLogger("scraper")

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "county_config.json")
OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "output")
LOG_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")

FIELDS = [
    "owner_name", "situs_address", "city", "county", "tax_id_parcel",
    "legal_description", "years_delinquent", "total_amount_due", "resale_date",
]

# oktaxrolls.com PDFs are not guaranteed to share one column layout across
# counties. Once Phase 1 recon has seen a real sample for a county, add its
# actual column order here instead of relying on FIELDS' default order.
COLUMN_MAP_OVERRIDES = {
    # "Stephens": ["owner_name", "legal_description", "situs_address", ...],
}


def _setup_logging():
    os.makedirs(LOG_DIR, exist_ok=True)
    logging.basicConfig(
        filename=os.path.join(LOG_DIR, "scraper.log"), level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )


def load_config():
    with open(CONFIG_PATH) as f:
        return json.load(f)


def scrape_county(county, cfg):
    list_type = cfg.get("list_type_found")

    if list_type in (None, "PENDING_RECON", "unconfirmed"):
        LOG.info(f"{county}: pending recon, skipped")
        return {"county": county, "status": "PENDING_RECON", "rows": []}

    if list_type != "resale_list" or cfg.get("usable") is False:
        LOG.info(f"{county}: skipped, list_type={list_type}")
        return {"county": county, "status": "WRONG_LIST_TYPE", "rows": []}

    if not cfg.get("source_link"):
        LOG.warning(f"{county}: resale_list confirmed but no source_link recorded yet")
        return {"county": county, "status": "NEEDS_LINK", "rows": []}

    fmt = cfg.get("source_format")
    if fmt == "pdf":
        rows = _parse_pdf_resale_list(cfg["source_link"], county)
    elif fmt == "html_table":
        rows = _parse_html_resale_list(cfg["source_link"], county)
    else:
        LOG.warning(f"{county}: unknown source_format {fmt}")
        return {"county": county, "status": "UNKNOWN_FORMAT", "rows": []}

    return {
        "county": county, "status": "OK", "rows": rows,
        "scraped_at": datetime.datetime.utcnow().isoformat(),
    }


def _column_order(county):
    return COLUMN_MAP_OVERRIDES.get(county, FIELDS)


def _parse_pdf_resale_list(url, county):
    import io
    import pdfplumber

    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    columns = _column_order(county)
    rows = []
    with pdfplumber.open(io.BytesIO(resp.content)) as pdf:
        for page in pdf.pages:
            table = page.extract_table()
            if not table:
                continue
            for r in table[1:]:  # skip header row
                if not r or not any(r):
                    continue
                rows.append(dict(zip(columns, r)))
    if not rows:
        raise ValueError(f"{county}: PDF parsed but yielded zero rows -- "
                          f"check whether it's scanned/image-based (needs OCR)")
    return rows


def _parse_html_resale_list(url, county):
    from bs4 import BeautifulSoup

    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    columns = _column_order(county)
    rows = []
    table = soup.find("table")
    if not table:
        raise ValueError(f"{county}: no <table> found on page")
    for tr in table.find_all("tr")[1:]:
        cells = [td.get_text(strip=True) for td in tr.find_all("td")]
        if cells:
            rows.append(dict(zip(columns, cells)))
    return rows


def run_all(counties=None):
    _setup_logging()
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    config = load_config()
    if counties:
        config = {c: cfg for c, cfg in config.items() if c in counties}
    summary = {}
    total_leads = 0
    usable_count = 0
    for county, cfg in config.items():
        if county.startswith("_"):
            continue
        try:
            result = scrape_county(county, cfg)
        except Exception as e:
            LOG.exception(f"{county}: scrape failed")
            result = {"county": county, "status": "ERROR", "error": str(e), "rows": []}
        with open(f"{OUTPUT_DIR}/{county}.json", "w") as f:
            json.dump(result, f, indent=2)
        summary[county] = {"status": result["status"], "lead_count": len(result.get("rows", []))}
        total_leads += len(result.get("rows", []))
        if result["status"] == "OK":
            usable_count += 1

    with open(f"{OUTPUT_DIR}/_summary.json", "w") as f:
        json.dump(summary, f, indent=2)

    try:
        import sys
        sys.path.append(os.path.join(os.path.dirname(os.path.dirname(__file__)), "dashboard"))
        import ledger
        ledger.log(f"Scrape run complete: {usable_count} counties usable, {total_leads} leads pulled.")
        ledger.record_scan(
            summary_text=f"{usable_count}/{len(summary)} counties usable, {total_leads} leads",
            counties_checked=len(summary), counties_usable=usable_count,
            leads_pulled=total_leads, detail=summary,
        )
    except Exception:
        LOG.exception("ledger logging failed (non-fatal)")

    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--county", action="append", help="Limit to one or more counties (repeatable)")
    args = parser.parse_args()
    print(json.dumps(run_all(counties=args.county), indent=2))
