# Spec 052 — One day boundary for both PM2.5 sources

## Context

The pre-merge review of spec 050 recorded a mismatch older than that diff: `airquality_fetch.py` filed the midnight hour of BC ENV's year-to-date PM2.5 file under the following day, while the verified annual files put the same hour on the previous day. The smoke chapter is built from daily 24-hour means at Vancouver Clark Drive and Burnaby Kensington Park. Years through `VERIFIED_THROUGH` (2025) come from annual files and 2026 from the year-to-date file, so the two halves of the record cut their days one hour apart. The review was right on both counts: the layouts differ as it said, and no 2026 smoke day changes.

The files in data-raw/airquality/ cannot show how hours are stamped: the fetcher keeps only date, station, value and flag, sorted. The source files were downloaded again to a scratch directory and read directly.

- Annual files (`AnnualSummary/{year}/PM25.csv`) carry `DATE_PST`, `DATE` and `TIME`. A 2025 Clark Drive row carries both spellings of one hour: `"2025-06-16 00:00","2025-06-15","24:00"`, value 7.041648. `TIME` runs 01:00 to 24:00 and `DATE` names the day. `DATE_PST` writes the same hour as a clock time, so its midnight hour carries the next day's date.
- The year-to-date file (`Hourly_Raw_Air_Data/Year_to_Date/PM25.csv`) carries only `DATE_PST`, and no 24:00 appears anywhere in it: Clark Drive reads `2026-06-15 23:00`, `2026-06-16 00:00`, `2026-06-16 01:00`.
- The year-to-date stamps mark the end of the hour, as the annual ones do. The 2025 annual file ends with `"2026-01-01 00:00","2025-12-31","24:00"`, and the year-to-date file starts at `2026-01-01 01:00` with no row stamped `2026-01-01 00:00` at any station, so the two files split the hours at the same stamp. BC ENV last wrote the year-to-date file at 12:05 PST on 2026-11-30 (FTP Last-Modified 20:05:02 UTC), and its last stamp is `2026-11-30 12:00`. An hour that began at noon could not have been averaged five minutes in.
- Time zone: both catalogue records say UTC-8. The verified record: "All data are in Pacific Time (UTC-8)." The unverified record: "up to the latest hour in Pacific Time (UTC-8)." Neither record, nor the column dictionary in BC ENV's TFEE workbook, says whether a stamp marks the start or the end of its hour. That part rests on the data above.

With end-of-hour stamps, a calendar day's 24 hours are those stamped 01:00 through 24:00, which is the next day's 00:00. The annual path reads `DATE` and already does this. Across all nine annual files, 2017 to 2025, 5,348,872 rows at every station, `DATE` equals the end-of-hour day of `DATE_PST` and `TIME` equals its clock (00:00 written as 24:00) on every row, and no `DATE` is empty. The year-to-date path took the first ten characters of `DATE_PST`, so every 2026 day gave its own last hour to the next day and took the previous day's last hour instead.

## Changes

**1. Fetcher.** `pipeline/airquality_fetch.py` gains `hour_ending_day()`, which moves a `DATE_PST` midnight stamp back one day, and `normalize()` uses it when a row has no `DATE`. Annual rows still read `DATE`. The `normalize()` docstring said both layouts run 01:00 to 24:00 with the date already naming the day; it now describes them as they are. The module docstring had a sentence cut off at "refreshed daily upstream; it"; it is finished.

**2. Tests.** In pipeline/tests/test_airquality.py the two layout fixtures used stamps the files do not contain (`"2024-01-01 24:00"` as a `DATE_PST`, and a 24:00 in the year-to-date layout); they now use the real ones. Two tests are new. One feeds the same three Clark Drive hours from the 2025 file through both layouts and expects the same days back. The other builds December 31 from an annual file and January 1 from a year-to-date file whose first six hours are missing: each day must stay in its own file, December 31 must keep 24 hours, and January 1 must reach exactly 18 and count. Against the unfixed fetcher three tests fail (the corrected year-to-date fixture, and both new tests; the year-boundary test stops at `assert 17 == 18`) and four pass.

**3. Data.** `airquality_fetch.py`, run alone, skipped the nine annual files (checksums unchanged) and rewrote pm25-ytd.csv: the same 15,467 rows, sha256 `6f1348053d5d…` (was `28daf19e8328…`), 323 usable days (was 322). No new upstream data came in. The year-to-date file's Last-Modified read 2026-11-30 20:05:02 UTC before and after the run; the unfixed code rebuilt the old pm25-ytd.csv byte for byte from a fresh download; the fixed code's output from that download matches the fetcher's file byte for byte. The fixed code also rebuilds all nine annual files byte for byte, so none needed `--force`. The manifest diff is the `ytd` entry only: `usable_days`, `sha256`, `fetched_at`.

**4. Effect on 2026.** Every usable day moves, because every day swaps one hour: 322 of 322 daily means at each station, and at one decimal 189 at Clark Drive and 162 at Kensington Park. The largest moves are 0.8 ug/m3 at Clark Drive (2026-08-05, 26.5 → 27.4) and 1.9 at Kensington Park (2026-08-04, 9.1 → 11.0). No day crosses 25 ug/m3 at either station in either direction. The two 2026 smoke days stay: August 5 (Clark Drive 26.5 → 27.4, Kensington Park 50.3 → 50.1) and August 6 (30.4 → 30.1, 39.0 → 38.1). The nearest miss, July 22, moves further under (23.2 → 23.1, 22.6 → 22.2). One day joins the record: Kensington Park has no value for the hours stamped 00:00 to 06:00 on 2026-03-13, and the 00:00 one is March 12's last hour, so March 13 has 18 hours rather than 17 and meets the minimum.

**5. Year boundaries.** At both stations every annual file runs from `YYYY-01-01 01:00` to `YYYY+1-01-01 00:00` (`DATE` December 31, `TIME` 24:00), so each verified day has all its hours in one file. Under the old code, January 1 of the year-to-date file could not have more than 23 hours: its last hour went to January 2, and the midnight hour before it belongs to the annual file. In 2026 it had 23 at both stations and counted either way; it now has 24. The file's last day, 2026-11-30, stops at 11:00 and stays unused either way (12 hours → 11). No hour is in two files, before or after the fix.

**6. Artifact.** src/data/generated/airquality.json moves one field: `coverage.days` 3472 → 3473 (2026-03-13). `smokeDayCount` (37), `avgSmokeDayDropPct` (-0.2), `medianSmokeDayDropPct` (-6.5), `worstDay`, `events`, `verifiedThrough`, `coverage.firstDay`, `coverage.lastDay` and `sept2020` are unchanged. The site reads `coverage.firstDay` but not the day count, so no sentence on the site changes. No other generated file changed.

**7. Docs.** Spec 050's entry under "Known and left alone" now points here. pipeline/README.md does not describe the PM2.5 layout (its Sources section does not list BC ENV), so it is unchanged.

Known and left alone:

- *PST days and local days.* PM2.5 days are PST days (UTC-8); trip days are local dates. When the local clock runs at UTC-7 the two differ by one hour, in every year and in both layouts, so this fix does not change it. BC ENV's per-station file for Clark Drive labels its local time one hour ahead of PST for every hour from 2026-11-01 to 2026-12-01, so the offset now holds in November too. A spec of its own if it matters.

## Verification

- Pipeline: `airquality_fetch.py` alone, exit 0; `publish.py` 389.8 KB raw / 84.0 KB gzip; `make check-artifacts` PASS, 16 of 16 ok. `quality_report.py` does not read PM2.5 and was not rerun; check-artifacts regenerates docs/data-quality-report.md and forecast.json and both match.
- Tests and gates: pytest 85 passed (83 plus the two new); Vitest 151 tests across 26 files; `tsc -b` clean; production build green; Playwright 18 of 18.
- Old code: with only `airquality_fetch.py` stashed, `pytest pipeline/tests/test_airquality.py` gives 3 failed, 4 passed. With the fix, 7 passed.
- Not run: `scrape_manifest.py`, `download.py`, `etl.py`, `weather_fetch.py`, `train_model.py`.
- Not verified: BC ENV publishes no statement I could find of whether a stamp marks the start or the end of its hour. The year-to-date reading rests on the data in Context.

## Lifecycle

Branch `fix/052-pm25-day-boundary` from main at `89b2712` → BC ENV source files re-read → fix and tests (the new tests fail on the old fetcher) → fetcher rerun alone, no new upstream data → publish → gates green → commit. Not merged, pushed or deployed; the pre-merge diff review comes next.
