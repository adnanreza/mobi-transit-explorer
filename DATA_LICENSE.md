# Data License and Attributions

The [MIT License](LICENSE) in this repository applies to **source code only**.
Committed analysis outputs, reference snapshots, and derived datasets are
governed by their upstream publishers' licenses, listed below. Raw Mobi trip
files are never committed to this repository.

## Mobi system data (non-commercial analysis only)

- **Files:** `src/data/generated/` (except `src/data/generated/geo/land.json`,
  `src/data/generated/weather.json`, `src/data/generated/airquality.json`, and
  `src/data/generated/crashcontext.json`, which also incorporate the upstream
  public datasets listed below) and `docs/data-quality-report.md`.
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
  last listed location, name, and capacity).
- **License:** [Open Database License 1.0 (ODbL-1.0)](https://spdx.org/licenses/ODbL-1.0.html),
  as offered by the feed publisher. Not MIT-licensed.

## City of Vancouver Open Data

- **Scope:** Shoreline geometry (`src/data/generated/geo/land.json`) and rapid
  transit station locations.
- **License:** Open Government Licence – Vancouver via
  [City of Vancouver Open Data](https://opendata.vancouver.ca).

## Environment and Climate Change Canada

- **Scope:** Daily ambient weather values used in weather analysis and
  ridership modeling (`src/data/generated/weather.json`,
  `src/data/generated/forecast.json`).
- **Source:** [Environment and Climate Change Canada](https://climate.weather.gc.ca).

## British Columbia Ministry of Environment (BC ENV)

- **Scope:** Hourly PM2.5 readings used in the smoke-day analysis
  (`src/data/generated/airquality.json`).
- **Source:** [BC ENV Air Data Archive](https://catalogue.data.gov.bc.ca/dataset/77eeadf4-0c19-48bf-a47a-fa9eef01f409).
- **License:** Contains information licensed under the Open Government Licence
  – British Columbia.

## Statistics Canada and TransLink (station catchment equity study)

- **Files:** `docs/data/census-extract-5915.csv`,
  `docs/data/equity-catchments.json`.
- **Statistics Canada:** Adapted from Statistics Canada, Census Profile, 2021
  Census of Population (98-401-X2021006) and 2021 Census geography products,
  under the [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/reference/licence).
  This does not constitute an endorsement by Statistics Canada of this product.
- **TransLink:** Station boardings from TransLink's Transit Service Performance
  Review. Contains information licensed under the
  [Open Government Licence – TransLink](https://www.translink.ca/open-government-licence-translink).
- **Station coordinates:** Vancouver Transit-Oriented Areas Regulation, BC Reg
  265/2023.

## ICBC cyclist crash context

- **File:** `src/data/generated/crashcontext.json`.
- **License:** [Open Data Licence for ICBC Information](https://www.icbc.com/policies/open-data-licence),
  which requires both of the following statements, reproduced verbatim:

> Contains information licensed under ICBC’s Open Data Licence.

> All analysis, inferences, opinions, and conclusions drawn in this analysis are those of the authors, and do not reflect the opinions, position or policies of ICBC.

## Basemap

- Basemap tiles rendered in the interactive map are ©
  [OpenFreeMap](https://openfreemap.org) / OpenStreetMap contributors.

## Disclaimer

This is an independent, non-commercial project. It is not affiliated with,
endorsed by, or approved by Mobi by Rogers, Vancouver Bike Share Inc., or the
City of Vancouver. "Mobi" and "Mobi by Rogers" are trademarks of Vancouver Bike
Share Inc., used here descriptively to identify the public dataset being
analyzed.
