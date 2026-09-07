# Recon Runbook (Phase 1 + Phase 3)

This is the part of the original spec that could not be done from this dev
session (no network egress to oktaxrolls.com or county assessor sites). Run
this from the droplet, or any machine/session with real internet access --
ideally a Claude Code session with browser/HTTP access run directly against
the droplet, so it can also write the config files and commit them.

**The rule that matters most:** never hardcode a PDF filename or link found
via a search engine. oktaxrolls.com renames/moves files between resale
cycles, and search-indexed links (e.g. `2024_RESALE_LIST_.pdf`) 404 on the
live site. Always navigate to the live county page and read off whatever
link is *currently* there.

## Phase 1 -- per-county resale list (scraper/county_config.json)

For each of the 23 counties:

1. Go to that county's page on oktaxrolls.com directly (not via search).
2. Determine which list type is showing, per this table:

   | List type | Usable? |
   |---|---|
   | Resale List / "List of Property Held for Resale" | **Yes -- the only target** |
   | County Owned List | No -- defendant would be the county |
   | Excess Resale | No -- not a property list, no parcel data |

3. If it's a Resale List: note the exact current link, whether it's a PDF or
   an HTML table, and if a PDF, whether it's text (parseable with
   `pdfplumber`) or scanned/image-only (needs OCR -- flag it, don't skip
   silently).
4. Update that county's entry in `scraper/county_config.json`:
   ```json
   {
     "page_url": "<the real page URL>",
     "list_type_found": "resale_list",
     "usable": true,
     "source_format": "pdf" | "html_table",
     "source_link": "<the real, current link>",
     "notes": "<anything unusual>",
     "last_checked": "<today's date>"
   }
   ```
   For a county whose list is NOT a resale list, set `"list_type_found"` to
   `"county_owned"` or `"excess_resale"` and `"usable": false` -- the scraper
   already knows to report those as `WRONG_LIST_TYPE` and skip them.
5. Update the corresponding row in the Master Tracker tab of
   `OK_Border_Counties_Lead_Tracker.xlsx` (oktaxrolls Status / List Type Found /
   PDF Link/Source / Date Checked columns).
6. **Known starting points from manual research** (re-verify, don't just trust):
   - Stephens -- Resale List confirmed live.
   - Garvin -- County Owned Property list confirmed live; check whether a
     Resale List *also* exists on the same page.
   - Carter -- Excess Resale only. Skip.
   - Grady -- page exists, list type unconfirmed.
7. Once you've seen a real PDF for a county, its column order almost
   certainly needs recording in `scraper/county_scraper.py`'s
   `COLUMN_MAP_OVERRIDES` dict -- the default `FIELDS` order is a guess, not
   a confirmed layout for any county yet.

A county with no entry, or `"list_type_found": "PENDING_RECON"`, is simply
not scraped yet -- that's the expected default state, not a bug.

## Phase 3 -- per-county assessor lookup (verify/assessor_config.json)

For each county with a usable resale list:

1. Find that county's assessor site and its parcel/tax-ID search page.
2. Determine whether lookup by parcel/tax ID is possible at all, and how:
   a GET query string, a POST form, or a JSON API.
3. Update that county's entry in `verify/assessor_config.json` with the real
   `assessor_url`, a `lookup_type` (e.g. `"query_get"`), and whatever extra
   fields `title_checker.py`'s `_lookup_assessor()` needs for that pattern
   (e.g. `parcel_param`, and how to parse the owner name out of the
   response -- add a `_parse_owner` implementation per county as you go).
4. If a county's assessor site has no online lookup at all, record that
   explicitly (`"lookup_type": "no_online_lookup"`) rather than leaving it
   `PENDING_RECON` forever -- those leads should stay `UNVERIFIED` for
   manual checking, which `title_checker.py` already does for any county
   without a recognized `lookup_type`.

## Flag back to Bizzy B, don't guess silently, whenever:

- A county's page structure doesn't match either parser
  (`_parse_pdf_resale_list` / `_parse_html_resale_list`) in `county_scraper.py`.
- An assessor site has no online lookup at all.
- A resale-list PDF turns out to be scanned/image-based rather than text
  (would need OCR -- not currently implemented).
