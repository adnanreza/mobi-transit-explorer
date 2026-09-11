# Spec 049 — July 2026 data: a routine month

## Context

July 2026 trip data appeared on Mobi's system-data page. `scrape_manifest.py` found one new period, `2026-07` (Drive ID `18qIV_Zzb0hdf7dr3Zajwx6s8y5Brgpbq`), and the chain ran end to end with no code fix: download, inventory, ETL, weather and air-quality refresh, publish, model refit, freshness gate. The month added 137,708 trips (Apr 87k → May 112k → Jun 128k → Jul 138k), bringing the archive to 8,432,618 trips through 2026-07. Spec 039's derived window copy held: no frontend text changed.

The scraper printed the same warning as June, one unlabeled duplicate anchor for the 2017 workbook (`https://drive.google.com/file/d/135Jn8mMog5FccPf89KAtlu_vqpE2EHwX`). Harmless, still noted.

## Changes

**1. Data.** pipeline/manifest.json gains `2026-07`: CSV, 25,163,619 bytes (June was 23,310,309), sha256 `9e40da9b9416ff2307774be91f64e2ea9d8f1c4bc7b286c28cd006ea4cf068f4`. `inventory.py` audits 104 files, exit 0, no gaps. `etl.py --stage all`: 9,262,602 rows landed across 104 files, 31 header layouts (unchanged, so no `UnknownColumns`), 9,018,208 rows kept, 1,398,648 flagged, `fact_trips` 9,018,208, `dim_station` 315, `dim_membership` 92. `weather_fetch.py` brings 2026 to 253 usable days; `airquality_fetch.py` refreshes the year-to-date file to 241 usable days and leaves the annual files alone. `publish.py` writes 387.8 KB raw / 83.9 KB gzip against the 400 KB budget; `geo_publish` writes land.json with 334 points (7.5 KB). docs/data-quality-report.md regenerates. `make check-artifacts` passes; equity-catchments.json is byte-identical.

**2. Model refit.** forecast.json refits with the holdout extended to 2026-07-31 (563 test days): test MAE 572, R² 0.745, baseline MAE 896. June's fit was MAE 553, R² 0.753 on 532 days.

**3. Contract floor.** src/data/generated.test.ts moves `lastMonth >= "2026-06"` to `>= "2026-07"`. That is the only source change.

**4. Stations.** One new station ID appears in the trip rows: 0645 Pandora & Renfrew, first departure 2026-07-23, 13 departures in July. It is not in the GBFS feed yet, so `dim_station` carries it without coordinates (315 IDs, up from 314) and the published set stays at 261 active stations; stations.json has the same 261 IDs as before. Once GBFS lists it, the spec 039 partial-year fallback should carry it into the published set without a code change. `meta.totals`: 8,432,618 trips, 261 active stations, 10 years, e-bike share of the latest year 40.0%.

## Verification

- Pipeline: `scrape_manifest.py` 1 new period; `inventory.py` exit 0 (104 files, checksums verified, no gaps); `etl.py --stage all` clean, zero drift; `make check-artifacts` PASS.
- Artifacts: `meta.sourceWindow.lastMonth = "2026-07"`; monthly series continuous through 2026-07 with July on the seasonal ramp; publish payload 83.9 KB gzip (budget 400 KB); forecast holdout ends 2026-07-31.
- Frontend and tests: pytest 79 passed; Vitest 110 tests across 22 files; `tsc --noEmit` clean; production build green; Playwright theme-flip e2e 1/1; built meta reads `2026-07` / 8,432,618.
- README count sweep (step 6): raw/kept row counts updated to 9.2M / 9.0M; every other mirrored count (261 stations, 31 layouts, "nine and a half years") was already current.

## Lifecycle

Branch `data/2026-07` → pipeline run → verify → merge to main → push → deploy to Cloudflare Pages (direct upload).
