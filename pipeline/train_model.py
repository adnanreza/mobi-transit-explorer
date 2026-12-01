"""Train the daily-ridership weather model and publish forecast.json.

Daily countable trips ~ gradient-boosted trees over calendar + weather
features, with a monotonic constraint that more rain can never predict more
trips.

Grading (spec 053): every day from TEST_SPLIT on is scored, one calendar year
at a time, by a model trained only on the complete years before that year.
2025 is scored by a model trained through 2024, 2026 by one trained through
2025, and so on. A year joins training only once it is complete, by the fixed
rule in last_complete_year(). Two yardsticks are scored on the same days: the
multi-year average for the month and day type over that year's training days,
and the same month and day type last year. The card reports the whole holdout
and the last 12 complete months.

The day picker is fed by a separate model refit on all data and published as
a precomputed prediction grid, so the browser needs no ML runtime.

Usage: python pipeline/train_model.py
"""

from __future__ import annotations

import argparse
import calendar
import csv
import json
import sys
from datetime import date, timedelta
from typing import Callable

import duckdb
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_absolute_error, r2_score

import common

WEATHER_DIR = common.DATA_RAW / "weather"
OUT = common.REPO_ROOT / "src" / "data" / "generated" / "forecast.json"
WAREHOUSE = common.REPO_ROOT / "data-warehouse" / "mobi.duckdb"
# First scored day. The holdout is every day from here to the end of the
# data, and it starts on January 1 so it splits into whole calendar years.
TEST_SPLIT = date(2025, 1, 1)
# EC ambient means for Vancouver top out near 26C; a 30C band would be pure
# extrapolation (and produced a byte-identical duplicate of the 26C column).
TEMP_BANDS_C = [-2, 2, 6, 10, 14, 18, 22, 26]
RAIN_LEVELS_MM = [0, 2, 10, 25]
# feature order matters: monotonic_cst is positional
FEATURES = ["dow", "is_weekend", "month_sin", "month_cos", "temp", "precip", "year_index", "is_holiday"]
MONOTONIC = [0, 0, 0, 0, 0, -1, 0, 0]  # precip: never predicts more trips


def new_model(monotonic: list[int] = MONOTONIC) -> HistGradientBoostingRegressor:
    """The one model configuration, for every yearly fit and the grid refit.

    Fixed seed; with under 10,000 rows early stopping stays off, so a fit is
    deterministic and check-artifacts can compare bytes.
    """
    return HistGradientBoostingRegressor(
        monotonic_cst=monotonic, random_state=42, max_iter=300
    )


# --- the grading rule (spec 053) -------------------------------------------


def last_complete_year(last_month: str) -> int:
    """The last calendar year that counts as complete, for a last month "YYYY-MM".

    The fixed rule: it is the year before the year of the data's last month.
    The year the data ends in never counts as complete, even when the data
    ends in December; it joins training when the next January's trip file
    lands. This is the same definition as lastCompleteYear in
    src/data/index.ts.
    """
    return int(last_month[:4]) - 1


def month_end(month: str) -> date:
    """Last day of a "YYYY-MM" month."""
    year, mon = int(month[:4]), int(month[5:7])
    return date(year, mon, calendar.monthrange(year, mon)[1])


def last_12_months(last_month: str) -> tuple[date, date]:
    """First and last day of the 12 most recent complete calendar months.

    Each source month is a whole month's trip file, so the data's last month
    counts as complete and ends the window. The window never starts before
    TEST_SPLIT: it is a slice of the holdout.
    """
    year, mon = int(last_month[:4]), int(last_month[5:7])
    start_year, start_mon = (year, mon - 11) if mon == 12 else (year - 1, mon + 1)
    return max(date(start_year, start_mon, 1), TEST_SPLIT), month_end(last_month)


def scoring_plan(days: list[date], last_month: str) -> list[dict]:
    """Which days each yearly model trains on, and which days it scores.

    One model per training cutoff, from the year before TEST_SPLIT through
    last_complete_year(last_month). The model trained on every day up to the
    end of cutoff year C scores the days of year C + 1 and nothing else, so no
    day is scored by a model that saw it, and an incomplete year is never
    trained on. Returns [{"year", "train": [indices], "score": [indices]}].
    """
    if (TEST_SPLIT.month, TEST_SPLIT.day) != (1, 1):
        raise ValueError("TEST_SPLIT must be a January 1: the holdout is graded in whole years")
    end = month_end(last_month)
    plan = []
    for cutoff in range(TEST_SPLIT.year - 1, last_complete_year(last_month) + 1):
        train = [i for i, d in enumerate(days) if d.year <= cutoff]
        score = [i for i, d in enumerate(days) if d.year == cutoff + 1 and d <= end]
        if not train:
            raise ValueError(f"no training days through {cutoff}")
        if score:
            plan.append({"year": cutoff + 1, "train": train, "score": score})
    return plan


def day_type_key(day: date) -> tuple[int, bool]:
    """(month, is weekend): the cell both yardsticks average over."""
    return (day.month, day.weekday() >= 5)


def yardstick_tables(
    days: list[date], y: np.ndarray, train: list[int], year: int
) -> tuple[dict, dict]:
    """The two yardsticks for scored year `year`, from its training days only.

    multi-year average: mean daily trips per (month, weekday/weekend) over
    every training day, the same days that year's model was fit on.
    same month last year: the same mean over the training days of year - 1.
    """
    every: dict[tuple[int, bool], list[float]] = {}
    last: dict[tuple[int, bool], list[float]] = {}
    for i in train:
        key = day_type_key(days[i])
        every.setdefault(key, []).append(float(y[i]))
        if days[i].year == year - 1:
            last.setdefault(key, []).append(float(y[i]))
    return (
        {k: float(np.mean(v)) for k, v in every.items()},
        {k: float(np.mean(v)) for k, v in last.items()},
    )


def _lookup(table: dict, day: date, name: str) -> float:
    key = day_type_key(day)
    if key not in table:
        raise ValueError(f"{name} has no training days for {key}, needed by {day}")
    return table[key]


def rolling_yearly_eval(
    days: list[date],
    X: np.ndarray,
    y: np.ndarray,
    last_month: str,
    make_model: Callable[[], object] = new_model,
) -> dict:
    """Fit one model per scored year and score it, with both yardsticks.

    Returns per-year records ("years") and arrays aligned with `days`: the
    model's prediction ("pred"), the multi-year average ("average") and the
    same-month-last-year value ("lastYear"), NaN on days nothing scored.
    """
    pred = np.full(len(days), np.nan)
    average = np.full(len(days), np.nan)
    last_year = np.full(len(days), np.nan)
    years = []
    for step in scoring_plan(days, last_month):
        train, score = step["train"], step["score"]
        model = make_model()
        model.fit(X[train], y[train])
        pred[score] = model.predict(X[score])
        every, last = yardstick_tables(days, y, train, step["year"])
        average[score] = [_lookup(every, days[i], "multi-year average") for i in score]
        last_year[score] = [_lookup(last, days[i], "same month last year") for i in score]
        years.append({
            "year": step["year"],
            "trainRange": f"{days[train[0]]} to {days[train[-1]]}",
            "nTrain": len(train),
            "scoredRange": f"{days[score[0]]} to {days[score[-1]]}",
            "nScored": len(score),
        })
    return {"years": years, "pred": pred, "average": average, "lastYear": last_year}


def score_window(
    days: list[date], y: np.ndarray, result: dict, start: date, end: date
) -> dict:
    """Model and yardstick scores over the scored days between start and end.

    mae: mean absolute error, the average size of a miss in trips a day.
    bias: mean of (predicted - actual); positive means the model runs high.
    """
    mask = np.array([start <= d <= end for d in days]) & ~np.isnan(result["pred"])
    actual, pred = y[mask], result["pred"][mask]
    return {
        "range": f"{start} to {end}",
        "n": int(mask.sum()),
        "model": {
            "mae": round(float(mean_absolute_error(actual, pred))),
            "r2": round(float(r2_score(actual, pred)), 3),
            "bias": round(float(np.mean(pred - actual))),
        },
        "yardsticks": {
            "multiYearAverage": {
                "mae": round(float(mean_absolute_error(actual, result["average"][mask])))
            },
            "sameMonthLastYear": {
                "mae": round(float(mean_absolute_error(actual, result["lastYear"][mask])))
            },
        },
    }


def nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    d = date(year, month, 1)
    offset = (weekday - d.weekday()) % 7
    return d + timedelta(days=offset + 7 * (n - 1))


def bc_holidays(year: int) -> set[date]:
    """BC statutory holidays (fixed rules; Easter via computus)."""
    a, b, c = year % 19, year // 100, year % 100
    d_, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d_ - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    easter = date(year, (h + l - 7 * m + 114) // 31, ((h + l - 7 * m + 114) % 31) + 1)
    days = {
        date(year, 1, 1),
        nth_weekday(year, 2, 0, 3),  # Family Day: 3rd Monday of Feb
        easter - timedelta(days=2),  # Good Friday
        date(year, 7, 1),
        nth_weekday(year, 8, 0, 1),  # BC Day
        nth_weekday(year, 9, 0, 1),  # Labour Day
        nth_weekday(year, 10, 0, 2),  # Thanksgiving
        date(year, 11, 11),
        date(year, 12, 25),
        date(year, 12, 26),
    }
    # Victoria Day: Monday preceding May 25
    may24 = date(year, 5, 24)
    days.add(may24 - timedelta(days=(may24.weekday() or 7) - 0) if may24.weekday() != 0 else may24)
    if year >= 2021:
        days.add(date(year, 9, 30))  # Truth and Reconciliation
    return days


def load_weather() -> dict[date, tuple[float, float]]:
    out: dict[date, tuple[float, float]] = {}
    for path in sorted(WEATHER_DIR.glob("ec-*.csv")):
        for row in csv.DictReader(path.open(encoding="utf-8-sig")):
            temp, precip = row.get("Mean Temp (°C)"), row.get("Total Precip (mm)")
            if temp and precip:
                out[date.fromisoformat(row["Date/Time"])] = (float(temp), float(precip))
    return out


def load_pm25() -> dict[date, float]:
    """Daily mean PM2.5 at Vancouver Clark Drive from the spec-045 fetch.

    Days need most of their hours (>= 18) for an honest mean, matching the
    warehouse rule in v_pm25_daily.
    """
    agg: dict[date, list[float]] = {}
    for path in sorted((common.DATA_RAW / "airquality").glob("pm25-*.csv")):
        for row in csv.DictReader(path.open(encoding="utf-8")):
            if row["station_name"] != "Vancouver Clark Drive":
                continue
            agg.setdefault(date.fromisoformat(row["obs_date"]), []).append(
                float(row["raw_value"])
            )
    return {d: sum(v) / len(v) for d, v in agg.items() if len(v) >= 18}


def evaluate_pm25(weather, trips, holidays, last_month: str) -> int:
    """Spec 045 model gate: does daily-mean PM2.5 earn a place in FEATURES?

    Both models are fit on the SAME day pool (days with weather AND PM2.5) so
    the comparison is fair, and graded the same way as the published card
    (one model per scored year, trained on the years before it); the
    committed card's holdout scores are printed for context. This run writes
    nothing; the gate decision is recorded in the spec and, only if it
    passes, FEATURES changes in a follow-up.
    """
    pm25 = load_pm25()
    days = sorted(d for d in trips if d in weather and d in pm25)
    if not days:
        print("no overlapping days with PM2.5; run airquality_fetch.py first", file=sys.stderr)
        return 1
    X_base = np.array([featurize(d, *weather[d], holidays) for d in days])
    X_pm = np.array(
        [featurize(d, *weather[d], holidays) + [pm25[d]] for d in days]
    )
    y = np.array([trips[d] for d in days])

    results = {}
    n_scored = 0
    for label, X, mono in (
        ("base", X_base, MONOTONIC),
        ("base+pm25", X_pm, MONOTONIC + [0]),
    ):
        result = rolling_yearly_eval(
            days, X, y, last_month, make_model=lambda mono=mono: new_model(mono)
        )
        scored = ~np.isnan(result["pred"])
        n_scored = int(scored.sum())
        results[label] = {
            "mae": round(float(mean_absolute_error(y[scored], result["pred"][scored]))),
            "r2": round(float(r2_score(y[scored], result["pred"][scored])), 3),
        }
    committed = json.loads(OUT.read_text())["modelCard"]["evaluation"]["holdout"]["model"]
    print(json.dumps({
        "dayPool": {"n": len(days), "nScored": n_scored},
        "restrictedPool": results,
        "committedCard": {"mae": committed["mae"], "r2": committed["r2"]},
        "gate": "ship pm25 only if base+pm25 beats base on this pool AND meets "
                "the committed thresholds",
    }, indent=2))
    return 0


def load_last_month(con) -> str:
    """The data's last source month, "YYYY-MM" (the 2017 workbook is "2017")."""
    return con.execute(
        "SELECT max(source_period) FROM fact_trips WHERE source_period <> '2017'"
    ).fetchone()[0]


def load_daily_trips(con) -> dict[date, int]:
    last_month = load_last_month(con)
    rows = con.execute(
        f"""SELECT date_key, count(*) FROM fact_trips f
            LEFT JOIN dim_membership m USING (membership_raw)
            WHERE coalesce(m.membership_group, 'Unknown') <> 'Operations'
              AND trip_month <= '{last_month}'
              AND NOT list_has_any(quality_flags,
                    ['round_trip_false_start', 'zero_duration', 'negative_duration',
                     'misdated_source'])
            GROUP BY 1"""
    ).fetchall()
    return {r[0]: r[1] for r in rows}


def featurize(day: date, temp: float, precip: float, holidays: set[date]) -> list[float]:
    return [
        day.weekday(),
        1.0 if day.weekday() >= 5 else 0.0,
        np.sin(2 * np.pi * day.month / 12),
        np.cos(2 * np.pi * day.month / 12),
        temp,
        precip,
        day.year - 2017,
        1.0 if day in holidays else 0.0,
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--evaluate-pm25",
        action="store_true",
        help="spec-045 gate: compare the model with and without daily PM2.5; writes nothing",
    )
    args = parser.parse_args()

    con = duckdb.connect(str(WAREHOUSE), read_only=True)
    weather = load_weather()
    trips = load_daily_trips(con)
    holidays: set[date] = set()
    for year in range(2017, max(d.year for d in trips) + 1):
        holidays |= bc_holidays(year)

    last_month = load_last_month(con)
    if args.evaluate_pm25:
        return evaluate_pm25(weather, trips, holidays, last_month)

    days = sorted(d for d in trips if d in weather)

    # Dropped-days breakdown: trip days with no usable EC weather record.
    # load_weather keeps a day only when it has BOTH a mean temperature and a
    # precipitation total, so a day is dropped when either is missing.
    trip_days = set(trips.keys())
    weather_days = set(weather.keys())
    no_weather = sorted(d for d in trip_days if d not in weather_days)
    missing_precip = sorted(
        d for d in trip_days if d in weather_days and weather[d][1] != weather[d][1]
    )  # NaN precip (shouldn't occur after load_weather filters, but surface if it does)
    dropped_days_list = no_weather + missing_precip
    dropped_total = len(dropped_days_list)
    by_year: dict[int, int] = {}
    for d in dropped_days_list:
        by_year[d.year] = by_year.get(d.year, 0) + 1
    # Split at the holdout start: before it, days only ever trained on; from
    # it on, days that are scored (and later trained on for the next year).
    dropped_before = sum(1 for d in dropped_days_list if d < TEST_SPLIT)
    dropped_in = sum(1 for d in dropped_days_list if d >= TEST_SPLIT)
    if dropped_total:
        year_breakdown = ", ".join(f"{yr}: {cnt}" for yr, cnt in sorted(by_year.items()))
        print(
            f"Weather model: dropped {dropped_total} days lacking EC weather "
            f"({len(no_weather)} missing temperature or precipitation, "
            f"{len(missing_precip)} NaN precip). "
            f"{dropped_before} before the holdout ({TEST_SPLIT}), "
            f"{dropped_in} in it. "
            f"Per year: {year_breakdown}.",
            file=sys.stderr,
        )

    X = np.array([featurize(d, *weather[d], holidays) for d in days])
    y = np.array([trips[d] for d in days])

    # Graded forecast: one model per scored year, each trained only on the
    # complete years before it (scoring_plan). These are the generalization
    # numbers reported in the card.
    result = rolling_yearly_eval(days, X, y, last_month)
    # Each scored year also carries its own scores. The pooled holdout grows
    # every year, so a poor later year could otherwise hide behind good
    # earlier ones. Reported, not gated.
    for row in result["years"]:
        row["score"] = score_window(
            days, y, result, date(row["year"], 1, 1), date(row["year"], 12, 31)
        )
    holdout = score_window(days, y, result, TEST_SPLIT, month_end(last_month))
    window_start, window_end = last_12_months(last_month)
    last_12 = score_window(days, y, result, window_start, window_end)

    # Grid model: a separate refit on ALL available data so the widget reflects
    # the most recent demand level. It scores no days. Its year counter is set
    # to the last complete year, by the same rule as the grading.
    grid_model = new_model()
    grid_model.fit(X, y)
    reference_year = last_complete_year(last_month)
    year_index = reference_year - 2017

    card = {
        "station": "Vancouver Harbour CS, based on Environment and Climate Change Canada data",
        "features": FEATURES,
        "constraint": "precipitation is monotonic non-increasing",
        # How the forecast is graded (spec 053). Each entry of `years` is one
        # model: trained on trainRange, scoring scoredRange and nothing else.
        "evaluation": {
            "holdoutStart": str(TEST_SPLIT),
            "lastMonth": last_month,
            "lastCompleteYear": last_complete_year(last_month),
            "years": result["years"],
            "holdout": holdout,
            "last12Months": last_12,
        },
        "gridReferenceYear": reference_year,
        "gridFitRange": f"{days[0]} to {days[-1]}",
        # Days dropped from the day pool for lacking EC temperature or
        # precipitation, split at the holdout start. perYear counts are
        # sorted ascending by year.
        "droppedDays": {
            "total": dropped_total,
            "beforeHoldout": dropped_before,
            "inHoldout": dropped_in,
            "perYear": {str(yr): cnt for yr, cnt in sorted(by_year.items())},
        },
    }

    # Guardrails against confident out-of-distribution predictions:
    #  - the model never predicts fewer trips than the fewest ever observed on
    #    a single day (kills clamped "0 trips" cells at rare cold+downpour combos)
    #  - per-month observed EC temperature ranges let the UI flag impossible
    #    combinations (e.g. a 22C January day Vancouver has never seen)
    min_daily = int(np.min(y))
    month_temps: dict[int, list[float]] = {}
    for d in days:
        month_temps.setdefault(d.month, []).append(weather[d][0])
    month_temp_range = {
        str(m): [round(min(v), 1), round(max(v), 1)] for m, v in month_temps.items()
    }

    # Prediction grid: month x daytype x temp x rain, at the reference year.
    model = grid_model
    rep_dow = {"weekday": 2, "weekend": 5}
    grid: list[list[list[list[int]]]] = []
    for month in range(1, 13):
        month_block = []
        for day_type in ("weekday", "weekend"):
            dow = rep_dow[day_type]
            rows = [
                [
                    int(
                        max(
                            min_daily,
                            model.predict(
                                [[
                                    dow,
                                    1.0 if day_type == "weekend" else 0.0,
                                    np.sin(2 * np.pi * month / 12),
                                    np.cos(2 * np.pi * month / 12),
                                    temp,
                                    rain,
                                    year_index,
                                    0.0,
                                ]]
                            )[0],
                        )
                    )
                    for rain in RAIN_LEVELS_MM
                ]
                for temp in TEMP_BANDS_C
            ]
            month_block.append(rows)
        grid.append(month_block)

    payload = {
        "modelCard": card,
        "tempBandsC": TEMP_BANDS_C,
        "rainLevelsMm": RAIN_LEVELS_MM,
        "monthMeanTempRangeC": month_temp_range,  # "1".."12" -> [minMean, maxMean]
        "grid": grid,  # [month-1][0=weekday,1=weekend][tempIdx][rainIdx] -> trips
    }
    blob = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    OUT.write_bytes(blob + b"\n")
    print(json.dumps(card, indent=2))
    print(f"wrote {OUT.name}: {len(blob) / 1e3:.1f} KB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
