# Mobi Transit Explorer

**Live: [mobi-transit-explorer.adnanreza.com](https://mobi-transit-explorer.adnanreza.com)**

Nine and a half years of Vancouver bike share (2017–2026), 8.76 million countable Mobi trips, cleaned, modeled, and told as an interactive data story.

I've lived in Vancouver since 2015 and have never owned a car here. Mobi, walking, and TransLink are how I actually move through this city, zero regrets. This project turns every monthly trip file Mobi has published (2017 to date) into a case study of both the network and the craft of handling messy public data. Built by [Adnan Reza](https://adnanreza.com) ([LinkedIn](https://www.linkedin.com/in/adnanreza/)).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/overview-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/overview-light.png">
  <img alt="Mobi Transit Explorer overview showing 8.76M countable trips, 26.3M km ridden, 265 active stations, 40% e-bike share, hourly departure curves, and busiest stations" src="docs/images/overview-dark.png">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/map-explorer-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/map-explorer-light.png">
  <img alt="Interactive MapLibre map of Vancouver Mobi stations coloured by transit connector score, with Olympic Village Station selected and top destinations linked" src="docs/images/map-explorer-dark.png">
</picture>

## What it shows

- **Nine and a half years of change**: growth from 547k annual trips to a 1.23M peak in 2023 (1.1M in 2025), the seasonal wave, the 2020 dip and recovery, e-bikes reaching 40% of trips by 2026, wildfire-smoke drops, membership shifts, leisure vs utility riding, and an out-of-sample weather ridership model.
- **A zoomable map of the real network**: 265 stations with trips in the last 12 months on a MapLibre basemap, each where Mobi's station feed lists it. The 3 that Mobi has since dropped from the feed are open circles where Mobi last listed them. Dots are sized by any year's volume (2017 shows the original downtown-only network), scored by transit connection, with shareable URL state.
- **Operational findings that cite their evidence**: dock-capacity pressure, e-bike gaps, and underperforming transit connectors, each derived from an explicit rule.

## How it's built

**Two halves, deliberately separated:**

```
 Mobi trip files (monthly, 2017→today)  Mobi GBFS · CoV Open Data
        │                                      │
        ▼                                      ▼
 ┌─────────────────────────────────────────────────────┐
 │ pipeline/  (Python + DuckDB, runs locally)          │
 │ acquire → extract → clean → conform → model → publish│
 │ star schema: fact_trips + dim_station/date/membership│
 └──────────────────────┬──────────────────────────────┘
                        ▼  ~85 KB gzipped JSON (committed)
 ┌─────────────────────────────────────────────────────┐
 │ src/  (React + TypeScript + Vite, fully static)     │
 │ story charts · MapLibre map · explorer · methodology │
 └─────────────────────────────────────────────────────┘
```

- **Pipeline:** Python 3.11 + DuckDB. Transforms are plain SQL (`pipeline/sql/`). Over 9.6M raw rows in, 9.4M trips kept. Every drop and flag is accounted for, with exact current counts in the generated [data-quality report](docs/data-quality-report.md).
- **App:** React 19, TypeScript, Vite, Tailwind, hand-built SVG charts, MapLibre GL (downloaded and started only when the reader nears the map). No backend, no API keys, no env vars. The host serves static files. The first screen waits on about 97 KB of gzipped JavaScript; the per-station data (about 40 KB) and hourly flow data (about 39 KB) follow in their own files ([spec 051](docs/features/051-lighter-site.md), [spec 059](docs/features/059-entry-bundle-and-caching.md)).
- **The hard part, on purpose:** nine and a half years of format drift: 31 column layouts, five timestamp formats, three file containers, and broken Unicode in a Squamish-language station name, each handled by an explicit, tested rule. The trip files' bike-sensor temperature is unreliable (0° sentinels, impossible highs), so weather uses Environment Canada ambient data instead. Unknown drift stops the pipeline; nothing is guessed silently.

## Reproduce it

```bash
# App only (uses committed aggregates)
npm install && npm run dev

# Full pipeline (~1 GB of public trip files). First obtain the files into
# data-raw/, either by:
#   * manually downloading the monthly files from mobibikes.ca/en/system-data
#     (the committed checksum manifest verifies them), or
#   * running pipeline/download.py, an optional convenience that fetches those
#     same public links for you.
python3 -m venv .venv && .venv/bin/pip install -r pipeline/requirements.txt
.venv/bin/python pipeline/download.py        # optional; manual download works equally
.venv/bin/python pipeline/etl.py --stage all # DuckDB star schema
.venv/bin/python pipeline/weather_fetch.py   # Environment Canada daily weather (publish needs it)
.venv/bin/python pipeline/airquality_fetch.py # BC ENV hourly PM2.5 for the smoke chapter
.venv/bin/python pipeline/icbc_fetch.py      # ICBC cyclist crashes for station crash context
.venv/bin/python pipeline/publish.py         # JSON aggregates -> src/data/generated/
.venv/bin/python pipeline/geo_publish.py     # simplified shoreline geometry
.venv/bin/python pipeline/quality_report.py  # regenerate docs/data-quality-report.md
.venv/bin/python pipeline/train_model.py     # ridership model -> forecast.json
```

Committed: the source manifest (with a checksum for every monthly file) and the small generated aggregates. Never committed: raw trip data or the warehouse.

## When a new month lands

Absorbing a new Mobi release is a run, not a rebuild:

1. `scrape_manifest.py` spots the new Drive file on Mobi's page and adds its period to the checksum manifest.
2. `download.py` fetches it and pins sha256 + size, and merges the new copy of Mobi's station feed into `pipeline/mappings/station_locations.csv`, the committed record of where every station was last listed; `inventory.py` audits the whole archive for gaps and mismatches.
3. `etl.py --stage all` rebuilds the warehouse. If the file's header doesn't match a known layout, the pipeline **stops loudly** (`UnknownColumns`) until the drift is mapped in `pipeline/mappings/column_eras.json`. Nothing is guessed.
4. `publish.py` + `train_model.py` + `quality_report.py` regenerate every artifact, and `make check-artifacts` byte-compares the committed output against a fresh run before anything ships.
5. The site's window copy ("as of …", year ranges, the span phrases, the footer freshness line) derives from `meta.sourceWindow`, so prose updates itself.
6. This README does not: sweep it for counts that mirror the artifacts (active stations, file counts, trip totals) and update them by hand. `grep -nE '[0-9]{3}' README.md` against `src/data/generated/meta.json` is the whole job. Refresh `docs/images/*.png` and `public/og-image.png` periodically when headline totals move noticeably.

**Case study, June 2026, the first live month** ([spec 039](docs/features/039-june-2026-data.md)): auto-detected from Mobi's page, zero header drift, one brand-new station (Callister Park – Fan Fest, opened for FIFA) that exercised a new-station edge case the data-contract tests caught, and one latent pipeline bug fixed. Drive link to production in a single run.

Subsequent monthly runs caught and hardened three more real-world drift classes: a silent PM2.5 source-year rollover and seven unmapped FIFA-season passes ([spec 049](docs/features/049-july-2026-data.md)), a frozen dock snapshot to keep the equity study from re-dating on monthly GBFS refreshes ([spec 050](docs/features/050-aug-oct-2026-data.md)), and a committed `station_locations.csv` history so seasonal or dropped stations stay on the map until 12 months past their last trip ([spec 054](docs/features/054-station-locations.md)).

## Tests

```bash
npm run test        # Vitest: components + data contracts
npm run typecheck
npm run build
npm run test:e2e    # Playwright vs the built bundle: theme-flip race, section anchors, charts drawn at load, map held back
.venv/bin/python -m pytest pipeline/tests   # pipeline: era mapping, flags, dedupe
```

## Data notes (the honest part)

- Timestamps are hour-rounded at source for rider privacy; April 2019 alone has minutes.
- Monthly files repeat neighbouring months' trips. These are deduplicated; a trip's month is its departure month.
- The trip files' temperature is a bike-mounted sensor (0° sentinels, values Vancouver has never reached); weather analysis uses Environment Canada ambient data instead.
- A station Mobi drops from its station feed stays on the map, at its last listed location, until the data runs 12 months past its last counted trip. Stations that left the feed before this project began keeping it have no location; their trips count in totals only. Stations with recent trips and no known location (event valets, Mobi's workshop, a removed dock) stay off the map; none is placed by estimate. The [data-quality report](docs/data-quality-report.md) names them.
- ICBC crash context covers a rolling five-year window of crashes reported to an insurer, for all cyclists rather than Mobi riders, so it is a floor on car-bike conflict near a dock and never a Mobi crash rate.
- Full accounting: [docs/data-quality-report.md](docs/data-quality-report.md).

## Feature lifecycle

Every feature follows `LOAD → START → TEST → REVIEW → COMPLETE` on its own branch (`docs/feature-lifecycle.md`), specced in `docs/features/`. The v2 roadmap is `docs/roadmap-v2.md`.

## Stack

React · TypeScript · Vite · Tailwind CSS · shadcn/ui patterns · SVG charts · MapLibre GL · Python · DuckDB · pytest · Vitest · Playwright

## Deployment

Cloudflare Pages serving `dist/` at [mobi-transit-explorer.adnanreza.com](https://mobi-transit-explorer.adnanreza.com). Build: `npm run build`, output `dist`, Node 20.19+. No server-side runtime; the build emits `dist/_headers` with exact-path cache rules for Cloudflare Pages.

## License and credits

**Code** is MIT-licensed (see [LICENSE](LICENSE)). **The MIT license does not extend to data** (see [DATA_LICENSE.md](DATA_LICENSE.md) for the complete file-by-file breakdown). In summary: the generated files under `src/data/generated/` and `docs/data-quality-report.md` are analysis outputs derived from Vancouver Bike Share Inc. (Mobi) system data, published here solely as source material for this independent, non-commercial analysis under the [Mobi Data License Agreement](https://www.mobibikes.ca/en/system-data); they may not be redistributed for commercial purposes or treated as MIT-licensed. Raw trip data is never committed. The files under `docs/data/` are adapted from Statistics Canada and TransLink open data and carry those licences (below), not MIT, except `docs/data/equity-dock-snapshot.json`, an unmodified copy of Mobi's GBFS `station_information` feed, which its publisher offers under the [Open Database License 1.0](https://spdx.org/licenses/ODbL-1.0.html). `pipeline/mappings/station_locations.csv` is derived from the same feed (each station's last listed location, name and capacity) and is offered under the same licence, not MIT.

On acquisition: `pipeline/download.py` mirrors the same publicly linked trip files that appear on VBS's system-data page: the same files a person clicks to download manually. Manually downloading files into `data-raw/` is an equally supported path (the checksum manifest verifies either). Questions about the agreement go to info@mobibikes.ca.

**Disclaimer:** This is an independent, non-commercial project. It is not affiliated with, endorsed by, or approved by Mobi by Rogers, Vancouver Bike Share Inc., or the City of Vancouver. "Mobi" and "Mobi by Rogers" are trademarks of Vancouver Bike Share Inc., used here descriptively to identify the public dataset being analyzed.

Geometry and transit locations from [City of Vancouver Open Data](https://opendata.vancouver.ca) (Open Government Licence – Vancouver). Weather based on [Environment and Climate Change Canada](https://climate.weather.gc.ca) data.

Air quality from the [BC ENV Air Data Archive](https://catalogue.data.gov.bc.ca/dataset/77eeadf4-0c19-48bf-a47a-fa9eef01f409). Contains information licensed under the Open Government Licence – British Columbia.

Station catchment demographics adapted from Statistics Canada, Census Profile, 2021 Census of Population (98-401-X2021006) and 2021 Census geography products, under the [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/reference/licence). This does not constitute an endorsement by Statistics Canada of this product. Station boardings from TransLink's Transit Service Performance Review: contains information licensed under the [Open Government Licence – TransLink](https://www.translink.ca/open-government-licence-translink). Station coordinates from the Vancouver Transit-Oriented Areas Regulation, BC Reg 265/2023.

Crash context is derived from ICBC data under the [Open Data Licence for ICBC Information](https://www.icbc.com/policies/open-data-licence), which requires both of the following, reproduced verbatim:

> Contains information licensed under ICBC’s Open Data Licence.

> All analysis, inferences, opinions, and conclusions drawn in this analysis are those of the authors, and do not reflect the opinions, position or policies of ICBC.

Basemap © [OpenFreeMap](https://openfreemap.org) / OpenStreetMap contributors.
