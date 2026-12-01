"""Weather model tests: holiday rules, featurization, the yearly grading rule
(spec 053), and invariants of the committed forecast artifact."""

import json
from datetime import date, timedelta

import numpy as np
import pytest

import common
import train_model


def test_bc_holidays_known_dates():
    days = train_model.bc_holidays(2026)
    assert date(2026, 1, 1) in days
    assert date(2026, 2, 16) in days  # Family Day: 3rd Monday of Feb 2026
    assert date(2026, 4, 3) in days  # Good Friday 2026
    assert date(2026, 5, 18) in days  # Victoria Day: Monday before May 25
    assert date(2026, 9, 7) in days  # Labour Day
    assert date(2026, 9, 30) in days  # Truth and Reconciliation (2021+)
    assert date(2020, 9, 30) not in train_model.bc_holidays(2020)


def test_featurize_shape_and_values():
    holidays = {date(2026, 7, 1)}
    features = train_model.featurize(date(2026, 7, 1), 22.0, 0.0, holidays)
    assert len(features) == len(train_model.FEATURES)
    assert features[train_model.FEATURES.index("temp")] == 22.0
    assert features[train_model.FEATURES.index("is_holiday")] == 1.0
    weekend = train_model.featurize(date(2026, 7, 4), 22.0, 0.0, holidays)  # Saturday
    assert weekend[train_model.FEATURES.index("is_weekend")] == 1.0


def _every_day(first: date, last: date) -> list[date]:
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


class _CutoffModel:
    """Stands in for the regressor. X is one column of day ordinals; every
    prediction is the last day this model was trained on, so a test can read
    off, for each scored day, how far its model's training reached."""

    fits: list["_CutoffModel"] = []

    def fit(self, X, y):
        self.last_trained = int(np.max(X[:, 0]))
        _CutoffModel.fits.append(self)
        return self

    def predict(self, X):
        return np.full(len(X), float(self.last_trained))


def _run_rolling(days: list[date], last_month: str) -> dict:
    X = np.array([[d.toordinal()] for d in days], dtype=float)
    y = np.array([1000.0 + d.month for d in days])
    _CutoffModel.fits = []
    return train_model.rolling_yearly_eval(days, X, y, last_month, make_model=_CutoffModel)


def test_two_scored_years_get_their_own_yardsticks_and_true_means():
    """Found in the review of spec 053: seven broken versions passed the suite,
    among them yardstick tables frozen at the first scored year (which flatters
    the model), a median reported as the mean, and Friday counted as weekend.
    The earlier fixture had one scored year, two scored days and no Friday."""
    days = [
        date(2022, 1, 3),  # Mon
        date(2023, 1, 2),  # Mon
        date(2024, 1, 1),  # Mon
        date(2024, 1, 5),  # Fri: a weekday
        date(2025, 1, 6),  # Mon, scored by the model trained through 2024
        date(2025, 1, 7),  # Tue, scored
        date(2025, 1, 8),  # Wed, scored
        date(2026, 1, 5),  # Mon, scored by the model trained through 2025
    ]
    y = np.array([100.0, 200.0, 300.0, 500.0, 400.0, 430.0, 710.0, 600.0])

    class Constant:
        def fit(self, X, y):
            return self

        def predict(self, X):
            return np.full(len(X), 500.0)

    result = train_model.rolling_yearly_eval(
        days, np.zeros((len(days), 1)), y, "2026-01", make_model=Constant
    )
    # 2025 days: the average is over 2022-2024, and last year is 2024
    assert result["average"][4:7] == pytest.approx([275.0] * 3)
    assert result["lastYear"][4:7] == pytest.approx([400.0] * 3)
    # the 2026 day: the average now includes 2025, and last year is 2025
    assert result["average"][7] == pytest.approx(2640 / 7)
    assert result["lastYear"][7] == pytest.approx(1540 / 3)

    window = train_model.score_window(days, y, result, date(2025, 1, 1), date(2026, 1, 31))
    assert window["n"] == 4
    # misses 100, 70, 210, 100: the mean is 120 (the median would be 100)
    assert window["model"]["mae"] == 120
    # signed: +100, +70, -210, -100: the mean is -35 (the median would be -15)
    assert window["model"]["bias"] == -35


def test_no_day_is_scored_by_a_model_that_saw_its_year():
    """Leakage guard: run the real fit/score loop and check, day by day, that
    the model that scored a day was trained only on earlier years."""
    days = _every_day(date(2017, 1, 1), date(2026, 10, 31))
    result = _run_rolling(days, "2026-10")
    scored = 0
    for day, last_trained in zip(days, result["pred"]):
        if day < train_model.TEST_SPLIT:
            assert np.isnan(last_trained), f"{day} is before the holdout but was scored"
            continue
        assert not np.isnan(last_trained), f"holdout day {day} was never scored"
        # Equality, not "earlier than": a stale model (2026 scored by the one
        # trained through 2024, which is the old rule) is not leakage, and a
        # "<" check let it pass. Each day gets the model trained through the
        # end of the year before it, exactly.
        assert date.fromordinal(int(last_trained)) == date(day.year - 1, 12, 31), (
            f"{day} was scored by a model trained through "
            f"{date.fromordinal(int(last_trained))}"
        )
        scored += 1
    assert scored == (date(2026, 10, 31) - train_model.TEST_SPLIT).days + 1
    # one model per scored year, each trained up to the end of the year before
    assert [date.fromordinal(m.last_trained) for m in _CutoffModel.fits] == [
        date(2024, 12, 31), date(2025, 12, 31)
    ]
    assert [r["year"] for r in result["years"]] == [2025, 2026]
    assert [r["trainRange"] for r in result["years"]] == [
        "2017-01-01 to 2024-12-31", "2017-01-01 to 2025-12-31"
    ]


def test_last_complete_year_rule():
    # the year the data ends in never counts, even when the data ends in December
    assert train_model.last_complete_year("2026-10") == 2025
    assert train_model.last_complete_year("2026-12") == 2025
    assert train_model.last_complete_year("2027-01") == 2026


def test_a_year_joins_training_in_the_january_after_it():
    def trained_years(plan, days):
        return [sorted({days[i].year for i in step["train"]}) for step in plan]

    # data ends in December 2026: 2026 is scored but trained on by no model
    days = _every_day(date(2023, 1, 1), date(2026, 12, 31))
    plan = train_model.scoring_plan(days, "2026-12")
    assert [step["year"] for step in plan] == [2025, 2026]
    assert trained_years(plan, days) == [[2023, 2024], [2023, 2024, 2025]]

    # January 2027 lands: 2026 joins training for the model that scores 2027
    days = _every_day(date(2023, 1, 1), date(2027, 1, 31))
    plan = train_model.scoring_plan(days, "2027-01")
    assert [step["year"] for step in plan] == [2025, 2026, 2027]
    assert trained_years(plan, days)[-1] == [2023, 2024, 2025, 2026]
    assert {days[i] for i in plan[-1]["score"]} == set(_every_day(date(2027, 1, 1), date(2027, 1, 31)))

    # a partial final year is never trained on
    days = _every_day(date(2023, 1, 1), date(2026, 10, 31))
    plan = train_model.scoring_plan(days, "2026-10")
    assert all(days[i].year < 2026 for step in plan for i in step["train"])
    assert [step["year"] for step in plan] == [2025, 2026]


def test_yardsticks_on_a_hand_computed_fixture():
    days = [
        date(2023, 1, 2),  # Mon
        date(2023, 1, 7),  # Sat
        date(2024, 1, 1),  # Mon
        date(2024, 1, 6),  # Sat
        date(2024, 1, 8),  # Mon
        date(2025, 1, 4),  # Sat, scored
        date(2025, 1, 6),  # Mon, scored
    ]
    y = np.array([100.0, 50.0, 200.0, 70.0, 400.0, 100.0, 250.0])

    every, last = train_model.yardstick_tables(days, y, [0, 1, 2, 3, 4], 2025)
    assert every == {(1, False): pytest.approx(700 / 3), (1, True): 60.0}
    assert last == {(1, False): 300.0, (1, True): 70.0}

    class Constant:
        def fit(self, X, y):
            return self

        def predict(self, X):
            return np.full(len(X), 200.0)

    X = np.zeros((len(days), 1))
    result = train_model.rolling_yearly_eval(days, X, y, "2025-01", make_model=Constant)
    window = train_model.score_window(days, y, result, date(2025, 1, 1), date(2025, 1, 31))
    assert window["n"] == 2
    # model: misses of 100 (Sat) and 50 (Mon); runs high on one, low on the other
    assert window["model"] == {"mae": 75, "r2": round(1 - 12500 / 11250, 3), "bias": 25}
    # multi-year average: |60 - 100| and |233.3 - 250|
    assert window["yardsticks"]["multiYearAverage"]["mae"] == round((40 + 50 / 3) / 2)
    # same month last year: |70 - 100| and |300 - 250|
    assert window["yardsticks"]["sameMonthLastYear"]["mae"] == 40


def test_yardstick_with_no_last_year_cell_fails_loudly():
    # no January weekend in 2024 to compare a January 2025 Saturday with
    days = [date(2023, 1, 7), date(2024, 1, 8), date(2025, 1, 4)]
    y = np.array([50.0, 200.0, 100.0])
    with pytest.raises(ValueError, match="same month last year"):
        train_model.rolling_yearly_eval(
            days, np.zeros((3, 1)), y, "2025-01", make_model=_CutoffModel
        )


@pytest.mark.parametrize(
    "last_month, start, end",
    [
        ("2026-10", date(2025, 11, 1), date(2026, 10, 31)),
        ("2026-12", date(2026, 1, 1), date(2026, 12, 31)),
        ("2027-01", date(2026, 2, 1), date(2027, 1, 31)),
        ("2028-02", date(2027, 3, 1), date(2028, 2, 29)),
        # never reaches back before the holdout
        ("2025-06", date(2025, 1, 1), date(2025, 6, 30)),
    ],
)
def test_last_12_months_window(last_month, start, end):
    assert train_model.last_12_months(last_month) == (start, end)


def test_last_12_months_scores_only_days_inside_the_window():
    days = _every_day(date(2023, 1, 1), date(2026, 10, 31))
    result = _run_rolling(days, "2026-10")
    window = train_model.score_window(
        days, np.array([1000.0 + d.month for d in days]), result,
        *train_model.last_12_months("2026-10"),
    )
    assert window["range"] == "2025-11-01 to 2026-10-31"
    assert window["n"] == (date(2026, 10, 31) - date(2025, 11, 1)).days + 1


def test_committed_forecast_artifact_invariants():
    payload = json.loads(
        (common.REPO_ROOT / "src" / "data" / "generated" / "forecast.json").read_text()
    )
    card = payload["modelCard"]
    for field in ("constraint", "evaluation", "gridReferenceYear", "droppedDays"):
        assert field in card
    ev = card["evaluation"]

    # The ship rule: over the whole holdout the model must beat both
    # yardsticks. The last-12-months window is reported, not gated.
    holdout = ev["holdout"]
    assert holdout["model"]["mae"] < holdout["yardsticks"]["multiYearAverage"]["mae"], (
        "model must beat the multi-year average for the month and day type"
    )
    assert holdout["model"]["mae"] < holdout["yardsticks"]["sameMonthLastYear"]["mae"], (
        "model must beat the same month and day type last year"
    )

    # the rule and the scored years agree with each other
    assert ev["lastCompleteYear"] == train_model.last_complete_year(ev["lastMonth"])
    assert card["gridReferenceYear"] == ev["lastCompleteYear"]
    first_year = int(ev["holdoutStart"][:4])
    assert [r["year"] for r in ev["years"]] == list(range(first_year, int(ev["lastMonth"][:4]) + 1))
    for r in ev["years"]:
        train_end = date.fromisoformat(r["trainRange"].split(" to ")[1])
        scored_start = date.fromisoformat(r["scoredRange"].split(" to ")[0])
        assert train_end < date(r["year"], 1, 1) <= scored_start
        assert train_end.year <= ev["lastCompleteYear"]
    assert sum(r["nScored"] for r in ev["years"]) == holdout["n"]
    start, end = train_model.last_12_months(ev["lastMonth"])
    assert ev["last12Months"]["range"] == f"{start} to {end}"
    assert holdout["range"] == f"{ev['holdoutStart']} to {train_model.month_end(ev['lastMonth'])}"

    # droppedDays breakdown must be present and internally consistent.
    dd = card["droppedDays"]
    assert dd["total"] == dd["beforeHoldout"] + dd["inHoldout"], (
        "droppedDays total must equal beforeHoldout + inHoldout"
    )
    assert sum(dd["perYear"].values()) == dd["total"], (
        "droppedDays perYear counts must sum to total"
    )
    before = {yr for yr in dd["perYear"] if int(yr) < first_year}
    inside = {yr for yr in dd["perYear"] if int(yr) >= first_year}
    assert sum(dd["perYear"][yr] for yr in before) == dd["beforeHoldout"]
    assert sum(dd["perYear"][yr] for yr in inside) == dd["inHoldout"]

    grid = payload["grid"]
    assert len(grid) == 12
    n_temp = len(payload["tempBandsC"])
    n_rain = len(payload["rainLevelsMm"])
    for month_block in grid:
        assert len(month_block) == 2
        for day_block in month_block:
            assert len(day_block) == n_temp
            for temp_row in day_block:
                assert len(temp_row) == n_rain
                # monotonic constraint holds in the published grid:
                # more rain never predicts more trips
                for a, b in zip(temp_row, temp_row[1:]):
                    assert b <= a
                for v in temp_row:
                    assert v >= 0

    # sanity: a dry warm July weekend beats a pouring cold November weekday
    july_weekend_dry = grid[6][1][payload["tempBandsC"].index(22)][0]
    nov_weekday_pour = grid[10][0][payload["tempBandsC"].index(6)][-1]
    assert july_weekend_dry > nov_weekday_pour
