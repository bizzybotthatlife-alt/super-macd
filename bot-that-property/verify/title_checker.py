"""
Bot That Property -- ownership/title-change checker.

For each lead in scraper/output/<county>.json, look up current owner-of-record
at that county's assessor site and compare to the name on the resale list.

  Match       -> ownership unchanged   -> QUALIFIED, passes to pipeline.
  Mismatch    -> title already transferred -> DISQUALIFIED_TITLE_TRANSFERRED.
  No lookup available for that county yet  -> UNVERIFIED, held for manual check.
  Lookup call itself failed                -> LOOKUP_ERROR.
"""
import argparse
import datetime
import glob
import json
import logging
import os

import requests

LOG = logging.getLogger("verifier")

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
ASSESSOR_CONFIG_PATH = os.path.join(BASE_DIR, "verify", "assessor_config.json")
OUTPUT_DIR = os.path.join(BASE_DIR, "scraper", "output")
LOG_DIR = os.path.join(BASE_DIR, "logs")


def _setup_logging():
    os.makedirs(LOG_DIR, exist_ok=True)
    logging.basicConfig(
        filename=os.path.join(LOG_DIR, "verify.log"), level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )


def load_assessor_config():
    with open(ASSESSOR_CONFIG_PATH) as f:
        return json.load(f)


def check_county(county, leads, assessor_cfg):
    cfg = assessor_cfg.get(county)
    if not cfg or cfg.get("lookup_type") in (None, "PENDING_RECON"):
        for lead in leads:
            lead["title_status"] = "UNVERIFIED"
        return leads

    for lead in leads:
        parcel = lead.get("tax_id_parcel")
        if not parcel:
            lead["title_status"] = "UNVERIFIED"
            continue
        try:
            current_owner = _lookup_assessor(cfg, parcel)
            same = _names_match(current_owner, lead.get("owner_name", ""))
            lead["current_owner_on_record"] = current_owner
            lead["title_status"] = "QUALIFIED" if same else "DISQUALIFIED_TITLE_TRANSFERRED"
        except Exception as e:
            LOG.exception(f"{county} parcel {parcel}: lookup failed")
            lead["title_status"] = "LOOKUP_ERROR"
    return leads


def _lookup_assessor(cfg, parcel):
    """
    Dispatches on lookup_type discovered during Phase 3 recon (see
    RECON_RUNBOOK.md). Add a branch here once a county's real query
    pattern is known -- do not guess a pattern for a county recon hasn't
    confirmed.
    """
    lookup_type = cfg.get("lookup_type")
    if lookup_type == "query_get":
        resp = requests.get(cfg["assessor_url"], params={cfg["parcel_param"]: parcel}, timeout=20)
        resp.raise_for_status()
        return cfg.get("_parse_owner", lambda text: None)(resp.text)
    raise NotImplementedError(
        f"no lookup implementation for lookup_type={lookup_type!r} -- "
        f"finish Phase 3 recon for this county first"
    )


def _names_match(a, b):
    norm = lambda s: "".join(ch for ch in (s or "").upper() if ch.isalnum())
    return norm(a) == norm(b) and bool(norm(a))


def run_all(counties=None):
    _setup_logging()
    assessor_cfg = load_assessor_config()
    paths = glob.glob(f"{OUTPUT_DIR}/*.json")
    verified = 0
    for path in paths:
        if path.endswith("_summary.json"):
            continue
        with open(path) as f:
            data = json.load(f)
        if counties and data.get("county") not in counties:
            continue
        if data.get("status") != "OK" or not data.get("rows"):
            continue
        data["rows"] = check_county(data["county"], data["rows"], assessor_cfg)
        data["verified_at"] = datetime.datetime.utcnow().isoformat()
        with open(path, "w") as f:
            json.dump(data, f, indent=2)
        verified += 1
        LOG.info(f"{data['county']}: verified {len(data['rows'])} leads")

    try:
        import sys
        sys.path.append(os.path.join(BASE_DIR, "dashboard"))
        import ledger
        ledger.log(f"Title verification run complete: {verified} counties processed.")
    except Exception:
        LOG.exception("ledger logging failed (non-fatal)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--county", action="append", help="Limit to one or more counties (repeatable)")
    args = parser.parse_args()
    run_all(counties=args.county)
