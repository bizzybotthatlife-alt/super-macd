#!/bin/bash
set -e
cd "$(dirname "$0")"
python3 scraper/county_scraper.py >> logs/scraper.log 2>&1
python3 verify/title_checker.py >> logs/verify.log 2>&1
python3 tracker/excel_writer.py >> logs/tracker.log 2>&1
