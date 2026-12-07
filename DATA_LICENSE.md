# Data License and Attributions

The [MIT License](LICENSE) in this repository applies to **source code only**.
Committed analysis outputs, reference snapshots, derived datasets, fonts, and
map renders are governed by their upstream publishers' licenses, listed below.
Raw Mobi trip files are never committed to this repository.

## Mobi system data (non-commercial analysis only)

- **Files:** `docs/data-quality-report.md` and the Mobi-derived JSON aggregates
  under `src/data/generated/` (`meta.json`, `monthly.json`, `seasonality.json`,
  `hourly.json`, `flows.json`, plus the Mobi ridership components of the hybrid
  files `yearly.json`, `stations.json`, `opportunities.json`, `ebike.json`,
  `weather.json`, `forecast.json`, `airquality.json`, and `crashcontext.json`).
  Note: `src/data/generated/geo/land.json` contains no Mobi data and is solely
  City of Vancouver Open Data (below).
- **License:** [Mobi Data License Agreement](https://www.mobibikes.ca/en/system-data)
  (Vancouver Bike Share Inc.).
- **Scope:** Published here solely as source material for this independent,
  non-commercial analysis. These outputs may not be redistributed for
  commercial purposes or treated as MIT-licensed.
- **Acquisition:** `pipeline/download.py` mirrors the same publicly linked trip
  files that appear on VBS's system-data page. Manually downloading files into
  `data-raw/` is an equally supported path; `pipeline/manifest.json` verifies
  checksums either way. Questions about the agreement go to info@mobibikes.ca.

## Mobi GBFS station feed (ODbL 1.0)

- **Files:** `docs/data/equity-dock-snapshot.json` (unmodified copy of Mobi's
  GBFS 2.2 `station_information` feed) and
  `pipeline/mappings/station_locations.csv` (derived record of each station's
  last listed location, name, and capacity). Station coordinates and dock
  capacities from this feed are also incorporated into
  `src/data/generated/stations.json`, `src/data/generated/opportunities.json`,
  `src/data/generated/ebike.json` (detour distances), and
  `docs/data/equity-catchments.json` (nearest-dock distances).
- **License:** [Open Database License 1.0 (ODbL-1.0)](https://spdx.org/licenses/ODbL-1.0.html),
  as offered by the feed publisher. Not MIT-licensed.

## City of Vancouver Open Data

- **Files:** `src/data/generated/geo/land.json` (simplified `shoreline-2002`
  geometry, City of Vancouver data only) and rapid-transit station locations
  incorporated into `src/data/generated/stations.json` and
  `src/data/generated/opportunities.json`.
- **License:** Open Government Licence – Vancouver via
  [City of Vancouver Open Data](https://opendata.vancouver.ca).

## Environment and Climate Change Canada

- **Scope:** Daily ambient weather values incorporated into
  `src/data/generated/weather.json`, `src/data/generated/forecast.json`,
  `src/data/generated/yearly.json` (`avgTempC`), and
  `src/data/generated/ebike.json` (`shareByTempBand`).
- **Source:** [Environment and Climate Change Canada](https://climate.weather.gc.ca).
- **License:** Open Government Licence – Canada.

## British Columbia Ministry of Environment (BC ENV)

- **Files:** Hourly PM2.5 readings incorporated into
  `src/data/generated/airquality.json`, and header/listing test fixtures under
  `pipeline/tests/fixtures/bc_env/`.
- **Source:** [BC ENV Air Data Archive](https://catalogue.data.gov.bc.ca/dataset/77eeadf4-0c19-48bf-a47a-fa9eef01f409).
- **License:** Contains information licensed under the Open Government Licence
  – British Columbia.

## Statistics Canada, TransLink, and BC Transit-Oriented Areas (equity study)

- **Files:** `docs/data/census-extract-5915.csv`,
  `docs/data/equity-catchments.json` (which also incorporates Mobi GBFS
  nearest-dock distances under ODbL 1.0 above).
- **Statistics Canada:** Adapted from Statistics Canada, Census Profile, 2021
  Census of Population (98-401-X2021006) and 2021 Census geography products,
  under the [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/reference/licence).
  This does not constitute an endorsement by Statistics Canada of this product.
- **TransLink:** Station boardings from TransLink's Transit Service Performance
  Review. Contains information licensed under the
  [Open Government Licence – TransLink](https://www.translink.ca/open-government-licence-translink).
- **Station coordinates:** Vancouver Transit-Oriented Areas Regulation, BC Reg
  265/2023, © King's Printer, Victoria, British Columbia
  ([BC Laws Licence](https://www.bclaws.gov.bc.ca/standards/Licence.html)).

## ICBC cyclist crash context

- **File:** `src/data/generated/crashcontext.json`.
- **License:** [Open Data Licence for ICBC Information](https://www.icbc.com/policies/open-data-licence),
  which requires both of the following statements, reproduced verbatim:

> Contains information licensed under ICBC’s Open Data Licence.

> All analysis, inferences, opinions, and conclusions drawn in this analysis are those of the authors, and do not reflect the opinions, position or policies of ICBC.

## Basemap

- Basemap tiles rendered in the interactive map and in the committed map
  screenshots (`docs/images/map-explorer-dark.png`,
  `docs/images/map-explorer-light.png`) are ©
  [OpenFreeMap](https://openfreemap.org) / © OpenMapTiles / OpenStreetMap
  contributors.

## Fonts

- **Files:** `src/assets/fonts/inter-tight-names-wght-normal.woff2` (subset of
  Inter Tight for Squamish-language station glyphs; see
  `src/assets/fonts/README.md`).
- **License:** SIL Open Font License Version 1.1 (full text in
  `src/assets/fonts/OFL.txt`). Not MIT-licensed.

## Disclaimer

This is an independent, non-commercial project. It is not affiliated with,
endorsed by, or approved by Mobi by Rogers, Vancouver Bike Share Inc., or the
City of Vancouver. "Mobi" and "Mobi by Rogers" are trademarks of Vancouver Bike
Share Inc., used here descriptively to identify the public dataset being
analyzed.
