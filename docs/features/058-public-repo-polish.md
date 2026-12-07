# Spec 058 — Public repository presentation, license split, and doc sync

## Context

An audit of the public GitHub repository (`adnanreza/mobi-transit-explorer`) found clean git hygiene (no raw trip data, no warehouse, no local paths or secrets, largest blob in history 438 KB), alongside four presentation and maintenance gaps:

1. **Public presentation and social previews.** `README.md` had no screenshots of the app, `index.html` lacked `og:image` and `twitter:card` tags, and the GitHub repo still carried an early v1 description and an enabled empty Wiki tab.
2. **License detection and drift.** A custom 11-line data-licensing preamble at the top of `LICENSE` caused GitHub's Licensee parser to report the repository license as `Other` instead of `MIT`. Meanwhile, that preamble had drifted behind `README.md`: it omitted the ODbL 1.0 carve-outs for `docs/data/equity-dock-snapshot.json` and `pipeline/mappings/station_locations.csv`, the Statistics Canada and TransLink carve-outs under `docs/data/`, and the second verbatim ICBC disclaimer statement.
3. **Drifted documentation.** Several numbers and descriptions across `README.md`, `docs/product-spec.md`, `docs/roadmap-v2.md`, `docs/data-methodology.md`, and `pipeline/README.md` still reflected earlier data windows (e.g., 85 vs 96 raw membership labels, "a third of trips" vs 40.1% e-bike share in 2026, five vs eight story chapters, 262 vs 265 active stations, `airquality_fetch.py` and `icbc_fetch.py` omitted from the numbered command sequence in `pipeline/README.md`, `docs/roadmap-v2.md` stopping at spec 047 and naming a specific past job posting).
4. **DX and spec voice.** `package.json` did not declare the `Node 20.19+` engine requirement documented in `README.md`, `.gitignore` did not list `.wrangler/`, and historical specs (`026`–`056`) plus `docs/roadmap-v2.md` carried third-person `"the owner"` phrasing.

## Changes

1. **Screenshots and social preview.**
   - Added theme-adaptive screenshots to `docs/images/` (`overview-dark.png`, `overview-light.png`, `map-explorer-dark.png`, `map-explorer-light.png`), captured at 1280 px wide from the production build with OpenFreeMap basemap tiles loaded, and embedded via `<picture>` elements in `README.md` so GitHub serves dark screenshots in dark mode and light screenshots in light mode.
   - Added `public/og-image.png` (1200×630 dark hero card) and wired `og:image`, `og:image:width`, `og:image:height`, `og:image:alt`, and `twitter:*` tags in `index.html`.
   - Updated the GitHub repository description and disabled the empty Wiki tab via `gh repo edit` (uploading `public/og-image.png` as GitHub's custom social preview remains a one-click UI setting under Repo Settings).

2. **License split.**
   - Restored `LICENSE` to standard MIT License text so GitHub detects `MIT`.
   - Added `DATA_LICENSE.md` with the complete file-by-file data-license carve-outs and upstream attributions (Mobi Data License Agreement, ODbL 1.0 for GBFS snapshots and `station_locations.csv`, City of Vancouver OGL, Environment Canada, BC ENV OGL, Statistics Canada Open Licence, TransLink OGL, BC Reg 265/2023, both verbatim ICBC Open Data Licence notices, OpenFreeMap / OSM attribution, and non-affiliation disclaimer), linked from `README.md`.

3. **Doc sync and cleanup.**
   - Updated `README.md` (span, 8.76M countable trips, 40% e-bike share, ~88 KB gzipped aggregates, condensed recent monthly run log, `DATA_LICENSE.md` link, theme-adaptive screenshots).
   - Updated `docs/product-spec.md`, `docs/data-methodology.md`, `docs/roadmap-v2.md` (generalized audience line, added specs 048–058, aligned Cloudflare Pages direct-upload deploy note), and `pipeline/README.md` (added `airquality_fetch.py`, `icbc_fetch.py`, and optional equity commands to the numbered list).
   - Scrubbed third-person `"the owner"` phrasing across `docs/features/` and `docs/roadmap-v2.md` (leaving domain/technical uses intact).

4. **DX.**
   - Added `"engines": { "node": ">=20.19.0" }` to `package.json`.
   - Added `.wrangler/` to `.gitignore`.

## Verification

- Gates to run before review and again after any review fixes: `npm run typecheck`, `npm run test`, `npm run build`, `npm run test:e2e`, `.venv/bin/python -m pytest pipeline/tests`, and `make check-artifacts`.
- No pipeline SQL, Python, or generated data artifacts under `src/data/generated/` or `docs/data/` were modified.
