# Spec 053 — Grade each year with a forecast trained on the years before it

## Context

The forecast on the site (pipeline/train_model.py → src/data/generated/forecast.json → WeatherModelBlock) was graded by one model, trained once on 2017 to 2024 and scored on every day since. A diagnosis found that this model could only run high, and why. Every part used here was re-checked against the warehouse on disk before anything changed.

- The model's inputs include a year counter. Decision trees cannot carry a trend past the last value they saw, so the 2017 to 2024 model predicts every later day at the 2024 level. Re-checked: its predictions for all 654 holdout days are identical whether the counter says 2024, 2025 or 2026.
- Ridership peaked in 2023 and has fallen each year since. January to October, trips per day ran 3,640 in 2023, 3,539 in 2024, 3,274 in 2025 and 3,160 in 2026. So the frozen model ran high in 21 of the 22 holdout months, 11.2% high across 2025 and 16.7% high across January to October 2026.
- The card reported 2,758 training days, 654 test days (2025-01-01 to 2026-10-31), an average miss (MAE, mean absolute error: the average size of a miss in trips a day, ignoring direction) of 590 against a baseline's 863, and R² 0.718. It did not report that the misses ran one way: the average signed error was +426 trips a day. On August to October 2026 alone the model lost to its baseline, 701 against 660.
- The baseline was a fixed table: the 2017 to 2024 average daily trips for each calendar month and day type (weekday or weekend). The site called it "seasonal-naive", a name that usually means "the same period last year".

The owner decided four things, after seeing these results:

1. Retrain the graded forecast once a year. Each holdout year is predicted by a model trained only on the years before it: 2025 by a model trained through 2024, 2026 by one trained through 2025. No day is scored by a model that saw it.
2. Roll each January by a fixed rule. A year joins training only once it is complete, and the last complete year is the one before the year of the data's last month. This is the same definition the site already uses for `lastCompleteYear` in src/data/index.ts. The year the data ends in never counts as complete, even when the data ends in December.
3. Show two yardsticks, named in plain words: the multi-year average for the month and day type, built for each scored year from the same training years its model saw, and the same month and day type last year.
4. Add a score for the last 12 complete months beside the whole-holdout score. The site also shows the average signed error.

**The grading rule changed after a bad result was seen.** The old rule produced the August to October loss, the diagnosis found the cause, and the new rule was chosen with those numbers in view. That order of events is a reason for a reader to be suspicious, so it is stated here. The new rule is the fairer test for three reasons. It grades each year with what a forecaster would have had at its start: every complete year before it, and nothing after. The old rule withheld 2025 from the model that predicted 2026, which no one using the model would do. And the yardsticks get the same treatment: the multi-year average is rebuilt each year from the same training years, and the new "same month last year" yardstick is the harder one to beat (635 against 837 over the whole holdout). The rule is fixed from here on. It is written in code (`last_complete_year`, `scoring_plan`), pinned by tests, and stated on the site.

## Changes

**1. Grading.** `pipeline/train_model.py` now fits one model per scored year. `scoring_plan()` makes one training cutoff per complete year, from the year before `TEST_SPLIT` (2024) through `last_complete_year()`. The model trained on every day up to the end of cutoff year C scores the days of year C + 1 and nothing else. With data through October 2026 that is two models: 2,758 days through 2024 scoring 351 days of 2025, and 3,109 days through 2025 scoring 303 days of 2026. The inputs, hyperparameters, seed and the rain constraint are unchanged; one `new_model()` builds every fit. Each fit is deterministic (fixed seed, and with under 10,000 rows early stopping stays off), so check-artifacts can still compare bytes.

**2. Yardsticks.** `yardstick_tables()` builds both from the scored year's training days only: the mean daily trips per month and day type over all of them, and the same mean over the training days of the year before. A scored day with no matching cell raises an error instead of guessing.

**3. Scores.** `score_window()` reports, for a calendar window, the number of scored days, the model's MAE, R² and average signed error (predicted minus actual; positive means it runs high), and each yardstick's MAE. It runs twice: over the whole holdout (2025-01-01 to the end of the last month) and over the 12 most recent complete calendar months (`last_12_months()`). Each source month is a whole month's trip file, so the data's last month counts as complete and ends the window.

**4. The rule decides the picker's year too.** The day picker's grid still comes from a separate model refit on all data, and it scores no days. Its year counter was set to the last year whose December 31 had passed in the weather-matched days; it now uses `last_complete_year()`, so the grid and the grading cannot disagree about which year is complete. Both rules give 2025 today. The grid is byte-identical to before, as are `tempBandsC`, `rainLevelsMm` and `monthMeanTempRangeC`.

**5. The model card in forecast.json.**

- Added: `evaluation` with `holdoutStart`, `lastMonth`, `lastCompleteYear`, `years` (per scored year: `year`, `trainRange`, `nTrain`, `scoredRange`, `nScored`), `holdout` and `last12Months`. Each of the last two has `range`, `n`, `model` {`mae`, `r2`, `bias`} and `yardsticks` {`multiYearAverage` {`mae`}, `sameMonthLastYear` {`mae`}}.
- Removed: `trainRange`, `testRange`, `nTrain`, `nTest`, `testMae`, `baselineMae`, `testR2`. Each described the single split.
- Renamed: `droppedDays.trainingWindow` → `beforeHoldout`, `droppedDays.holdoutWindow` → `inHoldout`. Days from 2025 on are now trained on as well as scored, so "training window" no longer named the right days. The counts are unchanged (164 and 15 of 179).
- Unchanged: `station`, `features`, `constraint`, `gridReferenceYear`, `gridFitRange`, `droppedDays.total` and `perYear`.

src/data/contracts.ts gains `ForecastScore` and `ForecastYear` and matches the new card.

**6. The ship rule.** pipeline/tests/test_weather.py kept its rule that the model must beat the baseline before it ships, over the whole holdout, and now requires it to beat both yardsticks there. The last-12-months window is reported, not gated: one bad stretch of months should be visible on the site, not quietly block a monthly data run.

**7. Tests.** In test_weather.py:

- Leakage: the real fit-and-score loop runs with a stand-in model on every day from 2017-01-01 to 2026-10-31. The stand-in's prediction for a day is the last day it was trained on, so the test checks, day by day, that the model that scored it was trained only on earlier years. It also checks that no day before 2025 is scored, that every holdout day is, and that the two models stop at 2024-12-31 and 2025-12-31.
- The complete-year rule at a year boundary: data ending in December 2026 leaves 2025 as the last complete year, and 2026 is scored but trained on by no model; data ending in January 2027 makes 2026 complete, and it joins training for the model that scores 2027. Data ending in October 2026 never trains on 2026.
- Yardsticks on a seven-day fixture computed by hand, through the real loop and `score_window` (model MAE 75, R² −0.111, signed error +25; yardsticks 28 and 40), and a missing last-year cell failing loudly.
- The 12-month window for last months October, December, January, a leap February, and one that would reach back before the holdout; and that the window counts only its own days.
- The artifact: the gate above, the years running from 2025 to the last month's year, each year's training ending before it starts, scored days summing to the holdout, and the window matching the rule.

In Vitest, src/data/generated.test.ts checks the same structure from the site's side, including that the card's `lastCompleteYear` equals the site's own `lastCompleteYear` and its `lastMonth` equals meta.json's. The WeatherModelBlock and Methodology tests check the new sentences against the artifact's numbers.

**8. Site copy.** Every number comes from forecast.json.

- WeatherModelBlock: "at 2025 network size" is now "at 2025 ridership levels"; the number of stations was flat while the yearly level moved. The model card now says how the grading works, gives each year's training days, the whole-holdout average miss, signed error and R², both yardsticks in plain words, and the last-12-months scores. A second paragraph keeps the disclosure that the picker's numbers come from a separate model refit on all data, and says it is not the one graded.
- App.tsx: the forecast section's description said "trained on 2017–2024 and tested on everything since". It now says each year since 2025 is predicted by a version trained only on earlier years, and that the picker uses one refit on all data.
- Methodology: the inputs sentence named five inputs. It now names all eight: day of week, a weekend flag, the month as two numbers on a circle, mean temperature, precipitation, a year counter and a BC-holiday flag. A new paragraph states the grading, why yearly retraining matters, the complete-year rule with this data's years, both yardsticks, the ship rule, and that the 12-month score is not a pass or fail test. "Days lacking Environment Canada precipitation" is now "weather": a day drops when its temperature or its precipitation is missing. The "2017–2024 fitting window" split is now "before 2025" and "since", and "most in 2020" is now "117 of them in 2020", from the artifact.
- Methodology, air quality: the PM2.5 sentence read the old `testRange` and said PM2.5 "did not improve the model". See the next item; it now says PM2.5 "did not clearly improve the forecast".

**9. PM2.5, rerun.** `train_model.py --evaluate-pm25` read the removed card fields, so it now grades both models the same way as the card. Spec 045 rejected PM2.5 under the old grading (on data through June 2026: MAE 549 without, 552 with). On today's data the old grading still rejects it (589 without, 599 with). Under the yearly grading the result is mixed. On the 644 holdout days that have a PM2.5 reading, it makes 2025 worse (550 → 558) and 2026 better (424 → 397), and the whole holdout slightly better (493 → 485, R² 0.788 → 0.795). By the letter of spec 045's gate, which compares against the committed card (487, 0.792), it would now pass narrowly. It was not added: this spec keeps the inputs as they are. The site sentence was changed so it stays true under both gradings, and spec 045's result now points here.

**10. Other files.** README.md and pipeline/README.md state no forecast numbers or scheme, so they are unchanged. paper/ is excluded from git locally; its verifier, paper/fixes/verify_paper.py, read the removed card fields and would have stopped with a KeyError, so it was pointed at `evaluation.holdout` there. Its four forecast checks failed before this change (the paper still says 553, 898, 0.75 and 532 days) and fail now; the paper text was not touched.

### Old and new, side by side

The same 654 holdout days and the same model settings. "Old" is the single model trained through 2024 with the fixed 2017 to 2024 table. "New" is the yearly retrain with yardsticks built per year. 2025 is scored by the same model under both rules, so every difference comes from 2026. The old card reported only the first block's model MAE, R² and multi-year average; the other old figures were computed for this note.

| Window | | Model MAE | R² | Signed error | Multi-year average MAE | Same month last year MAE |
|---|---|---|---|---|---|---|
| Whole holdout, Jan 2025 to Oct 2026 (654 days) | old | 590 | 0.718 | +426 | 863 | 635 |
| | new | 487 | 0.792 | +271 | 837 | 635 |
| Last 12 months, Nov 2025 to Oct 2026 (360 days) | old | 581 | 0.667 | +462 | 790 | 589 |
| | new | 395 | 0.825 | +180 | 744 | 589 |
| Aug to Oct 2026 (91 days) | old | 701 | 0.262 | +561 | 660 | 535 |
| | new | 363 | 0.745 | +109 | 629 | 535 |

The "same month last year" yardstick does not depend on the rule, so its column repeats. January to October 2026 alone goes from 631 to 410 (signed error +527 → +191).

### Tried and rejected

The diagnosis tried three ways to give the model a recent level instead of the year counter, each scored under the old single split. All three did worse than the frozen model and much worse than the yearly retrain (whole-holdout MAE, rerun here on the warehouse on disk with identical results):

- the mean daily trips over the 365 days ending a month before each day, in place of the year counter: 727;
- the same level, predicting trips as a share of it and multiplying back: 706;
- the same, with the level lagged a full year: 670.

It also scored dropping the year counter (695, running low by 599 a day) and training on 2022 to 2024 only without it (528). Neither was adopted. No input was added.

### Not established

- *Whether a yearly update is enough when the level moves within a year.* A model retrained in January carries last year's level all year. It still runs high: by 271 a day across the holdout, 191 across January to October 2026, and in 18 of 22 months.
- *May and July 2026 still run several hundred trips a day high.* Confirmed: May by 696 a day (19%) and July by 609 (14%); April by 292. June (+116) and August (−53) are close. Whether this is a level the model cannot know or a weather pattern it misreads is not known.
- *How much the improvement rests on.* 2025 is scored identically under both rules, so the gain comes from one scored year, 2026. The 12-month window mixes the two models: November and December 2025 come from the 2024 model.
- *The picker's model is not graded.* It is refit on all data and scores no days. Its numbers are only as good as the graded models suggest.
- *The December case.* By the fixed rule a year that ends in December data does not join training until January's file lands, so for one monthly run a complete year waits. This is deliberate: it keeps one definition across the site.
- *PM2.5 under the new grading.* Mixed, and narrowly over spec 045's bar. Whether to add it is a decision for its own spec.

## Verification

- Pipeline: `train_model.py` alone, exit 0, forecast.json 5.6 KB. Only the model card changed; the grid and its axes are byte-identical. `make check-artifacts` PASS, 16 of 16 ok.
- Tests and gates: pytest 110 passed (99 plus 11 new test cases); Vitest 154 tests across 26 files (151 plus 3); `tsc -b` clean; production build green; Playwright 18 of 18.
- Leakage test against broken code, in a scratch copy of pipeline/ under /tmp: training each model on its scored year as well (`d.year <= cutoff + 1`) fails it ("2025-01-01 was scored by a model trained through 2025-12-31"); scoring the cutoff year itself fails it ("2024-01-01 is before the holdout but was scored"); fitting every model on all days fails it ("2025-01-01 was scored by a model trained through 2026-10-31"). The unmodified copy passes. Also by mutation: counting the final year as complete fails the rule test; a yardstick reading two years back fails the fixture; a window one month short fails the window tests. Counting the final year as complete does not change any scoring plan, because the extra model would score a year with no data yet, so the boundary tests on the plan pass under it; the rule's own test is what catches it.
- Visual: the forecast section and the Methodology paragraph at 390 px and 1280 px, light and dark. No horizontal scroll and no element past the viewport edge.
- Not run: `scrape_manifest.py`, `download.py`, `etl.py`, `weather_fetch.py`, `airquality_fetch.py`.

## Lifecycle

Branch `feat/053-forecast-yearly-retrain` from main at `b29e956` → diagnosis re-checked on the warehouse on disk → yearly grading, yardsticks and tests (the leakage test fails on three broken versions) → `train_model.py` alone → site copy → gates green → commit. Pre-merge adversarial diff review: not yet run.
