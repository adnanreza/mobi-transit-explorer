# Spec 054 — Remember where stations were

## Context

The map and the station statistics published a station only when three things held, and the condition was written out three times (publish.py, `v_connector` and `v_opportunities` in 50_publish.sql):

- its coordinates were in Mobi's current GBFS station list, `data-raw/gbfs/station_information.json`, which download.py overwrites on every full run and keeps no history of;
- `is_active`: any event at the station, staff rides and stray returns included, in the six months before the last event in the data;
- at least one counted departure in the trailing 12 months.

The copy fetched on 2026-12-01 (feed `last_updated` 02:23:41 UTC, 262 stations) is the first off-season one, and Mobi drops seasonal stations from the list in winter. Three stations with real ridership in the trailing 12 months (2025-11 to 2026-10) were off the map as a result. Their coordinates survive in git history of src/data/generated/stations.json, which copied the feed's values unrounded:

- 0170 8th & Yukon: 49.263962, -123.112621, 24 docks. Last in 554b82d (the copy fetched 2026-07-09T23:49:13Z); absent from the copy fetched 2026-07-21T22:15:29Z. 3,009 counted departures, the last on 2026-07-08. One counted return on 2026-09-04 (a ride from 0239) kept it `is_active` two months longer.
- 0801 Spanish Banks East: 49.27594, -123.21482, 20 docks. Last in 1c6ac92 (the July 21 copy). 2,358 departures, the last on 2026-09-30.
- 0643 Callister Park - Fan Fest: 49.28668, -123.04457, 32 docks. Last in 1c6ac92. 540 departures, the last on 2026-07-21. A temporary station for the World Cup fan festival.

Four more stations have counted departures in the window and no location in any copy this project has held: 2001 Great Outdoors Comedy Festival - Mobi Valet (213 departures; Mobi reuses the ID across events), 0645 Pandora & Renfrew - Permanently Removed (164; Mobi renamed it), 2026 Spare Valet Station (142) and 0981 Workshop - Service Complete (4, the staff workshop).

Earlier releases lost stations the same way. 0054 Expo & Carrall and 0218 Carrall & Seawall are in neither July copy and in no stations.json before spec 050, though both had departures in 11 of the 12 months of the window the June 2026 release used. Neither had any departures in June 2026 and both had few in July (15 and 95). Both are back in the December copy.

The owner decided:

1. Every station Mobi has dropped that still has a counted departure in the window and a known location stays on the map: all three above.
2. The window is 12 months, counted from the station's last counted departure, not from any activity. It is the trailing-12-month window the station statistics already use, anchored at the last complete source month.
3. Such a station is drawn as an open circle at its last listed location, with one new legend line, and its panel says so and shows its 12-month trip total instead of a monthly average.
4. The overview's Active stations counts everything on the map. Its caption says how many are off Mobi's current list.
5. Stations with no known location stay off the map, and the methodology and the quality report name them. No location is estimated.

The methodology's hand-typed "312" stations ever seen was also wrong (the warehouse holds 315); it now comes from meta.json.

## Changes

**1. The record.** New file pipeline/mappings/station_locations.csv: one row per station any copy of the feed this project has seen has listed, sorted by `station_id`, holding its latest listed location. Columns: `station_id`, `feed_name`, `lat`, `lon`, `capacity`, `is_valet`, `is_virtual`, `first_listed`, `last_listed`, `missing_since` (the first copy that did not list it; empty while listed) and `source`. Timestamps are UTC from the feed's `last_updated`. Rows are never deleted; git holds the history. The record is derived from the feed, which its publisher offers under ODbL-1.0, so it carries that licence; README and pipeline/README.md say so beside the frozen equity snapshot's attribution.

Seeded once, by a script kept out of the repo: start empty; add the three recovered rows (sources `git:554b82d` for 0170 and `git:1c6ac92` for 0801 and 0643; 0170 `last_listed` 2026-07-09T23:49:13Z and `missing_since` 2026-07-21T22:15:29Z; 0801 and 0643 `last_listed` 2026-07-21T22:15:29Z); merge the on-disk feed, whose sha256 matches the manifest (262 rows added, 0801 and 0643 marked missing since 2026-12-01T02:23:41Z); then set `first_listed` to the earliest copy git shows listing each station. A station is in a commit's stations.json only if that commit's copy of the feed listed it, so:

- 262 rows (260 listed now, plus 0170 and 0801) take 2026-07-09T23:05:39Z, the copy behind a93f5e1, the first stations.json;
- 0643 takes 2026-07-21T22:15:29Z, the copy behind df8c14d;
- 0054 and 0218 take the December copy's time, because git shows them absent from both July copies.

What is not known about these values: the July timestamps are the manifest's `fetched_at`, because the feed's own `last_updated` was not kept for those copies (for the December copy it was 3 seconds earlier). `first_listed` is the earliest copy this project holds, not the day Mobi opened a station; every station listed on 2026-07-09 may have been listed for years. For the three recovered rows `feed_name`, `is_valet` and `is_virtual` are blank: git kept the coordinates and capacity but not the feed's own name or flags, and the trip-file name is not the same thing.

**2. pipeline/station_locations.py.** A pure `merge(rows, feed)` and the read and write helpers. A listed station is upserted (name, coordinates, capacity, flags, `last_listed`, `source` = `gbfs`; `missing_since` cleared; `first_listed` kept). A station the copy does not list keeps its row and gets `missing_since` if it has none. It refuses a copy that is not a GBFS document, lists no stations, has a row without an ID or numeric coordinates, lists an ID twice, lists under 80% of the stations listed now, or is older than the newest `last_listed`. Run on its own it also refuses a raw file whose sha256 differs from `reference.gbfs_station_information`. Re-running it on the same copy gives the same bytes. It prints stations new to the record, back on the list and dropped from it, moves over 50 m and capacity changes. `raw_feed_readers()` lists any SQL file or pipeline script, other than this module, download.py and common.py, that points at the raw feed.

**3. download.py.** Each reference file now lands in a temporary path and replaces the old copy only after its checks pass; before, a dropped connection left a half-written file in place. For the GBFS copy, the merge runs right there in `download_reference`, before the replace, so a copy that is cut off, not JSON, truncated or older leaves the raw file, its manifest entry and the record as they were and the run reports a failure. `--only` and `--skip-reference` never reach `download_reference`, so they leave the feed and the record alone together. `--accept-shrink` passes a real shrink of more than a fifth.

**4. ETL.** 30_conform.sql builds the prefixless-name crosswalk from the record's feed names instead of the raw feed, one ID per name (a listed station first, then the latest listing), because the record keeps dropped stations and a reused name would otherwise double a trip in the join. 40_model.sql loads the record as table `station_locations` and builds `dim_station`'s location, capacity and nearest transit station from it. `dim_station` gains `listed_now`, `first_listed`, `last_listed`, `missing_since` and `location_source`. `is_active` stays, unused by publishing, because paper/fixes/verify_paper.py reads it. Rebuilt with `--stage conform` and `--stage model`: the crosswalk and every conformed trip's station IDs are identical to before, and `dim_station` differs only in the three recovered rows gaining a location.

**5. One definition of the published set.** 50_publish.sql adds `v_station_last_departure` (each station's last counted departure), `v_recent_stations` (last counted departure inside `v_t12_months`), `v_published_stations` (those with a location) and `v_unplaced_stations` (those without). `v_connector` and the new `v_opportunity_profile`, which `v_opportunities` reads, join `v_published_stations`; the three copies of the old condition are gone. publish.py's station list comes from `build_stations()`, which reads the same view and stops the run if `v_connector`, `v_opportunity_profile` or stations.json hold a different set. A station not on the current list carries `offList: { lastListed, missingSince, lastTrip }` in Vancouver dates; a listed one carries nothing extra. meta.json gains `totals.listedStations` (on the map and on Mobi's current list), `totals.stationsEverSeen`, and `stationList: { asOf, cannotPlace }`, where `asOf` is the Vancouver date of the newest copy in the record.

**6. Quality report.** The Station resolution section states the record, the rule, the three off-list stations and the four that cannot be placed, all queried. It now reads the publish views, so it runs after publish.py (as the documented order already had it) and stops with a message if they are missing.

**7. Freshness gate.** `make check-artifacts` now also fails when merging the on-disk feed into the committed record would change it, when any `dim_station` location, capacity or listing state differs from the record, or when `raw_feed_readers()` finds a reader.

**8. Site.** contracts.ts, types and stations.ts carry `offList` and the 12-month total to the map and panel.

- Map: an off-list station is an open circle: transparent fill, accent ring 1.5 px, same radius, so the hit target is unchanged. The ring follows the colour mode's opacity but never drops below 0.7 in the score and leisure modes, where a thin ring at a faint dot's opacity vanished in dark mode; in coverage mode it dims to 0.35 with the other Mobi dots. One legend line in the score and leisure legends, shown only when an off-list station exists: "Open circle: not on Mobi's current list, shown where Mobi last listed it". The legend's label for screen readers carries the same sentence. The layer paint gains three case expressions and the mode effect one `setPaintProperty` on the `stations` layer, which the spec 043 guard already covers; no effect was restructured.
- Panel: "Not on Mobi's station list as of November 30, 2026. Last trip September 30, 2026." (dates from meta.json and the station), and "Trips, last 12 months: 2,358" in place of "Monthly trips". Stat values now sit on one line when a label wraps.
- Overview: Active stations reads 265, with the caption "Stations with trips in the last 12 months and a known location. 3 are off Mobi's current list and shown where Mobi last listed them." The metric's context is "262 on Mobi's current list".
- Methodology, The data: "Mobi's feed lists only the stations it runs today, and it drops seasonal stations in winter. So the pipeline keeps the last listed location of every station it has seen on that list. A station Mobi drops stays on the map as an open circle at that spot until its last trip is 12 months old. Today 3 stations are shown that way. The other 262 are on Mobi's list as of November 30, 2026." "Live station coordinates" became "station coordinates".
- Methodology, What this data cannot say: "Stations that left Mobi's list before this project began keeping it still count in the totals but have no known location, so the map shows 265 stations, not all 315 ever seen. 4 stations with trips in the last 12 months have no known location and stay off the map: Great Outdoors Comedy Festival - Mobi Valet, Pandora & Renfrew - Permanently Removed, Spare Valet Station and Workshop - Service Complete. No location is estimated."
- `longDate` moved from storyContent.ts to src/data so the panel and the smoke chapter share it.

**9. Artifacts.** publish.py, quality_report.py and `make check-artifacts` reran; train_model.py, geo_publish.py and equity_catchments.py did not need to. Before → after:

- stations.json: 262 → 265 stations. The three are appended with their own figures (0170: 3,009 trips, connector 67, ranked 149th; 0801: 2,358, 38, 173rd; 0643: 540, 30, 264th). On the 262 existing stations only `leisureSharePct` moves, on 91 of them, by at most 0.7 points (Alma & Point Grey 17.1 → 16.4). Trips to and from the three now have both ends located, so they join the leisure classification. The count of majority-leisure stations stays 9.
- meta.json: `activeStations` 262 → 265; new `listedStations` 262, `stationsEverSeen` 315, `stationList.asOf` 2026-11-30 and four `cannotPlace` entries.
- flows.json: three stations added. Network figures (399 bikes a day, 260 weekdays, 105 weekend days) and every existing station's entry are unchanged.
- crashcontext.json: three stations added (0170: 57 crashes, 39 casualty; 0801: 2, 2; 0643: 4, 4); no existing station changes. `medianStationCrashes` 16.5 → 16, so the panel now says "the typical dock reports 16" (was "about 17"). Accounting: matched crashes 2,729 → 2,735, near no station 1,470 → 1,464, station assignments 6,157 → 6,220, crashes matching more than one station 1,905 → 1,923. Radius sensitivity: 100 m 1,117 → 1,132 matched (52 docks with none, unchanged), 250 m 2,729 → 2,735 (9), 500 m 3,090 → 3,118 (0).
- ebike.json: leisure share 18.0% → 17.9%, classified trips 1,049,362 → 1,061,466. Comparison trips: classic 3,103,939 → 3,135,892, e-bike 1,459,234 → 1,476,051; every median unchanged; share by temperature unchanged.
- docs/data-quality-report.md: the Station resolution section; trips departing a located station 96.9% → 97.3%; the retired-stations limitation reworded.
- Unchanged byte for byte: opportunities.json, yearly.json, monthly.json, seasonality.json, hourly.json, weather.json, airquality.json, forecast.json, geo/land.json and docs/data/equity-catchments.json.
- Size: 390.7 KB raw / 84.3 KB gzip → 395.1 KB / 85.4 KB, against the 420 / 120 budget. The Vitest budget (the twelve publish artifacts under 400,000 characters) holds at about 381,600.

**10. The investigation's predictions.** Each held:

- 262 → 265 stations: held.
- opportunities.json identical: held.
- No existing station's connector score changes: held (no component moves either).
- Busiest eight and transit coverage unchanged: held (all 20 transit stations' nearest-dock distances identical).
- The "High" volume cut moves and 0557 30th & Ontario goes Medium → High: held; the upper tercile goes from 4,503 to 4,480 trips and no other station changes class.
- Crash median 16.5 → 16: held.
- Purpose share 18.0% → 17.9%: held.
- E-bike comparison trip counts rise with medians unchanged: held.

Not predicted: the 91 leisure shares above, the crash accounting totals, and the 97.3% coverage line. The purpose chapter's caption does not change: its most and least leisure stations (Stanley Park - Totem Poles, 10th & Cambie) and its rounded 18% are the same.

**11. What part-year operation does to a seasonal station's own numbers.** Spanish Banks East ran from late April to the end of September 2026 (departures in 2026: April 6, May 351, June 472, July 584, August 664, September 281; events on 154 days of the window). Every 12-month figure for it covers those months only:

- The panel shows the 12-month total, 2,358. The map's hover label still divides by 12 and says "197 trips/month"; May to September averaged 470.
- Trip volume is a tercile of 12-month totals, so it ranks Medium. The connector score's volume component uses the same total.
- Its hourly flow profile is divided by all 260 weekdays and 105 weekend days in the window, as for every station (the arithmetic is unchanged), so an in-season day reads at under half its size. Its average daily net and swing are averaged over the days it had events, so they describe an operating day.
- Shares (commute, e-bike, weekend, leisure) are ratios and are not diluted.

8th & Yukon had departures in every month of the window until July 8, and Callister Park - Fan Fest from June 10 to July 21, so the same applies to them over different months.

**12. When each off-list station leaves the map.** The window is the 12 most recent source months, so a station stays while the month of its last counted departure is one of them. Unless they get new trips: 0170 8th & Yukon (last departure July 8, 2026) and 0643 Callister Park - Fan Fest (July 21, 2026) leave when the July 2027 trip file is absorbed, and 0801 Spanish Banks East (September 30, 2026) when the September 2027 file is. If Mobi lists one again, the next full run clears its `missing_since` and it becomes an ordinary dot.

**What is not established.** Why 8th & Yukon stopped: its departures end on July 8 and it left the list by July 21; nothing in the data says whether it was removed, moved or renumbered. Whether Spanish Banks East comes back: it had departures from May to August 2025 (and 33 in October) and from April to September 2026, and was off the list in December, which looks seasonal, but no copy of the list from last winter exists to compare. Why 0054 and 0218 were off the July lists. Anything before the first copy on 2026-07-09: stations Mobi dropped before then have no location here.

Known and left alone:

- *The map's hover label.* It still shows trips/month for every station, which understates a part-year station as above. The brief allowed only the outline and the legend line on the map.
- *The map section's description.* App.tsx says "Every active station at its true location." Three stations are now at their last listed location.
- *The overview's context line is not rendered.* `OverviewMetric.context` has not been drawn since the redesign in d2fc7c1, so "262 on Mobi's current list" is in the data but not on the page. The caption carries the off-list count.
- *docs/data-methodology.md* still describes `dim_station` as "GBFS coordinates" and is stale in other ways (102 files); not touched.
- *paper/fixes/verify_paper.py* counts `is_active AND lat IS NOT NULL`; rerun against this warehouse it would count the three recovered stations. paper/ was not touched.

## Verification

- Pipeline: `etl.py --stage conform` and `--stage model` (crosswalk, conformed trips and `fact_trips` identical; `dim_station` 315 rows, three gaining a location); `publish.py` 395.1 KB raw / 85.4 KB gzip; `quality_report.py`; `make check-artifacts` PASS, 17 of 17 ok (the record, twelve publish files, forecast.json, geo/land.json, the quality report, equity-catchments.json). forecast.json and equity-catchments.json are byte-identical to main. `station_locations.py --check`: unchanged, 265 stations.
- Not run: `scrape_manifest.py`, `download.py`, `weather_fetch.py`, `airquality_fetch.py`, `train_model.py` on its own, `geo_publish.py`, `etl.py --stage extract/clean`. Nothing was downloaded.
- Tests: pytest 153 passed (111 before; new test_station_locations.py and test_published_stations.py); Vitest 161 across 26 files (154 before); `tsc -b` clean; production build green; Playwright 20 of 20 (18 before, plus e2e/station-locations.spec.ts: `/?station=0801#map` opens Spanish Banks East with the note, and the legend shows the new line). The existing legend test in section-anchor.spec.ts did not need to change.
- Fixtures changed: test_conform.py's `env` writes `mappings/station_locations.csv` and no longer creates `data-raw/gbfs/`, so every ETL test proves the warehouse builds without the raw feed. test_quality.py's report test runs the publish views first. test_equity.py's download test feeds a one-station copy (an empty list is now refused) and points the record at a scratch file; its assertions are unchanged, and the guard test now also forbids the equity script from reading the record.
- Mutations, each in a scratch copy under /tmp and each caught:
  - `v_connector` back on the old condition: 3 tests fail (the published set differs, `build_stations` stops the run, the rule is written twice).
  - The window anchored on any activity instead of the last counted departure: 4 fail (0005, the fixture's station with only a stray return, is published).
  - `merge` overwriting `first_listed`: 2 fail.
  - download.py fetching straight to the destination again: 5 fail (each bad fetch leaves a changed raw file).
  - 40_model.sql reading the raw feed again: 17 fail and 7 error (the fixtures have no raw feed) and the reader scan fails.
  - The truncation guard removed: 2 fail.
  - stations.ts dropping `offList`: the panel test and the shared-link Explorer test fail.
  - Methodology typing 312 again: the Methodology test fails.
  - The panel keeping "Monthly trips" for an off-list station: the panel test fails.
  - The overview counting only listed stations: the generated-data test fails.
  - The freshness check, on a record with one latitude changed and on one missing 0801's row: reports the merge change and the `dim_station` differences.
- Screens checked against the production build at 1400 px and 390 px, light and dark, in all three colour modes: the open circle reads in each, hovering it opens the popup, and selecting it rings it.

## Lifecycle

Branch `feat/054-station-locations` from main at `875d7cf` → rule and history re-checked against the warehouse and git → record module, seed, download hook → ETL and publish views → pipeline rebuilt from files on disk, no downloads → site → tests, mutations, gates → commit. Not merged, pushed or deployed; the pre-merge adversarial diff review is next.
