# Spec 057 — The leisure rule knows Spanish Banks

## Context

The purpose chapter, the map's leisure mode and the map's hover popup use a published scoring rule (spec 031). A trip earns points for a same-station round trip (+3), a weekend (+1), a departure from 10:00 to 15:59 (+1), over 20 minutes (+1) or over 40 (+2), a detour above 1.8x (+1), and a destination endpoint (+2). Four points makes it leisure. The destination points come from one regular expression in `v_trip_purpose` (pipeline/sql/50_publish.sql), matched case-sensitively against both station names as the trip files carry them:

```
Stanley Park|Seawall|Beach|English Bay|Vanier Park|Aquatic Centre
```

A review of another change noticed that 0801 Spanish Banks East is a beach whose name lacks "Beach". The rule scored it as an ordinary dock. Over the trailing 12 months (2025-11 to 2026-10), 5,064 classified trips start or end there. 954 of them already earned the points through the other end (Jericho Beach, Kitsilano Beach Park), and 832 (16.4%) were leisure. Its own departures ran 20.3% leisure. Alma & Point Grey → Spanish Banks East: 110 trips, 4 leisure.

The check that followed read every name the trip files carry for the 265 stations with trips in the window, with and without the ID prefix and including older names of the same ID: 582 ID-and-name pairs. The pattern matches 41 of them, at 21 IDs. Two of those match only through names gone before the window: 0044 Richards & Beach (2018) and 0143 South False Creek Seawall (to March 2024, now Charleson Park). So 19 stations earn the points today. The other 541 pairs were read by hand for names that denote a beach, the seawall or a waterfront path, or a destination park.

A name was added only if both held: (a) the name itself says beach or seawall destination, not a park that works as a neighbourhood dock or a street that happens to be near water; and (b) the station's own departures look like the 19 matched stations. The comparison, on departures in the window:

| Group | Departures | Weekend | 10:00–15:59 | Round trip | Jun–Aug | Dec–Feb | Leisure |
|---|---|---|---|---|---|---|---|
| Matched (19 stations) | 168,042 | 34.8% | 44.8% | 16.9% | 48.3% | 8.6% | 61.5% |
| Unmatched (246) | 893,424 | 26.5% | 34.6% | 3.6% | 36.4% | 14.5% | 9.7% |
| Network | 1,061,466 | 27.8% | 36.2% | 5.7% | 38.3% | 13.5% | 17.9% |

Round trip here means the same station ID at both ends. Within the matched group the ranges are wide: weekend 28.8 to 40.3%, midday 31.7 to 59.6%, round trip 3.5 to 37.2%, June to August 23.4 to 57.2%. The Beach Avenue and seawall corners sit at the low end (Ontario & Seawall: 29.4% weekend, 3.8% round trip).

Every candidate considered, with its departures in the window:

| Station | What the name denotes | Weekend | Midday | Round trip | Jun–Aug | Leisure before | Decision |
|---|---|---|---|---|---|---|---|
| 0801 Spanish Banks East (earlier "Spanish Banks 1PM - 7PM", "Spanish Banks East - Removed for the season") | A beach | 34.4% | 32.2% | 9.0% | 72.9% | 20.3% | **Added** |
| 0143 Charleson Park (named South False Creek Seawall until March 2024) | A park; the seawall name went in the rename | 27.8% | 35.8% | 3.8% | 41.0% | 9.7% | Out: a park name, and a network-level pattern |
| 0136 David Lam Park (earlier "David Lam Park - West") | A park on the False Creek seawall | 34.6% | 40.6% | 6.9% | 43.1% | 22.7% | Out: a park name; between the two groups. The test's near-miss |
| 0148 Creekside Park North | A park at the east end of False Creek | 33.1% | 35.8% | 5.1% | 32.2% | 14.1% | Out: a park name; ordinary pattern |
| 0278 15th & Victoria (Trout Lake) | A street corner, the park in brackets | 33.2% | 31.9% | 14.3% | 39.0% | 17.3% | Out: a street name and a neighbourhood park |
| 0643 Callister Park - Fan Fest | A temporary event dock, June 10 to July 21, 2026 | 53.1% | 32.6% | 5.9% | 100% | 9.4% | Out: an event, not a destination |
| 2117 Totem Park, 2167 Acadia Park | UBC residences | 22.9%, 20.0% | 34.3%, 38.8% | 5.5%, 11.9% | 10.1%, 27.9% | 5.1%, 12.4% | Out: housing, not parks |
| 0010 Stamps Landing (earlier "Stamp's Landing") | Housing and a ferry dock on the seawall | 31.1% | 33.7% | 2.9% | 40.7% | 10.6% | Out: not a beach or seawall name; ordinary pattern |
| 0014 Canada Place | A landmark at the seawall's east end, beside Waterfront Station | 28.8% | 40.9% | 10.1% | 42.6% | 34.7% | Out: not a beach or seawall name; network-level weekend share |
| 0189 Granville Island | A market and arts destination | 34.2% | 38.9% | 3.7% | 45.6% | 17.6% | Out: not a beach or seawall name |
| 0193 Science World | A museum by the seawall, beside a SkyTrain station | 24.3% | 32.4% | 2.7% | 30.6% | 9.4% | Out: on both tests |
| 0035 Coal Harbour Community Centre (named "Hastings & Broughton" until August 2026: 2,416 of its 3,960 departures in the window) | A community centre on the Coal Harbour seawall | 32.6% | 47.8% | 10.2% | 41.7% | 42.4% | Out: not a beach or seawall name |
| 0152 Arbutus Greenway & 14th, 0153 Arbutus Greenway & Fir | An inland rail-trail path | 32.0%, 24.0% | 32.6%, 34.0% | 1.5%, 4.2% | 41.5%, 38.0% | 5.8%, 9.1% | Out: a path, not waterfront; ordinary pattern |
| 0181 Denman & Bayshore, 0200 Cardero & Bayshore | Street corners at Coal Harbour and the Stanley Park entrance | 36.8%, 33.3% | 50.5%, 44.7% | 24.7%, 11.5% | 46.9%, 44.5% | 64.0%, 42.3% | Out: street names |
| 0031 Morton & Denman | A street corner at English Bay | 38.5% | 39.3% | 16.9% | 49.4% | 38.5% | Out: a street name |
| 0017 Marinaside & Davie, 0057 Marinaside & Cooperage | Street corners on the Yaletown seawall | 31.4%, 31.3% | 39.3%, 33.3% | 4.7%, 4.3% | 41.0%, 41.7% | 18.8%, 13.4% | Out: street names |
| 0092 Chilco & Barclay, 0093 Chilco & Robson | Street corners by Lost Lagoon | 29.1%, 32.8% | 35.5%, 43.9% | 6.8%, 8.6% | 38.5%, 43.1% | 17.3%, 32.1% | Out: street names |
| 0410 Alma & Point Grey, 0440 Point Grey & Blenheim, 0450 Point Grey & Bayswater, 0065 Cypress & Cornwall, 0460 Trafalgar & Cornwall, 0470 Balsam & Cornwall | Street corners near Kitsilano and Jericho beaches | 27.4 to 38.3% | 30.4 to 37.9% | 2.5 to 6.1% | 39.8 to 53.1% | 10.1 to 17.5% | Out: street names |
| 0144 Wylie & 2nd, 0319 Pacific & Rolston, 0054 Expo & Carrall | Street corners near False Creek | 26.0 to 31.4% | 31.7 to 39.9% | 1.7 to 3.9% | 15.5 to 49.4% | 5.2 to 10.4% | Out: street names |

Spanish Banks East passes both tests. Its weekend share (34.4%) matches the matched group's (34.8%). Its round-trip share (9.0%) is above the network's (5.7%) and inside the matched range. Its season is the strongest of any station: Mobi runs it only from late April to September, so it has departures in six months of the window (April 6, May 351, June 472, July 584, August 664, September 281) and none from December to February. Its midday share (32.2%) is below the network's because its riders leave late: 1,210 of its 2,358 departures (51%) leave from 17:00 to 21:59. No other name in the list says beach or seawall, so Spanish Banks is the only addition.

## Changes

**1. The pattern.** One alternative is added in `v_trip_purpose`:

```
before: Stanley Park|Seawall|Beach|English Bay|Vanier Park|Aquatic Centre
after:  Stanley Park|Seawall|Beach|English Bay|Vanier Park|Aquatic Centre|Spanish Banks
```

It matches all three names the trip files have carried for 0801. The weights and the threshold are unchanged. The pattern exists only there: no other SQL, Python, TypeScript or doc file carries a copy or lists its names. The signal is described as a "seawall-adjacent endpoint" in pipeline/publish.py (which feeds `purpose.definition` in ebike.json), src/components/Methodology.tsx and spec 031, with the variant "seawall endpoints" in src/components/Explorer.tsx; all are unchanged. That label was already loose: the seawall ends at Kitsilano Beach Park, so Jericho Beach, long in the pattern, is west of it, and Spanish Banks East is 1.8 km further along the same shore. "Beach or seawall endpoint" would be more exact and would mean republishing a definition string; left as it is. A comment above the view says how the match works and that this is the only copy.

**2. Test.** pipeline/tests/test_purpose.py gains one test. Three Saturday rides of 25 minutes leave at 13:00, two of them from 0001 and, after the review, one from Spanish Banks East back to 0001, each worth 3 points before the destination (weekend, midday, over 20 minutes). One ends at 0801 Spanish Banks East, the other at 0136 David Lam Park, both at their real coordinates, with odometer readings that keep each detour near 1.2x. Both Spanish Banks rides must score 5, the David Lam Park ride 3, and 0801's own share, counted on its departures, must be 100%. The three existing tests are unchanged.

**3. Effect.** The overall share goes from 17.92% to 18.08% (+0.16 points); ebike.json publishes 17.9 → 18.1. Classified trips stay at 1,061,466. Leisure trips go from 190,191 to 191,876 (+1,685), and trips earning the destination points from 262,379 to 266,489 (+4,110). Trips touching 0801 go from 832 to 2,517 leisure of 5,064 (16.4% → 49.7%); Alma & Point Grey → Spanish Banks East from 4 to 36 of 110.

115 of the 265 stations' `leisureSharePct` move, all up. Six move by more than a point:

| Station | Before | After |
|---|---|---|
| 0801 Spanish Banks East | 20.3% | 52.2% |
| 0450 Point Grey & Bayswater | 13.7% | 15.6% |
| 0410 Alma & Point Grey | 16.4% | 17.9% |
| 0460 Trafalgar & Cornwall | 17.5% | 18.9% |
| 0440 Point Grey & Blenheim | 13.2% | 14.5% |
| 0470 Balsam & Cornwall | 13.6% | 14.7% |

The other 109 move by 0.1 to 1.0 points. Majority-leisure stations go from 9 to 10: Spanish Banks East joins, and no other station crosses 50% either way. Both limits set for this change hold: under 0.5 points overall, and no flip outside the added name.

**4. Artifacts.** ebike.json: `purpose.leisureSharePct` 17.9 → 18.1; `classifiedTrips`, `definition` and the e-bike comparison are unchanged. stations.json: `leisureSharePct` at the 115 stations above and nothing else; the station list and order are unchanged. publish rewrote meta.json with the new UTC date in `generatedAt` and nothing else; the committed copy was kept, as in spec 056, since the freshness gate ignores that field. Every other generated file is byte-identical to main, forecast.json, airquality.json and opportunities.json among them, and so is docs/data/equity-catchments.json.

**5. Site copy.** The purpose caption reads the same: "about 18% of the last year's rides are leisure", "Stanley Park - Totem Poles runs 95% leisure while 10th & Cambie runs 2%" (10th & Cambie moves 2.2 → 2.3). The chart shows ten blue bars instead of nine, with Spanish Banks East ninth at 52.2%, between Stanley Park - Third Beach Parking Lot (52.8%) and Aquatic Centre (50.6%). The methodology, the explorer's note and README.md state no share and name no station by leisure rank, so nothing there changes. Spec 031's findings (about 17%, Heather & 10th at 2.2%) record the figures when it shipped and are left as history.

What is not established, and what the rule still gets wrong:

- *It is still a heuristic.* No trip carries its purpose. The rule ranks stations; it does not say why anyone rode.
- *"Beach" matches Beach Avenue.* Davie & Beach, Beach & Hornby, Beach & Seymour, Beach & Cardero, Beach & Broughton and Chilco & Beach earn the points from the street name. 56,363 trips in the window earn them only through one of those corners. The corners sit along English Bay and False Creek, so the points land near where the rule means them to, but by spelling.
- *A rename moves a station in or out.* 0143 lost the points in April 2024 when South False Creek Seawall became Charleson Park. Its pattern now looks like an ordinary dock's, so it stays out, but the next rename anywhere will move the rule without a code change.
- *Water-side street corners score like any dock.* Denman & Bayshore runs 64.0% leisure without the points, and Morton & Denman, at English Bay, 38.6%.
- *The midday window misses evening beach rides.* Half of Spanish Banks East's departures leave from 17:00 to 21:59.
- *Round trips compare names, not IDs.* 108 of the 60,244 same-ID trips in the window carry two spellings of the station and miss the +3.
- *A remote station's rides are long.* 63.4% of Spanish Banks East's departures run over 20 minutes (Jericho Beach 41.8%, Kitsilano Beach Park 43.2%) because the nearest other dock is 1.3 km away; that point lifts it to 52.2% against their 43.3% and 46.9%. The season does not: over May to September alone they run 38.7% and 44.4%. It sits 51 trips above the 50% line that colours a bar blue (1,230 of 2,358 against 1,179 needed), and its July (46.7%) and August (48.3%) are under it, so expect the count of blue bars to move between 10 and 9 on refreshes. No copy states that count. These figures are the review's.
- *Names already in the pattern were not re-tested.* Vanier Park is a park name with a weaker profile than the rejected David Lam Park (round trips 4.0% against 6.9%), and `English Bay` matches no station name in any trip file. Both predate this change and stay.
- *The match is by exact spelling.* It is case-sensitive with one plain space. No name for 0801 varies that way today, though other station names in the files carry a double or non-breaking space.

## Fixes from the pre-merge diff review

The review reproduced every number and read all 418 ID-and-name combinations the trip files have ever carried: no name outside 0801 says beach or seawall and goes unmatched, and no rejected candidate passes the name test. It found:

- *The new test only exercised the return side.* Changing the view to look at the return station's name alone left every purpose test passing, and a station's published share is counted on its departures, which was the untested side. The test now has a ride that departs from Spanish Banks and asserts the station's share. It fails on a return-only rule and on a departure-only rule.
- *The new SQL comment contradicted this write-up.* It said only names that themselves say beach or seawall match. "Beach" also matches six Beach Avenue street corners (56,363 trips). The comment now says so.
- *Errors in this write-up:* the station panel does not show leisure share (the map's hover popup does); 0035's two names were a rename, not two names at once; Morton & Denman's share was the before figure; 0440 Point Grey & Blenheim, one of the six largest movers, was missing from the candidate table; the list of places that describe the signal was incomplete; and the note about Spanish Banks East's 52.2% blamed its short season when the cause is its long rides. All corrected above.

Decided and left as they are: the "seawall-adjacent endpoint" wording, the exact-spelling match, and the unused `English Bay` alternative.

## Verification

- Facts first, from a read-only connection to data-warehouse/mobi.duckdb before any change: the 0801 figures, the 582 name pairs, and the group and candidate profiles above. The before and after shares were computed from the same connection with the pattern as a parameter, then matched by the published artifacts.
- Pipeline: `publish.py` 395.2 KB raw / 85.4 KB gzip; `make check-artifacts` PASS, 17 of 17 ok. `quality_report.py` does not read the purpose views and was not rerun; check-artifacts regenerates docs/data-quality-report.md and it matches.
- Gates, one at a time, rerun after the review's fixes: pytest 244 passed (243 plus the new test); Vitest 183 across 29 files; `tsc -b` clean; production build green; Playwright 25 of 25; `make check-artifacts` PASS.
- Mutation, in a scratch copy of pipeline/ under /tmp: with the old pattern the new test fails at `assert 3 == 5` and the other three pass. With `|Park` appended to the new pattern it fails at `assert 5 == 3`.
- Not run: `scrape_manifest.py`, `download.py`, `etl.py`, `weather_fetch.py`, `airquality_fetch.py`, `train_model.py`. The change lives in the publish views, so the warehouse tables were not rebuilt.

## Lifecycle

Branch `fix/057-leisure-destinations` from main at `0f7656c` → facts from a read-only warehouse connection → candidates read and profiled → effect sized under the limits → pattern and test (the test fails on the old pattern) → publish → gates green → commit → adversarial diff review → fixes above → gates rerun → merge → push → deploy.
