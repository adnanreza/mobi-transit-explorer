# Spec 049 — July 2026 data: a routine month

## Context

July 2026 trip data appeared on Mobi's system-data page. `scrape_manifest.py` found one new period, `2026-07` (Drive ID `18qIV_Zzb0hdf7dr3Zajwx6s8y5Brgpbq`), and the chain ran end to end: download, inventory, ETL, weather and air-quality refresh, publish, model refit, freshness gate. The first pass came up green on every test and gate; an adversarial review of the diff before merge found three problems the gates cannot see, fixed below. The month added 137,708 trips (Apr 87k → May 112k → Jun 128k → Jul 138k), bringing the archive to 8,432,618 trips through 2026-07. Spec 039's derived window copy held: no frontend text changed.

The scraper printed the same warning as June, one unlabeled duplicate anchor for the 2017 workbook (`https://drive.google.com/file/d/135Jn8mMog5FccPf89KAtlu_vqpE2EHwX`). Harmless, still noted.

## Changes

**1. Data.** pipeline/manifest.json gains `2026-07`: CSV, 25,163,619 bytes (June was 23,310,309), sha256 `9e40da9b9416ff2307774be91f64e2ea9d8f1c4bc7b286c28cd006ea4cf068f4`. `inventory.py` audits 104 files, exit 0, no gaps. `etl.py --stage all`: 9,262,602 rows landed across 104 files, 31 header layouts (unchanged, so no `UnknownColumns`), 9,018,208 rows kept, 1,398,648 flagged, `fact_trips` 9,018,208, `dim_station` 315, `dim_membership` 92. `weather_fetch.py` brings 2026 to 253 usable days; `airquality_fetch.py` now fetches the 2025 annual file as well (362 usable days) and refreshes the year-to-date file (241 usable days, 2026 only); see change 5. `publish.py` writes 387.8 KB raw / 83.9 KB gzip against the 420 KB budget; `geo_publish` writes land.json with 334 points (7.5 KB). docs/data-quality-report.md regenerates. `make check-artifacts` passes; equity-catchments.json is byte-identical.

**2. Model refit.** forecast.json refits with the holdout extended to 2026-07-31 (563 test days): test MAE 572, R² 0.745, baseline MAE 896. June's fit was MAE 553, R² 0.753 on 532 days.

**3. Contract floor.** src/data/generated.test.ts moves `lastMonth >= "2026-06"` to `>= "2026-07"`.

**4. Stations.** One new station ID appears in the trip rows: 0645 Pandora & Renfrew, first departure 2026-07-23, 13 departures in July. It is not in the GBFS feed yet, so `dim_station` carries it without coordinates (315 IDs, up from 314) and the published set stays at 261 active stations; stations.json has the same 261 IDs as before. Once GBFS lists it, the spec 039 partial-year fallback should carry it into the published set without a code change. `meta.totals`: 8,432,618 trips, 261 active stations, 10 years, e-bike share of the latest year 40.0%.

**5. PM2.5 year rollover (found in review).** BC ENV's Year_to_Date file rolled over on January 1 and now carries 2026 only, while `airquality_fetch.py` fetched verified annual files only through 2024 (`VERIFIED_THROUGH = 2024`). The first pass therefore dropped every 2025 day from the smoke chapter without a word: coverage 3,349 → 3,018 days, 35 → 34 smoke days, the 2025 event gone, mean smoke-day change 0.4% → 0.7%, and the chapter's copy, which derives from the artifact, would have printed the smaller numbers. BC ENV published AnnualSummary/2025 on 2026-08-12. `VERIFIED_THROUGH` moves to 2025, the fetcher pulls the file (362 usable days, eleven more than the unverified year-to-date copy had carried), and the chapter reads 35 smoke days over 3,380 days with 2025 back in the event list. Each January this constant needs the same bump once the annual file lands.

*Correction, 2026-12-01 (spec 056):* the year-to-date file did not roll over on January 1. It holds every day since the last verified year and drops a year when that year's verified file is published. On 2026-07-29 it still held 2025 (the manifest recorded 559 usable days for it); 2025 left it after AnnualSummary/2025 appeared on 2026-08-12, while `VERIFIED_THROUGH` was still 2024. Spec 056 replaced the constant with a check of the archive, so no yearly bump is needed.

**6. Manifest write race (mine).** `weather_fetch.py` and `airquality_fetch.py` were started in parallel. Each loads pipeline/manifest.json, updates its own entries and writes the whole file back, so the later save dropped the `ec_weather/2026` update (new sha, 253 usable days) even though publish had already consumed the new file. `inventory.py` lists the weather reference but does not checksum it, so nothing caught the gap. Rerunning `weather_fetch.py` alone restored the entry. pipeline/README.md now says to run the fetchers one at a time and what the manifest diff should contain before committing.

**7. Unmapped membership labels.** Seven 2026 labels had no row in pipeline/mappings/membership_groups.csv: `MATCH DAY PASS (discounted)` (9,978 trips), `HAT TRICK PASS (discounted)` (6,475), `Day Pass (TransLink Subsidized)` (4,661), `SUMMER PASS (Mobi)` (1,616), `Mobi 10th Birthday Day Pass` (426), `Rogers Pass (Mobi)` (2), `Temporary UBC Pass` (2): 23,160 trips, about 10% of July. The two FIFA passes started in June and slipped past spec 039 too. The pipeline does not stop on an unmapped label; it lands in the quality report's Blank / Unknown row, which is where the jump was visible and unread. Mapped by the file's own precedent: the four day passes → Casual (as `24 Hour`, `Promo Day`), the season pass → Promo & Other (as `Promo Weekly`, `Rogers 3-Month Promo Pass`), Rogers and UBC → Corporate (as `Rogers Corporate Pass (Mobi)`, `UBC Inclusive Corporate Pass`). 2026 Unknown falls 19,904 → 157; no unmapped label remains in the warehouse. The runbook now says to compare that row month over month.

## Verification

- Pipeline: `scrape_manifest.py` 1 new period; `inventory.py` exit 0 (104 files, checksums verified, no gaps); `etl.py --stage all` clean, zero drift; `make check-artifacts` PASS.
- Artifacts: `meta.sourceWindow.lastMonth = "2026-07"`; monthly series continuous through 2026-07 with July on the seasonal ramp; publish payload 83.9 KB gzip (budget 420 KB); forecast holdout ends 2026-07-31.
- Frontend and tests: pytest 79 passed; Vitest 110 tests across 22 files; `tsc --noEmit` clean; production build green; Playwright theme-flip e2e 1/1; built meta reads `2026-07` / 8,432,618.
- Adversarial diff review (twelve checks against `ccfff19`): only 2026-07 changed in monthly.json (the six July-file rows dated 2026-06-30 are all zero-duration and uncounted); no pre-2026 station volume moved; same 261 station IDs; opportunity set changed by one station under the unchanged rule (0011 out, 0102 in, ranked by impact); forecast training window unchanged (2017–2024, 2,758 days), holdout 563 days; no hardcoded June copy left in src/ or e2e/. Findings 5–7 above came from this pass, not from any gate.
- README count sweep (step 6): raw/kept row counts updated to 9.2M / 9.0M; every other mirrored count (261 stations, 31 layouts, "nine and a half years") was already current.

## Lifecycle

Branch `data/2026-07` → pipeline run → tests and gates green → adversarial diff review → three fixes → rerun and re-verify → merge to main → push → deploy to Cloudflare Pages (direct upload).
