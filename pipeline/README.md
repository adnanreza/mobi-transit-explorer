# Data Pipeline

Offline tooling that acquires and (in later stages) processes the public Mobi
by Rogers trip archive. The shipped app never runs any of this: the pipeline
executes locally and publishes small static artifacts that are committed.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r pipeline/requirements.txt
```

## Commands (in order)

```bash
# 1. Refresh the source manifest from mobibikes.ca/en/system-data.
#    New months are added; changed Drive IDs are reported, not applied,
#    unless you pass --accept-changes.
.venv/bin/python pipeline/scrape_manifest.py

# 2. Download everything in the manifest (trips + GBFS + CoV geodata).
#    Idempotent: re-runs skip files whose checksums already match. A new
#    GBFS copy is merged into pipeline/mappings/station_locations.csv.
.venv/bin/python pipeline/download.py

# 3. Verify the archive and write data-raw/inventory.md.
#    Exits non-zero on gaps, small files, or checksum mismatches.
.venv/bin/python pipeline/inventory.py

# 4. Build the warehouse: extract -> clean -> conform -> model.
#    Stages are individually re-runnable via --stage.
.venv/bin/python pipeline/etl.py --stage all

# 5. Fetch Environment Canada daily weather, BC ENV hourly PM2.5, and ICBC
#    cyclist crashes (one at a time — see Monthly refresh). publish.py reads
#    all three, and train_model.py reads data-raw/weather/, so run these first.
.venv/bin/python pipeline/weather_fetch.py
.venv/bin/python pipeline/airquality_fetch.py
.venv/bin/python pipeline/icbc_fetch.py

# 6. Publish app artifacts: JSON aggregates + simplified land geometry.
.venv/bin/python pipeline/publish.py
.venv/bin/python pipeline/geo_publish.py

# 7. Regenerate the committed data-quality report from the warehouse. It
#    reads the publish views the warehouse currently holds, which publish.py
#    (re)creates from pipeline/sql/50_publish.sql, so run it after step 6.
.venv/bin/python pipeline/quality_report.py

# 8. Train the ridership model -> src/data/generated/forecast.json.
.venv/bin/python pipeline/train_model.py

# Optional (deliberate re-runs only, not part of monthly refreshes):
# .venv/bin/python pipeline/census_fetch.py
# .venv/bin/python pipeline/equity_catchments.py

# Tests (no network)
.venv/bin/python -m pytest pipeline/tests
```

## Warehouse

`data-warehouse/mobi.duckdb` (not committed) holds a Kimball-style star schema:
`fact_trips` (9.4M trips), `dim_station`, `dim_date`, `dim_membership`, plus
`station_locations` (the committed station record as loaded), `etl_metrics`
(per-stage row accounting) and the staging tables. Transform
logic lives in `pipeline/sql/` as plain SQL; `etl.py` only orchestrates.
Cleaning philosophy: flag suspect rows, drop only the unusable (blank
stations, unparseable timestamps, exact duplicates). The full accounting is
regenerated into `docs/data-quality-report.md`.

## What is committed vs. not

- **Committed:** `pipeline/manifest.json` (period -> Drive ID + SHA-256 + size;
  the reproducibility contract for the whole archive), and
  `pipeline/mappings/station_locations.csv` (where every station was last
  listed; see Monthly refresh). The warehouse reads station locations only
  from that record, never from the raw feed.
- **Not committed:** everything under `data-raw/` (~2 GB of raw trip files and
  reference snapshots). Anyone can rebuild it with the two commands above.

## Sources

- Trip files: https://www.mobibikes.ca/en/system-data (Mobi Data License
  Agreement applies — non-commercial analysis use; see the License section of
  the repo README). The downloader automates clicking the same public links
  the page provides; placing manually-downloaded files in `data-raw/trips/`
  named `<period>.<ext>` is an equally supported path, and the manifest
  verifies checksums either way. A re-download whose content differs from the
  manifest checksum fails unless `--accept-changes` is passed.
  One `ALL of 2017` file, then one file per month from
  January 2018. Formats drift across the years (XLSX, CSV, Google Sheets);
  the downloader detects real content by magic bytes, never by extension.
  Page quirks handled deliberately: the November 2021 label is misspelled
  "Novemeber 2021" (mapped explicitly in `common.py`), and an unlabeled link
  next to `ALL of 2017` is a duplicate 2017 export without the Account column
  (ignored; the scraper reports it as unrecognized on every run).
- Stations: Mobi GBFS 2.2 `station_information.json` (Fifteen platform),
  which its publisher offers under the Open Database License 1.0
  (ODbL-1.0). `download.py` keeps only the latest copy and merges it into
  `pipeline/mappings/station_locations.csv`, a database derived from the
  feed and offered under the same licence. The ETL reads that record. The
  equity study reads a frozen copy of the feed instead (see Monthly refresh).
- Geometry: City of Vancouver Open Data (`rapid-transit-stations`,
  `shoreline-2002`), Open Government Licence - Vancouver.

## Monthly refresh

When Mobi publishes a new month: rerun the commands above in order
(`scrape_manifest` → `download` → `inventory` → `etl` → `weather_fetch` →
`airquality_fetch` → `publish` → `geo_publish` → `quality_report` →
`train_model`), commit the regenerated artifacts, and push. Pushing does not
deploy: Cloudflare Pages is a direct upload here, so build and upload `dist/`
afterwards (the repo README's Deployment section has the details).

Run the fetchers one at a time. `download`, `weather_fetch`, `airquality_fetch`,
and `icbc_fetch` each load `manifest.json`, update their own entries, and
write the whole file back, so two running at once lose one side's checksums
(it happened on the July 2026 run; `inventory` does not checksum the weather
reference, so nothing caught it; `icbc_fetch` only updates annually when ICBC
refreshes its crash dataset). After a full run, `git diff pipeline/manifest.json`
should show the new month, new content for the current `ec_weather` year, the
`bc_env_airquality` changes listed under "Air quality" below,
`gbfs_station_information` when the
feed changed, and a new `fetched_at` with the same checksum on the City of
Vancouver entries and the earlier weather years. `equity_dock_snapshot` must
not appear in the diff. Verify that before committing. Unmapped
membership labels do not stop the pipeline — check the "Blank / Unknown"
row of the quality report against the previous month and add rows to
`mappings/membership_groups.csv` when it jumps.

The equity study (spec 048) reads a frozen dock list, not the live feed.
`download` rewrites `data-raw/gbfs/station_information.json` on every full run
(`--only` and `--skip-reference` leave it alone, which is why July 2026 kept
the earlier copy);
`equity_catchments.py` reads docks only from
`docs/data/equity-dock-snapshot.json`, a committed copy of the feed checked
against `reference.equity_dock_snapshot.derived_sha256` in the manifest, a key
no fetcher writes. A routine month therefore leaves
`docs/data/equity-catchments.json` alone. Re-dating the study is a deliberate
act: replace that file with a new copy of the feed, record its new sha256 (and
bytes, docks, `feed_last_updated`) under the same manifest key, rerun
`equity_catchments.py`, and move the `dockSnapshot` / `dockCount` pins in
`pipeline/tests/test_equity.py`. The manuscript cites the dock date and count,
so it changes too (spec 050). `dockSnapshot` is the UTC date of the feed's
`last_updated`; a copy taken on a Vancouver evening carries the next day's
date, and the artifact's `dockFeedLastUpdated` gives the full timestamp.

### Air quality (spec 056)

`airquality_fetch.py` keeps one file per year, `data-raw/airquality/pm25-{year}.csv`,
and one entry per year under `reference.bc_env_airquality.years`. An entry
records:

- `verified`, and for a verified year the modification time and size of the
  province's file (`upstream_modified`, `upstream_size`).
- `sources`: for each source, the runs of days it supplied at one station or
  both. A day appears under two sources when the two stations got it from
  different ones, as the newest day often does.
- `first_day` and `last_day` with a reading, `usable_days`, `sha256` and
  `fetched_at`.
- `partial`: days some source supplied without any source holding the whole
  day (all 24 hours, with or without readings), at one station or both.
  Normally just the newest day.
- `uncovered`: for a finished year, the days not held at one station or
  both. A day is held when a source has all 24 of its hours, or when the
  file has the 18 readings that make it usable. A year is finished once the
  year-to-date file has moved past it, not when the calendar does. Empty
  normally; the methodology page names any it lists.
- `last_change`: the summary of the last time the year's file changed (see
  below), and `refused` when this run turned down a verified file.

The fetcher reads which years are verified from the province's archive. Only
years that have ended are checked, and only four-digit folder names count (a
folder ending in `_Unverified` does not). A year counts once
`AnnualSummary/{year}/PM25.csv` holds both stations from the January 1 01:00
row to the December 31 24:00 row. `verified_through` is the last year of the
unbroken run of verified years. Every other year comes from the year-to-date
file, which holds every day since the last verified year (it does not reset
on January 1), with the STATION_DATA files, the 30-day file and the year's
own kept file filling days it lacks. A kept day never loses readings to a
less complete source. How long the STATION_DATA files keep a year is not
known, so each run records their first and last hour under `station_data`.

A failed listing or download changes nothing. New files are written beside
the old ones, moved into place together, and then the manifest is replaced in
one step.

After a routine run, the `bc_env_airquality` part of the manifest diff should
show new modification times, sizes and first and last hours under
`year_to_date`, `station_data` and `air_quality`, and, for each unverified year
the year-to-date file holds, a new `sha256`, `usable_days`, `last_day`,
`fetched_at`, `partial`, `last_change` and last `sources` day. Between January
and the summer there are two unverified years. Verified years and
`verified_through` do not move. Read `last_change` for each year that moved:
it lists the days that stopped or started being usable, the days whose smoke
flag moved, and how many day-and-station means changed, with the largest.
In a routine month nothing should stop being usable and no smoke flag should
move; if one does, say so in the month's spec.

When the fetcher prints one of these, act on it before committing:

- *"{year} verified file adopted"*: the province published a year's verified
  file. The year's kept file is rewritten from it, `verified` turns true,
  `verified_through` moves up, and `last_change` records what changed.
  Copy the printed summary into the month's spec, check it against the
  airquality.json diff (`verifiedThrough` moves; smoke counts may move too),
  and say in the spec which smoke days changed.
- *"{year} verified file revised"*: the province rewrote a file it had
  already published. Same record, same review. A moved smoke figure is
  expected here; explain it in the spec, do not revert it.
- *"{year}: NOT ADOPTED"*: a new or revised verified file would leave the
  year with fewer than 90% of the usable days of the copy it replaces. The
  kept copy stays and the entry records `refused`. Open the province's file
  and find out why. If it is right, run again with `--force` to adopt it.
- *"not adopted, ... fails the coverage check"*: usually an upload in
  progress. Nothing changes for that year; run again later. If it persists,
  open the file and see which station stops short.
- *"{year} HAS DROPPED OUT OF THE YEAR-TO-DATE FILE"*: the province removed a
  year before publishing its verified file. The kept file stays as it is;
  later days come from STATION_DATA or the 30-day file only where they still
  hold them. Once the feed has moved past the year, the days no source holds
  go into `uncovered` and the methodology page names them. The refresh still
  publishes. Check that `uncovered` matches the printed warning, and keep a
  copy of that year's kept file: it may be the only one.
- *"never demoted"*: the archive no longer lists a verified year's file. The
  kept file stays; find out what the province changed before doing anything.

The run stops, changing nothing, when an unverified year's kept file does not
match its manifest checksum, or a `pm25-*.csv` on disk has no manifest entry.
Do not try to make it pass by rerunning or editing the checksum: the file may
be the only copy of days the archive has dropped. Restore the file from a
backup, or restore its manifest entry with `git checkout` of the commit that
wrote it, or delete the file to rebuild that year from the archive alone. The
run also stops when the year-to-date file has no rows for one of the two
stations, which usually means the province renamed it.

`publish.py` fails if a kept file does not match its checksum, if two kept
files share a day and station, if a file holds another year's rows, or if a
day has more than 24 hours at a station. `--migrate-only` was the one-time
split of the old `pm25-ytd.csv` and does nothing now.

### The station location record (spec 054)

Mobi's feed lists only the stations it runs today. When Mobi takes a station
off the list, for a season or for good, its location goes with it, and
`download` keeps only the latest copy. So the pipeline keeps
`pipeline/mappings/station_locations.csv`: one row per station any copy has
listed, with its latest listed location, sorted by `station_id`. Rows are
never deleted; git holds the history. Columns: `station_id`, `feed_name`,
`lat`, `lon`, `capacity`, `is_valet`, `is_virtual`, `first_listed` (the
earliest copy known to list it, not its opening day), `last_listed`,
`missing_since` (the first copy that did not list it; empty while listed) and
`source` (`gbfs`, or `git:<sha>` for a location recovered from a commit).
Timestamps are UTC. A merge writes the feed's own `last_updated`. The two
July 2026 copies that seeded the record were not kept, so their times are the
manifest's `fetched_at` for those copies instead: `first_listed` on 263 rows,
`last_listed` on the three recovered rows, and `missing_since` on 0170. The
ETL reads this record and never the raw feed, and a station stays on the map
while its last counted departure is inside the trailing 12 months, listed or
not.

`download` merges each new copy right after fetching it, in
`download_reference`, so `--only` and `--skip-reference` leave the feed and
the record alone together. The merge refuses a copy that is empty, lists
under 80% of the stations listed now (a truncated download), is older than
the newest copy already merged, has a `last_updated` that is not a time in
seconds or is more than a day ahead of now, has a station whose ID is not
four digits, whose coordinates are not finite numbers inside the service
area (latitude 49.14 to 49.38, longitude -123.32 to -122.96) or whose
capacity is not a whole number, or (when run on its own) does not match the
manifest's checksum. A refused copy changes nothing: the feed, its manifest
entry and the record keep their previous state, and the run reports a
failure naming the station or the stamp. If Mobi really has shrunk the list
by a fifth, rerun with `download.py --accept-shrink`. The record is written
before the new copy replaces the old one, and the manifest is saved as soon
as the GBFS step succeeds. So a record that cannot be written leaves the
feed, the record and the manifest all on the old copy, and an interrupt
later in the run leaves all three on the new one. Only an interrupt in the
moment between writing the record and moving the file into place can still
split them; rerunning `download.py` puts them back in step. To merge the copy already on
disk, run `.venv/bin/python pipeline/station_locations.py` (`--check` only
reports). `make check-artifacts` fails if that merge would change the record,
if any `dim_station` location differs from it, or if any SQL or script other
than `station_locations.py` and `download.py` reads the raw feed.

A fresh clone has no `data-raw/gbfs/station_information.json`, so `make
check-artifacts` cannot pass until `download.py` has run. That run fetches
today's copy and merges it into the record, so expect a diff in
`station_locations.csv` and review it as below before rebuilding.

After a full run, `git diff pipeline/mappings/station_locations.csv` should
show `last_listed` moving to the new copy's time on every listed row, and
nothing else unless Mobi changed something. The merge prints each change for
the review: stations new to the record, back on the list, or dropped off it,
moves over 50 m, and capacity changes. Check each one. A dropped station gets
`missing_since` and keeps its location; a returning one has `missing_since`
cleared and keeps its `first_listed`.

To add a location by hand (a station whose location is known from another
source but no copy in the record lists it), add a row in `station_id` order
with the coordinates exactly as the source gives them, `last_listed` set to
when that source last showed the station there, `missing_since` set to the
first copy known not to list it (or to the newest copy's time if that is the
best known), and `source` set to `git:<sha>`, the commit whose artifact holds
the location (a test refuses any other form, so a row cannot carry a location
without naming where it came from). Spec 054 recovered three stations this way from git
history of `src/data/generated/stations.json`, which copied the feed's
coordinates unrounded. Never estimate a location. Then run
`station_locations.py --check` (it must report no change), `etl.py --stage
conform` and `--stage model`, and the publish steps.
