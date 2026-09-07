# Bot That Property

Scraper + title-verification + dashboard for the Clear Title Recovery Program's
23-county Oklahoma border/metro expansion. Built per `setup.md` (the original
spec). This directory is self-contained and does not import anything from the
sibling Super MacD codebase in this repo.

## What's actually done vs. still open

This code was built and smoke-tested (scraper -> verifier -> tracker writer ->
dashboard all run cleanly end to end) from a sandboxed dev session with **no
network egress to oktaxrolls.com or any county assessor site** -- that domain
is blocked by this session's org egress policy, and blocked destinations are
not something to route around. That means:

- **Phase 1 recon (23 county resale-list pages) is NOT done.** `scraper/county_config.json`
  only has the four data points from manual research already in `setup.md`
  (Stephens, Garvin, Carter, Grady) -- everything else, and even those four's
  actual page URLs and current list links, is `PENDING_RECON` / `null`.
- **Phase 3 recon (23 assessor sites) is NOT done.** `verify/assessor_config.json`
  is all `PENDING_RECON`.
- Every script (`county_scraper.py`, `title_checker.py`, `excel_writer.py`,
  the Flask app) handles that gracefully -- a county with no recon entry
  just reports `PENDING_RECON` and gets skipped, exactly as the original spec
  says it should ("a county with no entry is simply not scraped yet").

See `RECON_RUNBOOK.md` for exactly what to do to finish Phase 1/3 for real,
using a machine that actually has internet access (the droplet does).

## Layout

```
bot-that-property/
  scraper/county_scraper.py       # config-driven scraper, dispatches by source_format
  scraper/county_config.json      # per-county recon results -- fill in via RECON_RUNBOOK.md
  scraper/output/                 # scrape results land here, one <county>.json + _summary.json
  verify/title_checker.py         # ownership/title-change checker
  verify/assessor_config.json     # per-county assessor lookup config -- fill in via RECON_RUNBOOK.md
  tracker/build_tracker.py        # one-time: creates a fresh tracker xlsx (already run once)
  tracker/excel_writer.py         # appends scraped+verified leads into the tracker, never clobbers
  tracker/OK_Border_Counties_Lead_Tracker.xlsx
  dashboard/app.py                # Flask app, port 8093
  dashboard/ledger.py             # sqlite-backed log/history/mechanics store
  dashboard/scan_control.py       # manual scan start/stop, tracks a pidfile
  dashboard/templates/dashboard.html
  run_daily.sh                    # scraper -> verifier -> tracker writer, in order
  bot-that-property.service       # systemd unit for the dashboard
  requirements.txt
```

## Local dry run (already verified from this session)

```
pip install -r requirements.txt
python3 tracker/build_tracker.py     # only if OK_Border_Counties_Lead_Tracker.xlsx doesn't exist yet
python3 scraper/county_scraper.py
python3 verify/title_checker.py
python3 tracker/excel_writer.py
cd dashboard && python3 app.py       # http://localhost:8093
```

With the configs as shipped, every county reports `PENDING_RECON` (or the
manually-known statuses) and zero leads -- that's expected until Phase 1/3
recon is filled in.

## Deploying to the droplet (107.170.23.171)

This dev session only has git access to the `super-macd` GitHub repo -- it has
no SSH credentials for the droplet, so it cannot run the deployment itself.
Do this from a shell that does have access (yours, or a Claude Code session
run directly on/against the droplet):

```
ssh root@107.170.23.171
mkdir -p /root/bot-that-property
exit

# from a machine with a clone of this repo
scp -r bot-that-property/* root@107.170.23.171:/root/bot-that-property/

ssh root@107.170.23.171
cd /root/bot-that-property
pip install -r requirements.txt
python3 scraper/county_scraper.py     # first manual run
python3 verify/title_checker.py
python3 tracker/excel_writer.py
cp bot-that-property.service /etc/systemd/system/bot-that-property.service
systemctl daemon-reload && systemctl enable bot-that-property && systemctl start bot-that-property
```

Dashboard is then reachable at `http://107.170.23.171:8093/`. Port 8092
(Super MacD) is untouched.

Install the cron job **last**, only after a clean manual run of all three
scripts in sequence:

```
chmod +x run_daily.sh
crontab -e
# add:
0 6 * * * /root/bot-that-property/run_daily.sh
```

If a real `OK_Border_Counties_Lead_Tracker.xlsx` with Bizzy B's manually-confirmed
notes exists locally, copy that one up instead of using the freshly-generated
one in this repo -- `excel_writer.py` only appends and never touches existing
rows, but the base file it appends to should be the real one.
