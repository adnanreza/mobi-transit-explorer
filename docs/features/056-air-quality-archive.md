# Spec 056 — The air-quality fetcher follows the province's archive

## Context

The smoke chapter uses hourly PM2.5 at Vancouver Clark Drive (EMS E316370) and Burnaby Kensington Park (EMS 0310177) from BC ENV's FTP archive. Specs 049 and 052 and the fetcher's own docstring said the unverified year-to-date file resets on January 1. Spec 052 planned a fix "before the January refresh" on that basis. A read-only look at the archive on 2026-12-01 showed the premise is wrong.

What was believed, and what is true:

- *The year-to-date file (`Hourly_Raw_Air_Data/Year_to_Date/PM25.csv`) does not reset on January 1.* It holds every day since the province's last verified year and drops a year when that year's verified file is published. The province has published them in summer: 2023's on 2024-08-13, 2024's on 2025-07-31, 2025's on 2026-08-12. Evidence: this project's manifest on 2026-07-29 (commit `75ea207`) recorded 559 usable days in the year-to-date entry, all of 2025 plus 2026 to July; the province's catalogue calls the folder "Unverified Raw Hourly Data From the Last Validation Date to Present"; and the year-to-date weather files start at 2025-01-01 because weather is verified only through 2024. So in January 2027 the file will hold 2026 and 2027.
- *The 2025 loss spec 049 caught happened in summer 2026,* when AnnualSummary/2025 appeared and `VERIFIED_THROUGH` was still 2024. The real trap is the first refresh after the verified 2026 file appears, around August 2027: the old fetcher would have lost 2026 the same way.
- *Two files could own one day.* `v_pm25_daily` reads every `pm25-*.csv` and groups by day and station, so two files covering the same day are pooled silently (up to 48 hours, a blended mean), and a row stamped January 1 00:00 in a year-to-date file would give December 31 a 25th hour. publish.py checked each kept file against the manifest, but a registered overlap passed, and `check_freshness` reproduces publish, so it could not catch one either.
- *The province has rewritten verified files after release.* The 2021 and 2022 files were rewritten about a year later. The old fetcher skipped a verified year whenever its kept file matched the manifest, so a revision would never have reached the site.
- *The per-station files.* `Hourly_Raw_Air_Data/Year_to_Date/STATION_DATA/{EMS_ID}.csv` carries every parameter for one station (PM2.5 is `PM25_RAW`), with DATE and TIME columns like the annual files. Its values equal the year-to-date file and the verified 2025 file at every shared hour (15,467 and 17,437 hours, re-checked for this spec). The 2026-12-01 investigation inferred that these files keep a year until that year's weather data is verified, which would make them a fallback for a year the year-to-date file has dropped. That is wrong; see "How long STATION_DATA keeps a year" below.
- `Hourly_Raw_Air_Data/Air_Quality/PM25.csv` holds a rolling 30 days. Its values equal the year-to-date file at all 1,397 shared hours.

### How long STATION_DATA keeps a year

Not known. What the archive showed on 2026-12-01 (sizes in bytes, times UTC):

| File | Nov 30 build | First build Dec 1 | Second build Dec 1 |
| --- | --- | --- | --- |
| E316370 (Clark Drive) | 23:21:12, 12,987,352, from 2025-01-01 01:00 | 20:04:41, 6,182,640, from 2026-01-01 01:00 | 23:22:36, 13,005,868, from 2025-01-01 01:00 |
| 0310177 (Kensington Park) | 22:56:57, 14,075,484, from 2025-01-01 01:00 | 19:51:07, 6,735,637, from 2026-01-01 01:00 | 22:57:03, 14,095,661, from 2025-01-01 01:00 |

The midday rebuild dropped 2025 from both files while 2025 weather was still unverified: AnnualSummary/2025/ has no TEMP_MEAN.csv or HUMIDITY.csv, and `Year_to_Date/TEMP_MEAN.csv` still starts at 2025-01-01 01:00. So the "until weather is verified" rule is wrong. About three hours later the afternoon rebuild put 2025 back in both files. The first report from this work, written between the two builds, called the midday build a drop of 2025; it was not a lasting one. Whether the province builds these files twice a day with two spans, or Dec 1 was a one-off, is not known: the Nov 30 listing shows only the last build of that day. No rule is established, so the fetcher assumes none. STATION_DATA is a second source that may or may not still hold a year the year-to-date file has dropped. Each run records both files' first and last hour, size and modification time in the manifest, so the real pattern will show over the coming months.

The owner settled four things before the build: build it now; if some days cannot be recovered from any source the refresh still publishes and the methodology page names them; when the province revises a verified year the pipeline picks it up and prints what changed; and the site's two sentences about unverified readings stay as they are, since both are derived from data and stay true with two unverified years.

## Changes

Each design point is named with the test in pipeline/tests/test_airquality.py that holds it. The tests reach the archive through a small interface (`list_names`, `stat`, `fetch`) driven by fixture files that carry the real headers of all five source layouts (pipeline/tests/fixtures/bc_env/), so nothing touches the network.

**1. One kept file per year, one owner per day.** Each year has `data-raw/airquality/pm25-{year}.csv` and a manifest entry `years["{year}"]` with `verified: true|false`. Every source gives a year only the rows whose day (the DATE column, or `hour_ending_day(DATE_PST)` from spec 052) falls in it. A one-time migration (`airquality_fetch.py --migrate-only`, no network) renamed pm25-ytd.csv to pm25-2026.csv and replaced the `ytd` manifest key with `2026`. Tests: `test_a_year_to_date_file_holding_two_years_makes_two_files`, `test_the_migration_renames_the_year_to_date_file`.

**2. Verified years are read from the archive.** `VERIFIED_THROUGH` is gone. The fetcher lists AnnualSummary/ and checks each year's PM25.csv by file (SIZE and MDTM), not by folder. It adopts a verified file only if both stations run from the January 1 01:00 row to the December 31 24:00 row, and only if the bytes downloaded equal the size the archive reported. It never demotes a verified year, records each verified year's `upstream_modified` and `upstream_size`, and works out `verified_through` from what it has adopted. A failed listing, check or download stops the run before anything is written. Tests: `test_verified_years_come_from_the_archive_listing`, `test_a_year_folder_without_pm25_does_not_count`, `test_a_failed_listing_aborts_with_nothing_changed` (files, manifest block and the manifest on disk unchanged, exit 1), `test_a_half_uploaded_verified_file_is_not_adopted`, `test_a_verified_year_is_never_demoted` (folder without the file, and folder gone).

**3. Revisions.** When a verified year's upstream modification time or size differs from the manifest, the fetcher downloads it again, replaces the kept file and prints usable days before and after and every day whose smoke flag changed (by the `v_smoke_days` rule). Seeding: the nine annual files on disk were rebuilt byte for byte from fresh downloads for spec 052, so on the first run a verified year whose kept file matches its checksum records the archive's current modification time and size without a download, if the archive last changed the file before 2026-12-01. A later time is downloaded and compared like any revision. Tests: `test_a_revised_verified_file_is_picked_up_and_its_changes_reported`, `test_seeding_records_the_archive_without_downloading_before_the_cutoff`, `test_seeding_downloads_a_file_the_archive_changed_on_or_after_the_cutoff`.

**4. Unverified years.** Each day at each station comes whole from the first of these whose span (first to last day at that station) includes it: the year-to-date file, the STATION_DATA files, the 30-day file, the kept file. On a source's last day, when that source has fewer than 24 readings, the source with the most readings that day wins. Two sources never share a day. All three unverified sources are downloaded on every run, so the manifest records what each held. Test: `test_a_partial_last_day_comes_from_the_fuller_source`.

**5. A dropped year is detected from the data.** A year has dropped out of the feed when it is unverified, kept, and the year-to-date file's first day is after the kept file's last day. The run prints a warning in capitals, keeps the kept rows byte for byte, and takes later days from STATION_DATA or the 30-day file only where they still hold them. Two unverified years in the feed make two files. Tests: `test_a_dropped_year_keeps_its_rows_and_takes_the_tail_from_station_data` (STATION_DATA's different values for the kept days are not used; its days after them are), and, for the case the archive showed on 2026-12-01, `test_a_dropped_year_no_source_still_holds_is_recorded_uncovered`: neither the year-to-date file nor STATION_DATA holds the year, the kept file stays byte for byte, nothing is added for the missing tail, the tail is recorded as uncovered and the run exits 0.

**6. The January 1 00:00 row.** It belongs to December 31 by `hour_ending_day`. If that year is verified, the row is dropped and the count printed. publish.py now fails if a day and station appear in more than one kept file, if a file holds another year's rows, or if a day has more than 24 hours at a station (`verify_pm25_inputs`, which `check_freshness` also runs through `build_artifacts`). Tests: `test_a_january_1_midnight_row_while_the_previous_year_is_verified`, `test_publish_fails_when_two_files_share_a_day_and_station`, `test_publish_fails_on_a_day_with_more_than_24_hours`, `test_publish_passes_files_that_give_each_day_one_owner`.

**7. A verified file landing** rewrites pm25-{year}.csv in place with `verified` true and prints the same before and after report; the year-to-date rows for that year are ignored from then on. Test: `test_the_verified_file_landing_while_the_feed_still_holds_that_year`.

**8. Days no source holds.** For a finished year, the days no source covers at one station or both are recorded as `uncovered` ranges in the manifest. publish.py copies them into airquality.json (`uncovered`, empty normally). The methodology page prints one sentence naming them only when the list is not empty, from `uncoveredSentence` in src/data/index.ts, a pure function tested on fixed inputs in src/data/generated.test.ts (none, one day, one range, ranges across a year end). Example: "Readings for December 21 to December 31, 2026 could not be recovered from any of the province's files, so those days are left out." Methodology.test.tsx checks the page carries the sentence exactly when there is one.

**9. Manifest.** `reference.bc_env_airquality` gains `verified_through` (a year), `year_to_date` (upstream modification time and size, first and last stamp, fetched_at), `station_data` (per file: station, modification time, size, first and last stamp), and `air_quality` (the same for the 30-day file). Each year records `file`, `verified`, `sources` (which source supplied which days), `first_day` and `last_day` with a reading, `usable_days`, `sha256`, `fetched_at`, `upstream_modified` and `upstream_size` for verified years, and `uncovered`. The artifact's `verifiedThrough` keeps its meaning (the last verified day with trips). Test: `test_committed_artifact_verified_through_matches_the_manifest`.

**10. The record.** Dated corrections sit beside the wrong statements in spec 049 (change 5) and spec 052 ("Known and left alone"); neither is rewritten. The fetcher's docstring now describes the archive as it is. pipeline/README.md gains an "Air quality" part of the Monthly refresh section: what the manifest diff should show after a run, and what to do when the fetcher reports a newly verified, revised, half-uploaded, dropped or no-longer-listed year.

**11. Data.** The migration ran first and alone, with no network: pm25-ytd.csv became pm25-2026.csv by a rename (15,467 rows, sha256 `6f1348053d5d…` before and after). With publish.py and the SQL still at main's version, the publish code then rebuilt airquality.json byte for byte (sha256 `8b7c85c3…`, the committed file's).

Then `airquality_fetch.py` ran once against the live archive, alone, from 23:23:15 to 23:23:27 UTC on 2026-12-01, exit 0.

- *Listing.* AnnualSummary/ holds folders 1980 to 2025 and README.txt. There is no 2026 folder. Each of 2017 to 2025 has a PM25.csv.
- *Verified years.* All nine were seeded with no download: each kept file matched its checksum and each archive time is before 2026-12-01. The kept files were built after those times (2017 to 2024 on 2026-07-29, 2025 on 2026-09-11), so they come from the archive's current versions. Recorded:

| Year | Modified (UTC) | Bytes |
| --- | --- | ---: |
| 2017 | 2022-03-05 02:15:23 | 107,629,502 |
| 2018 | 2022-03-05 02:44:31 | 98,989,842 |
| 2019 | 2022-03-05 03:24:14 | 100,752,242 |
| 2020 | 2023-07-28 22:36:22 | 98,317,425 |
| 2021 | 2023-09-09 00:30:15 | 100,242,676 |
| 2022 | 2024-09-05 06:21:02 | 111,740,588 |
| 2023 | 2024-08-14 01:54:45 | 111,636,620 |
| 2024 | 2025-08-01 01:31:31 | 103,035,157 |
| 2025 | 2026-08-12 19:02:15 | 107,266,998 |

- *Downloaded.* Year_to_Date/PM25.csv: 70,653,716 bytes, modified 20:06:28, the two stations from 2026-01-01 01:00 to 2026-12-01 11:00. STATION_DATA/E316370.csv: 13,005,868 bytes, 23:22:36, 2025-01-01 01:00 to 2026-12-01 15:00. STATION_DATA/0310177.csv: 14,095,661 bytes, 22:57:03, 2025-01-01 01:00 to 2026-12-01 14:00. Air_Quality/PM25.csv: 4,635,411 bytes, 23:21:04, 2026-11-01 00:00 to 2026-12-01 15:00.
- *pm25-2026.csv.* 15,467 → 15,523 rows, sha256 `6f1348053d5d…` → `48e69a129df1…`, usable days 323 → 324. Two days changed. November 30 went from 11 to 24 hours at both stations, the 11 earlier readings unchanged, and became usable. December 1 was added with 15 hours at each station, too few to use. Every other 2026 row is unchanged and no day changed its smoke flag. Sources: the year-to-date file for January 1 to November 30. December 1 is the year-to-date file's last day and ends at 11:00, so the fuller source won: STATION_DATA at Clark Drive (15 readings, tied with the 30-day file; the earlier tier wins ties) and the 30-day file at Kensington Park (15 against STATION_DATA's 14). The values agree across sources.
- *Manifest.* The `ytd` key is gone and `2026` takes its place. Every year gains `sources`, `first_day`, `last_day` and `uncovered` (all empty), and the nine verified years gain `upstream_modified` and `upstream_size`; their checksums, `usable_days` and `fetched_at` do not change (`usable_days` moves up in the key order). New at the top: `verified_through` 2025 and the `year_to_date`, `station_data` and `air_quality` records. One detail the new fields show: 2018's first day with a reading is 2018-01-02; the kept file has no January 1, 2018 rows at either station, as before.

**12. Artifact.** src/data/generated/airquality.json gains `"uncovered": []` and nothing else moves: `verifiedThrough` 2025-12-31, `smokeDayCount` 37, `avgSmokeDayDropPct` -0.2, `medianSmokeDayDropPct` -6.5, `coverage` 2017-01-04 to 2026-10-31 over 3,473 days, `worstDay`, `events` and `sept2020` are as on main. Trips end 2026-10-31, so the new usable day has no trips and is not joined. No sentence on the site changes, and the methodology prints no missing-days sentence. forecast.json, stations.json and docs/data/equity-catchments.json are byte-identical to main.

## Verification

- Migration alone: airquality.json rebuilt byte for byte by main's publish code (above).
- Pipeline: `airquality_fetch.py` once, alone, exit 0; `publish.py` 395.2 KB raw / 85.4 KB gzip; `make check-artifacts` PASS, 17 of 17 ok. Not run: `scrape_manifest.py`, `download.py`, `etl.py`, `weather_fetch.py`, `train_model.py`. check-artifacts regenerates forecast.json and docs/data-quality-report.md and both match.
- Tests and gates, one at a time: pytest 208 passed (22 new cases in test_airquality.py); Vitest 182 tests across 28 files (3 new); `tsc -b` clean; production build green (its warning about a chunk over 500 kB is the lazily loaded map, unchanged); Playwright 25 of 25.
- Mutations, each in a scratch copy under /tmp with the test file run against it:
  - The verified years replaced by the old constant (2025, no listing): 4 tests fail (failed listing, folder without PM25.csv, half-uploaded file, verified file landing).
  - A file allowed to run past its year end, with the year-to-date rows not split by year: 3 fail, among them the two-years test (shared days). Either half alone is caught only by the dropped-year tests: the per-source year filter and the day loop each keep a file inside its year, so removing only the filter changes nothing.
  - Rows routed by the year of their stamp instead of their day: 2 fail (two years, dropped year).
  - No coverage check: the half-uploaded test fails.
  - A verified year without a file demoted: the never-demoted test fails (the folder-without-file case; the folder-gone case runs another path).
  - Any recorded upstream treated as unchanged: the revision test fails.
  - No overlap check in publish: both publish failure tests fail.
  - STATION_DATA preferred over the kept rows of a dropped year: the dropped-year test fails.
  - No `uncovered` recorded: the 2026-12-01 situation test fails.
  - Seeding with no cutoff: the after-cutoff seeding test fails.
  - No fuller-source rule on a partial last day: the partial-last-day test fails.
- Against main's fetcher the new test module does not collect (`EMS_IDS` is missing), so every test in it errors. That shows only that the interface is new; the mutations above are the evidence that the tests check behaviour.

Not established:

- Nobody has watched the year-to-date file across a January 1. That it keeps the previous year rests on indirect evidence: 559 usable days in July 2026, the catalogue's folder title, and the weather files' first day.
- How long STATION_DATA keeps a year. One day of observation showed two builds with different spans; the "until weather is verified" rule is wrong, and no other rule is established. The three stale per-station files the investigation used cannot decide it.
- STATION_DATA and the 30-day file filling a dropped year have run only on fixtures. No real dropped year has been seen.
- No revised or newly verified file has been processed live. The next is likely 2026's, around August 2027.
- Seeding relied on spec 052's byte-for-byte rebuild of the nine annual files; this run did not download them again.
- The 30-day file was rewritten at 22:51, 23:06 and 23:21 UTC on Dec 1. The fetcher compares the bytes it downloaded with the size the archive reported, so a run that overlaps a rewrite usually stops with "run again later". A rewrite that keeps the same size would not be caught.

## Lifecycle

Branch `feat/056-air-quality-archive` from main at `82b6bbb` → archive re-read; work stopped when STATION_DATA did not match the investigation, and the owner chose to build as designed with STATION_DATA as a second source of unknown reach → fetcher, publish backstop, methodology sentence and tests, checked by mutation → migration alone, proven byte-identical → one live run → publish → gates green → commit. Not merged, pushed or deployed. Next: the pre-merge adversarial diff review.
