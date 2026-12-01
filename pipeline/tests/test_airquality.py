"""Air quality tests (spec 045): schema normalization across both source
layouts, the usable-day rule, and invariants of the committed artifact.
Spec 052: both layouts must put an hour on the same day."""

import csv
import json
from collections import Counter
from pathlib import Path

import pytest

import airquality_fetch
import common

ANNUAL_HEADER = ["DATE_PST", "DATE", "TIME", "STATION_NAME", "EMS_ID", "RAW_VALUE", "UNIT"]
YTD_HEADER = ["DATE_PST", "STATION_NAME", "EMS_ID", "RAW_VALUE", "UNIT"]


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> None:
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def test_normalize_annual_layout(tmp_path):
    src = tmp_path / "annual.csv"
    write_csv(
        src,
        ANNUAL_HEADER,
        [
            ["2024-01-01 01:00", "2024-01-01", "01:00", "Vancouver Clark Drive", "X", "7.2", "ug/m3"],
            ["2024-01-02 00:00", "2024-01-01", "24:00", "Vancouver Clark Drive", "X", "6.0", "ug/m3"],
            ["2024-01-01 01:00", "2024-01-01", "01:00", "Somewhere Else", "Y", "9.9", "ug/m3"],
            ["2024-01-01 02:00", "2024-01-01", "02:00", "Vancouver Clark Drive", "X", "NA", "ug/m3"],
        ],
    )
    rows = airquality_fetch.normalize(src)
    # other stations and NA values drop; the DATE column names the day of the
    # TIME 24:00 row even though its DATE_PST carries the next day's date
    assert rows == [
        ("2024-01-01", "Vancouver Clark Drive", 7.2),
        ("2024-01-01", "Vancouver Clark Drive", 6.0),
    ]


def test_normalize_ytd_layout(tmp_path):
    src = tmp_path / "ytd.csv"
    write_csv(
        src,
        YTD_HEADER,
        [
            ["2025-01-01 01:00", "Burnaby Kensington Park", "Z", "3.5", "ug/m3"],
            ["2025-01-02 00:00", "Burnaby Kensington Park", "Z", "4.5", "ug/m3"],
        ],
    )
    rows = airquality_fetch.normalize(src)
    # no DATE column in this layout; DATE_PST stamps the end of the hour, so
    # the midnight stamp carries the next day's date and is stepped back
    assert rows == [
        ("2025-01-01", "Burnaby Kensington Park", 3.5),
        ("2025-01-01", "Burnaby Kensington Park", 4.5),
    ]


def test_same_hour_lands_on_the_same_day_in_both_layouts(tmp_path):
    """Real Vancouver Clark Drive rows from the 2025 annual file. The hour
    from 23:00 to midnight on June 15 is DATE_PST "2025-06-16 00:00", DATE
    "2025-06-15", TIME "24:00"; the year-to-date layout carries only the
    DATE_PST. Read either way, it belongs to June 15."""
    hours = [
        ("2025-06-15 23:00", "2025-06-15", "23:00", "7.254361"),
        ("2025-06-16 00:00", "2025-06-15", "24:00", "7.041648"),
        ("2025-06-16 01:00", "2025-06-16", "01:00", "6.631081"),
    ]
    station = "Vancouver Clark Drive"
    annual = tmp_path / "annual.csv"
    write_csv(
        annual,
        ANNUAL_HEADER,
        [[stamp, day, clock, station, "E316370", value, "ug/m3"] for stamp, day, clock, value in hours],
    )
    ytd = tmp_path / "ytd.csv"
    write_csv(
        ytd,
        YTD_HEADER,
        [[stamp, station, "E316370", value, "ug/m3"] for stamp, _, _, value in hours],
    )
    expected = [
        ("2025-06-15", station, 7.254361),
        ("2025-06-15", station, 7.041648),
        ("2025-06-16", station, 6.631081),
    ]
    assert airquality_fetch.normalize(annual) == expected
    assert airquality_fetch.normalize(ytd) == expected


def test_year_boundary_keeps_each_day_in_one_file(tmp_path):
    """The 2025 annual file ends with the hour stamped "2026-01-01 00:00"
    (DATE 2025-12-31, TIME 24:00); the year-to-date file starts at
    "2026-01-01 01:00", and January 1's last hour is stamped "2026-01-02 00:00".
    Here January 1 also lacks its first six hours, so it reaches the 18-hour
    minimum only if that midnight hour stays on it."""
    annual_rows, ytd_rows = [], []
    for station in airquality_fetch.STATIONS:
        for hour in range(1, 25):
            stamp = f"2025-12-31 {hour:02d}:00" if hour < 24 else "2026-01-01 00:00"
            annual_rows.append([stamp, "2025-12-31", f"{hour:02d}:00", station, "X", "5.0", "ug/m3"])
        for hour in range(1, 25):
            stamp = f"2026-01-01 {hour:02d}:00" if hour < 24 else "2026-01-02 00:00"
            ytd_rows.append([stamp, station, "X", "NA" if hour <= 6 else "5.0", "ug/m3"])
        ytd_rows.append(["2026-01-02 01:00", station, "X", "5.0", "ug/m3"])
    annual = tmp_path / "annual.csv"
    write_csv(annual, ANNUAL_HEADER, annual_rows)
    ytd = tmp_path / "ytd.csv"
    write_csv(ytd, YTD_HEADER, ytd_rows)

    annual_out = airquality_fetch.normalize(annual)
    ytd_out = airquality_fetch.normalize(ytd)
    # no hour crosses into the other file's year
    assert {day for day, _, _ in annual_out} == {"2025-12-31"}
    assert {day for day, _, _ in ytd_out} == {"2026-01-01", "2026-01-02"}
    hours = Counter((day, station) for day, station, _ in annual_out + ytd_out)
    for station in airquality_fetch.STATIONS:
        assert hours[("2025-12-31", station)] == 24
        assert hours[("2026-01-01", station)] == 18
        assert hours[("2026-01-02", station)] == 1
    # December 31 and January 1 both count
    assert airquality_fetch.usable_days(annual_out + ytd_out) == 2


@pytest.mark.parametrize(
    ("stamp", "day"),
    [
        ("2026-06-15 23:00", "2026-06-15"),
        ("2026-06-16 00:00", "2026-06-15"),
        ("2026-06-16 01:00", "2026-06-16"),
        ("2026-03-01 00:00", "2026-02-28"),  # month start
        ("2028-03-01 00:00", "2028-02-29"),  # leap day
        ("2026-01-01 00:00", "2025-12-31"),  # year start
        ("2026-06-16 00:00:00", "2026-06-15"),  # seconds
        ("2026-06-16T00:00", "2026-06-15"),
        ("", ""),
        ("2026-13-45 00:00", ""),
        # Shapes the files do not use. Dropped, never returned un-stepped.
        ("2026-06-16", ""),
        ("2026-06-16 0:00", ""),
        ("garbage", ""),
    ],
)
def test_hour_ending_day(stamp, day):
    """The review of spec 052 found the first tests never stepped back across
    a month or year start: a version that skipped the step on the 1st, or did
    the subtraction on the string, passed them all."""
    assert airquality_fetch.hour_ending_day(stamp) == day


def test_annual_row_with_empty_date_takes_the_stepped_back_stamp(tmp_path):
    src = tmp_path / "annual.csv"
    write_csv(
        src,
        ANNUAL_HEADER,
        [["2024-03-01 00:00", "", "", "Vancouver Clark Drive", "X", "6.0", "ug/m3"]],
    )
    assert airquality_fetch.normalize(src) == [("2024-02-29", "Vancouver Clark Drive", 6.0)]


def test_usable_days_requires_both_stations():
    clark = [("2024-06-01", "Vancouver Clark Drive", 5.0)] * 20
    kensington = [("2024-06-01", "Burnaby Kensington Park", 4.0)] * 20
    sparse_kensington = [("2024-06-02", "Burnaby Kensington Park", 4.0)] * 20
    full_clark_2 = [("2024-06-02", "Vancouver Clark Drive", 5.0)] * 10  # under 18h
    assert airquality_fetch.usable_days(clark + kensington) == 1
    assert airquality_fetch.usable_days(clark) == 0  # one station alone never counts
    assert (
        airquality_fetch.usable_days(clark + kensington + sparse_kensington + full_clark_2)
        == 1
    )


def test_committed_airquality_artifact_invariants():
    aq = json.loads(
        (common.REPO_ROOT / "src" / "data" / "generated" / "airquality.json").read_text()
    )
    assert aq["smokeThresholdUgM3"] == 25
    assert aq["primaryStation"] == "Vancouver Clark Drive"
    # spec 045 sanity anchors: the known August 2017 and September 2020 events
    # must register, or the threshold is wrong
    event_years = {e["year"] for e in aq["events"]}
    assert {2017, 2020} <= event_years
    assert 5 <= aq["smokeDayCount"] <= 200
    assert aq["verifiedThrough"] >= "2024-12-31"
    sept = aq["sept2020"]
    assert len(sept) >= 30
    assert sum(1 for d in sept if d["smoke"]) >= 5
    assert all("2020-08-24" <= d["date"] <= "2020-10-04" for d in sept)
    worst = aq["worstDay"]
    assert worst is not None and worst["pm25"] > 100


def test_committed_artifact_carries_the_ogl_bc_licence():
    """Attribution must be derivable from the artifact (the crashcontext.json
    pattern), and the statement is verbatim from the licence: the dash is
    U+2013 and the title is spelled with a hyphen."""
    aq = json.loads(
        (common.REPO_ROOT / "src" / "data" / "generated" / "airquality.json").read_text()
    )
    manifest = json.loads((common.REPO_ROOT / "pipeline" / "manifest.json").read_text())
    assert aq["licence"] == manifest["reference"]["bc_env_airquality"]["licence"]
    assert (
        aq["licence"]["attribution"]
        == "Contains information licensed under the Open Government Licence – British Columbia."
    )
    assert aq["licence"]["name"] == "Open Government Licence - British Columbia"
    assert aq["source"]["catalogueRecord"].startswith("https://catalogue.data.gov.bc.ca/")
