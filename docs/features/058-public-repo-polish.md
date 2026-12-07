# Spec 058 — Public repository presentation, license split, and doc sync

## Context

An audit of the public GitHub repository (`adnanreza/mobi-transit-explorer`) found clean git hygiene (no raw trip data, no warehouse, no local paths or secrets, largest blob in history 438 KB), alongside four presentation and maintenance gaps:

1. **Public presentation and social previews.** `README.md` had no screenshots of the app, `index.html` lacked `og:image` and `twitter:card` tags, and the GitHub repo still carried an early v1 description and an enabled empty Wiki tab.
2. **License detection and drift.** A custom 11-line data-licensing preamble at the top of `LICENSE` caused GitHub's Licensee parser to report the repository license as `Other` instead of `MIT`. Meanwhile, that preamble had drifted behind `README.md`: it omitted the ODbL 1.0 carve-outs for `docs/data/equity-dock-snapshot.json` and `pipeline/mappings/station_locations.csv`, the Statistics Canada and TransLink carve-outs under `docs/data/`, and the second verbatim ICBC disclaimer statement.
3. **Drifted documentation.** Several numbers and descriptions across `README.md`, `docs/product-spec.md`, `docs/roadmap-v2.md`, `docs/data-methodology.md`, and `pipeline/README.md` still reflected earlier data windows (e.g., 85 vs 96 raw membership labels, "a third of trips" vs 40.1% e-bike share in 2026, five vs eight story chapters, 262 vs 265 active stations, `airquality_fetch.py` and `icbc_fetch.py` omitted from the numbered command sequence in `pipeline/README.md`, `docs/roadmap-v2.md` stopping at spec 047 and naming a specific past job posting).
4. **DX and spec voice.** `package.json` did not declare the Node version requirement documented in `README.md` (and required by Vite 8), `.gitignore` did not list `.wrangler/`, and historical specs (`026`–`056`) plus `docs/roadmap-v2.md` carried third-person `"the owner"` phrasing.

## Changes

1. **Screenshots and social preview.**
   - Added theme-adaptive screenshots to `docs/images/` (`overview-dark.png`, `overview-light.png`, `map-explorer-dark.png`, `map-explorer-light.png`), captured at 1280 px wide from the production build with OpenFreeMap basemap tiles loaded, and embedded via `<picture>` elements in `README.md` so GitHub serves dark screenshots in dark mode and light screenshots in light mode.
   - Added `public/og-image.png` (1200×630 dark hero card) and wired `og:image`, `og:image:type`, `og:image:width`, `og:image:height`, `og:image:alt`, `twitter:card`, `twitter:title`, `twitter:description`, `twitter:image`, and `twitter:image:alt` tags in `index.html`.
   - Updated the GitHub repository description and disabled the empty Wiki tab via `gh repo edit` (uploading `public/og-image.png` as GitHub's custom social preview remains a one-click UI setting under Repo Settings).

2. **License split.**
   - Restored `LICENSE` to verbatim standard MIT License text so GitHub detects `MIT`.
   - Added `DATA_LICENSE.md` with the complete file-by-file data-license carve-outs and upstream attributions (Mobi Data License Agreement, ODbL 1.0 for GBFS snapshots and derived coordinates/capacities, City of Vancouver OGL, Environment Canada OGL-Canada, BC ENV OGL-BC including test fixtures, Statistics Canada Open Licence, TransLink OGL, BC Reg 265/2023 King's Printer licence, both verbatim ICBC Open Data Licence notices, OpenFreeMap / © OpenMapTiles / OSM attribution, SIL OFL 1.1 for the bundled font subset, and non-affiliation disclaimer), linked from `README.md` and `docs/roadmap-v2.md`.

3. **Doc sync and cleanup.**
   - Updated `README.md` (span, 8.76M countable trips, 40% e-bike share, ~85 KB gzipped aggregates matching `publish.py`, condensed recent monthly run log, screenshot refresh note, `DATA_LICENSE.md` link, theme-adaptive screenshots).
   - Updated `docs/product-spec.md`, `docs/data-methodology.md`, `docs/roadmap-v2.md` (generalized audience line, added specs 048–058, aligned Cloudflare Pages direct-upload deploy note, linked `DATA_LICENSE.md`), and `pipeline/README.md` (added `airquality_fetch.py`, `icbc_fetch.py`, and optional equity commands to the numbered list, and included `icbc_fetch` in the one-at-a-time manifest warning).
   - Scrubbed third-person `"the owner"` phrasing across `docs/features/` and `docs/roadmap-v2.md` (leaving domain/technical uses intact).

4. **DX.**
   - Added `"engines": { "node": "^20.19.0 || >=22.12.0" }` to `package.json` to match Vite 8's exact requirement.
   - Added `.wrangler/` to `.gitignore`.

## Fixes from the pre-merge diff review

An independent adversarial review of `main..HEAD` returned `SHIP WITH FIXES` and caught three blocking items plus several polish issues, all fixed before merging:

- **Broken subject in `docs/features/037-skeleton-loaders-ios-charts.md:7-8`:** the scrub left `(2) On a slow connection needs skeleton loaders...`; fixed to `(2) On a slow connection, the app needs skeleton loaders...`, and tightened awkward participial phrasing in `docs/features/040-personal-requests-and-freshness.md:5`.
- **`DATA_LICENSE.md` file-by-file completeness:** separated `src/data/generated/geo/land.json` cleanly as City of Vancouver–only (no Mobi data); listed all hybrid `src/data/generated/` files accurately (`yearly.json`, `stations.json`, `opportunities.json`, `ebike.json`, `weather.json`, `forecast.json`, `airquality.json`, `crashcontext.json`); added the missing `SIL Open Font License 1.1` section for `src/assets/fonts/`; added `Open Government Licence – Canada` for ECCC and `© King's Printer, Victoria, British Columbia` for BC Reg 265/2023; cross-referenced `equity-catchments.json` under ODbL 1.0 and `pipeline/tests/fixtures/bc_env/` under BC ENV OGL-BC; and credited `© OpenMapTiles` alongside OpenFreeMap / OSM (including the committed map screenshots).
- **`package.json` `engines.node`:** tightened from `>=20.19.0` (which falsely admitted Node 21.x and 22.0–22.11) to `^20.19.0 || >=22.12.0` matching `vite@8.1.3`.
- **Doc alignment nits:** aligned gzipped aggregate size to `~85 KB` (matching `publish.py`'s `80.4 KB` + `forecast.json` + `land.json` = `85.3 KB`); fixed chapter order (`leisure vs utility` before `membership mix`), `"and a known location"`, and accent-colour copy in `docs/product-spec.md`; added `icbc_fetch` to the `pipeline/README.md` one-at-a-time warning; linked `DATA_LICENSE.md` from `docs/roadmap-v2.md`; added `og:image:type` and `twitter:image:alt` to `index.html`; and noted periodic screenshot refreshes in `README.md` step 6.

## Verification

- Gates rerun after review fixes: `npm run typecheck` clean; Vitest 183 passed across 29 files; `npm run build` green (`dist/og-image.png` and `dist/index.html` verified); Playwright E2E 25 passed; pytest 244 passed; `make check-artifacts` PASS (17 of 17 ok).
- No pipeline Python/SQL or generated data artifacts under `src/data/generated/` or `docs/data/` were modified.

## Lifecycle

Branch `chore/058-public-repo-polish` from `main` at `15e7626` → candidate screenshots captured and reviewed → license split, doc sync, spec scrub, and theme-adaptive screenshots + OG card applied → gates green → commit `938b837` → pre-merge adversarial diff review (`SHIP WITH FIXES`) → review fixes applied → gates rerun → commit → merge to `main` → push → GitHub repo description and wiki setting updated via `gh repo edit`.
