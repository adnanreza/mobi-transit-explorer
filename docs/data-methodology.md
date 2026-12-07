# Data Methodology

The app uses every trip file Mobi by Rogers has published — one 2017 workbook plus monthly files from January 2018 onward (107 files and 9.63M raw rows through October 2026; the data-quality report has the current counts) — together with Mobi's GBFS station feed, City of Vancouver Open Data (rapid-transit stations, shoreline), Environment Canada daily weather, BC ENV hourly PM2.5 readings, ICBC cyclist crash records, and Statistics Canada / TransLink reference data for the equity study.

The authoritative, always-current description lives in two generated places:

- **The methodology section of the app** (`src/components/Methodology.tsx`) — sources, pipeline stages, drift handling, score definitions, limitations, with figures surfaced from `src/data/generated/meta.json`.
- **[`docs/data-quality-report.md`](data-quality-report.md)** — the full generated accounting: per-stage row funnel, drop reasons, quality-flag counts, membership mapping, trips per month.

## Pipeline summary

`pipeline/` (Python 3.11 + DuckDB; transforms in `pipeline/sql/`):

1. **acquire** — manifest-verified downloads (`download.py`), checksummed in `pipeline/manifest.json`; inventory checks (`inventory.py`).
2. **extract** — every file lands as VARCHAR with headers unified by `pipeline/mappings/column_eras.json`; unknown headers abort the run.
3. **clean** — typing, five timestamp formats, hard drops (blank stations, unparseable timestamps, exact duplicates from cross-file spillover).
4. **conform** — station IDs from name prefixes, canonical departure month, quality flags (flag, don't delete).
5. **model** — Kimball star schema: `fact_trips`, `dim_station` (each station's last listed location in Mobi's GBFS feed, from the committed record `pipeline/mappings/station_locations.csv` + haversine distance to rapid transit), `dim_date`, `dim_membership` (all observed raw labels explicitly mapped; 96 as of October 2026, exact counts in the quality report).
6. **publish** — `publish.py` and `geo_publish.py` emit ~88 KB (gzip) of typed JSON to `src/data/generated/`, enforced by a size budget; no per-trip data ships to the browser.

Raw data and the warehouse are never committed; the manifest and aggregates are. Commands: see `pipeline/README.md`.
