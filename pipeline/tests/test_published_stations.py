"""Spec 054: one definition of the published station set.

Thirteen monthly files, 2025-05 to 2026-05, so the trailing 12 months are
2025-06 to 2026-05 and 2025-05 falls outside them. The stations:

  0001, 0002  listed, riding every month
  0003        dropped from Mobi's list, last departure 2026-05: published, off-list
  0004        riding in 2026-05, no location anywhere: cannot be placed
  0005        listed, last departure 2025-05, one stray return in 2026-05: dropped
  0006        listed, one departure in 2025-07 and nothing since: published
              (the old six-months-of-any-activity rule left it off)
"""

import pytest

import etl
import publish
from test_conform import (  # noqa: F401
    LISTED_STATIONS, MODERN_HEADER, env, modern_row, run_pipeline, write_locations,
)

MONTHS = [f"2025-{m:02d}" for m in range(5, 13)] + [f"2026-{m:02d}" for m in range(1, 6)]
NAMES = {
    "0001": "0001 Alpha & First", "0002": "0002 Beta & Second", "0003": "0003 Gamma & Third",
    "0004": "0004 Delta Valet", "0005": "0005 Epsilon & Fifth", "0006": "0006 Zeta & Sixth",
}
LOCATIONS = LISTED_STATIONS + [
    # last listed 2026-05-01T00:00Z, which is the evening of April 30 in Vancouver
    "0003,,49.2700,-123.1300,12,,,2026-05-01T00:00:00Z,2026-05-01T00:00:00Z,"
    "2026-06-01T00:00:00Z,git:abc1234",
    "0005,Epsilon & Fifth,49.2600,-123.1000,10,false,false,"
    "2026-05-01T00:00:00Z,2026-06-01T00:00:00Z,,gbfs",
    "0006,Zeta & Sixth,49.2650,-123.1100,10,false,false,"
    "2026-05-01T00:00:00Z,2026-06-01T00:00:00Z,,gbfs",
]


def trip(day, dep, ret, hour=10):
    return modern_row(
        dep=f"{day} {hour:02d}:00:00", ret=f"{day} {hour:02d}:30:00",
        dep_st=NAMES[dep], ret_st=NAMES[ret],
    )


@pytest.fixture
def warehouse(env):  # noqa: F811
    con, data_raw, mappings = env
    write_locations(mappings, LOCATIONS)
    by_month = {m: [trip(f"{m}-03", "0001", "0002"), trip(f"{m}-04", "0002", "0001")]
                for m in MONTHS}
    by_month["2025-05"].append(trip("2025-05-10", "0005", "0001"))
    by_month["2025-07"].append(trip("2025-07-10", "0006", "0001"))
    by_month["2026-05"] += [
        trip("2026-05-12", "0003", "0001"),
        trip("2026-05-13", "0004", "0002"),
        trip("2026-05-14", "0001", "0005"),  # the stray return
    ]
    files = {}
    for month, rows in by_month.items():
        path = data_raw / "trips" / f"{month}.csv"
        path.write_text(MODERN_HEADER + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
        files[month] = (path, "csv")
    run_pipeline(con, data_raw, files)
    con.execute((etl.SQL_DIR / "50_publish.sql").read_text(encoding="utf-8"))
    return con


def ids(con, sql):
    return {r[0] for r in con.execute(sql).fetchall()}


def test_window_is_the_trailing_twelve_months(warehouse):
    months = ids(warehouse, "SELECT trip_month FROM v_t12_months")
    assert min(months) == "2025-06" and max(months) == "2026-05" and len(months) == 12


def test_published_set_follows_the_rule(warehouse):
    assert ids(warehouse, "SELECT station_id FROM v_published_stations") == {
        "0001", "0002", "0003", "0006",
    }


def test_a_dropped_station_with_recent_trips_is_published_off_list(warehouse):
    stations = {s["id"]: s for s in publish.build_stations(warehouse)}
    assert stations["0003"]["offList"] == {
        "lastListed": "2026-04-30",  # a Vancouver date, not the UTC one
        "missingSince": "2026-05-31",
        "lastTrip": "2026-05-12",
    }
    assert (stations["0003"]["lat"], stations["0003"]["lon"]) == (49.27, -123.13)
    for listed in ("0001", "0002", "0006"):
        assert "offList" not in stations[listed]


def test_a_station_with_trips_and_no_location_cannot_be_placed(warehouse):
    assert "0004" not in ids(warehouse, "SELECT station_id FROM v_published_stations")
    station_list = publish.build_station_list(warehouse)
    assert station_list["cannotPlace"] == [{"id": "0004", "name": "Delta Valet", "trips": 1}]
    # the as-of date is the newest copy in the record, in Vancouver
    assert station_list["asOf"] == "2026-05-31"


def test_a_station_past_the_window_is_dropped_whatever_else_happened(warehouse):
    # 0005 is listed, has a location, and took a return in the last month;
    # its last counted departure is 13 months back, so it is off the map.
    published = ids(warehouse, "SELECT station_id FROM v_published_stations")
    assert "0005" not in published
    assert ids(warehouse, "SELECT station_id FROM dim_station WHERE lat IS NOT NULL") >= {"0005"}
    assert "0005" not in ids(warehouse, "SELECT station_id FROM v_unplaced_stations")


def test_the_window_counts_from_the_last_counted_departure(warehouse):
    # 0006 has been idle for ten months: inside the 12-month window.
    assert "0006" in ids(warehouse, "SELECT station_id FROM v_published_stations")


def test_the_published_set_is_identical_wherever_it_is_used(warehouse):
    published = ids(warehouse, "SELECT station_id FROM v_published_stations")
    assert ids(warehouse, "SELECT station_id FROM v_connector") == published
    assert ids(warehouse, "SELECT station_id FROM v_opportunity_profile") == published
    assert {s["id"] for s in publish.build_stations(warehouse)} == published


def test_the_rule_is_written_once():
    """The condition used to be spelled out three times (publish.py,
    v_connector, v_opportunities). Only v_published_stations may say it."""
    sql = (etl.SQL_DIR / "50_publish.sql").read_text(encoding="utf-8")
    source = (etl.SQL_DIR.parent / "publish.py").read_text(encoding="utf-8")
    assert "is_active" not in sql and "is_active" not in source
    assert "lat IS NOT NULL" not in source
    defining = sql[sql.index("CREATE OR REPLACE VIEW v_published_stations"):]
    defining = defining[: defining.index(";")]
    elsewhere = sql.replace(defining, "")
    # v_trip_geometry needs both trip ends located; that is geometry, not
    # the published set, and it is the only other place a location is tested.
    assert elsewhere.count("lat IS NOT NULL") == 2
    assert "sd.lat IS NOT NULL" in elsewhere and "sr.lat IS NOT NULL" in elsewhere
