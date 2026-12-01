"""Spec 054: one definition of the published station set.

Thirteen monthly files, 2025-05 to 2026-05, so the trailing 12 months are
2025-06 to 2026-05 and 2025-05 falls outside them. The stations:

  0001, 0002  listed, riding every month
  0003        dropped from Mobi's list, last departure 2026-05: published, off-list
  0004        riding in 2026-05, no location anywhere: cannot be placed
  0005        listed, last departure 2025-05, one stray return in 2026-05: dropped
  0006        listed, one departure in 2025-07 and nothing since: published
              (the old six-months-of-any-activity rule left it off)
  0007        listed, last counted departure 2025-05; in the window only a
              staff (Operations) departure: dropped
  0008        listed, last counted departure 2025-05; in the window only a
              zero-duration departure and a false start: dropped
"""

import pytest

import etl
import publish
from test_conform import (  # noqa: F401
    LISTED_STATIONS, MODERN_HEADER, env, make_env, modern_row, run_pipeline, write_locations,
)

MONTHS = [f"2025-{m:02d}" for m in range(5, 13)] + [f"2026-{m:02d}" for m in range(1, 6)]
NAMES = {
    "0001": "0001 Alpha & First", "0002": "0002 Beta & Second", "0003": "0003 Gamma & Third",
    "0004": "0004 Delta Valet", "0005": "0005 Epsilon & Fifth", "0006": "0006 Zeta & Sixth",
    "0007": "0007 Eta & Seventh", "0008": "0008 Theta & Eighth",
}
LOCATIONS = LISTED_STATIONS + [
    # last listed 2026-05-01T00:00Z, which is the evening of April 30 in Vancouver
    "0003,,49.2700,-123.1300,12,,,2026-05-01T00:00:00Z,2026-05-01T00:00:00Z,"
    "2026-06-01T00:00:00Z,git:abc1234",
    "0005,Epsilon & Fifth,49.2600,-123.1000,10,false,false,"
    "2026-05-01T00:00:00Z,2026-06-01T00:00:00Z,,gbfs",
    "0006,Zeta & Sixth,49.2650,-123.1100,10,false,false,"
    "2026-05-01T00:00:00Z,2026-06-01T00:00:00Z,,gbfs",
    "0007,Eta & Seventh,49.2660,-123.1050,10,false,false,"
    "2026-05-01T00:00:00Z,2026-06-01T00:00:00Z,,gbfs",
    "0008,Theta & Eighth,49.2670,-123.1150,10,false,false,"
    "2026-05-01T00:00:00Z,2026-06-01T00:00:00Z,,gbfs",
]


def trip(day, dep, ret, hour=10, **kwargs):
    return modern_row(
        dep=f"{day} {hour:02d}:00:00", ret=f"{day} {hour:02d}:30:00",
        dep_st=NAMES[dep], ret_st=NAMES[ret], **kwargs,
    )


def build(env, locations, by_month):  # noqa: F811
    con, data_raw, mappings = env
    write_locations(mappings, locations)
    # Staff riding is excluded from ridership through this mapping
    (mappings / "membership_groups.csv").write_text(
        "membership_raw,membership_group\nPay Per Ride,Casual\n365 Standard,365 Annual\n"
        "Maintenance,Operations\n",
        encoding="utf-8",
    )
    files = {}
    for month, rows in by_month.items():
        path = data_raw / "trips" / f"{month}.csv"
        path.write_text(MODERN_HEADER + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
        files[month] = (path, "csv")
    run_pipeline(con, data_raw, files)
    con.execute((etl.SQL_DIR / "50_publish.sql").read_text(encoding="utf-8"))
    return con


@pytest.fixture
def warehouse(env):  # noqa: F811
    by_month = {m: [trip(f"{m}-03", "0001", "0002"), trip(f"{m}-04", "0002", "0001")]
                for m in MONTHS}
    by_month["2025-05"] += [
        trip("2025-05-10", "0005", "0001"),
        trip("2025-05-11", "0007", "0001"),
        trip("2025-05-12", "0008", "0001"),
    ]
    by_month["2025-07"].append(trip("2025-07-10", "0006", "0001"))
    by_month["2026-03"].append(trip("2026-03-10", "0008", "0002", dur="0"))  # zero_duration
    by_month["2026-05"] += [
        trip("2026-05-12", "0003", "0001"),
        trip("2026-05-13", "0004", "0002"),
        trip("2026-05-14", "0001", "0005"),  # the stray return
        trip("2026-05-15", "0007", "0002", membership="Maintenance"),  # staff
        # a false start: back at the same dock in under two minutes
        modern_row(dep="2026-05-16 10:00:00", ret="2026-05-16 10:00:00",
                   dep_st=NAMES["0008"], ret_st=NAMES["0008"], dur="60"),
    ]
    return build(env, LOCATIONS, by_month)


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


def test_staff_and_flagged_departures_do_not_keep_a_station_on(warehouse):
    # 0007's only departure in the window is a staff ride and 0008's are a
    # zero-duration row and a false start. Their last counted departure is
    # 2025-05, outside the window, so neither is published, and both have a
    # location, so neither is "cannot place" either.
    published = ids(warehouse, "SELECT station_id FROM v_published_stations")
    assert not {"0007", "0008"} & published
    assert not {"0007", "0008"} & ids(warehouse, "SELECT station_id FROM v_unplaced_stations")
    last = dict(warehouse.execute(
        "SELECT station_id, strftime(last_departure, '%Y-%m') FROM v_station_last_departure "
        "WHERE station_id IN ('0007', '0008')"
    ).fetchall())
    assert last == {"0007": "2025-05", "0008": "2025-05"}
    # the rows are in the warehouse: it is the rule, not the load, that drops them
    assert warehouse.execute(
        "SELECT count(*) FROM fact_trips WHERE departure_station_id IN ('0007', '0008') "
        "AND trip_month >= '2026-03'"
    ).fetchone()[0] == 3


# --------------------------------------------------------------------------- #
# Opportunity signals are about stations Mobi runs (spec 054 review)
# --------------------------------------------------------------------------- #

def opportunity_months(with_candidate: bool):
    """0001 and 0002 ride twice a month, 0006 once in the window. Candidate
    0003 (8 docks) takes 24 weekend departures in May 2026: listed, it is
    over twice the network's trips per dock-day and a weekend-heavy station
    at the median volume, so a rule flags it, and it moves the median."""
    months = {m: [trip(f"{m}-03", "0001", "0002"), trip(f"{m}-05", "0001", "0002"),
                  trip(f"{m}-04", "0002", "0001"), trip(f"{m}-06", "0002", "0001")]
              for m in MONTHS}
    months["2025-07"].append(trip("2025-07-10", "0006", "0001"))
    if with_candidate:
        months["2026-05"] += [
            trip(f"2026-05-{day:02d}", "0003", "0001", hour=hour)
            for day in (2, 3, 9, 10)  # Saturdays and Sundays
            for hour in range(10, 16)
        ]
    return months


CANDIDATE = {
    "off": "0003,,49.2700,-123.1300,8,,,2026-05-01T00:00:00Z,2026-05-01T00:00:00Z,"
           "2026-06-01T00:00:00Z,git:abc1234",
    "listed": "0003,Gamma & Third,49.2700,-123.1300,8,false,false,"
              "2026-05-01T00:00:00Z,2026-06-01T00:00:00Z,,gbfs",
}
OTHERS = LISTED_STATIONS + [row for row in LOCATIONS if row.startswith("0006,")]


def signals(con):
    thresholds = con.execute("SELECT * FROM v_opportunity_thresholds").fetchone()
    flagged = sorted(
        (r[0], r[1], r[2], str(r[3]), r[4]) for r in con.execute(
            "SELECT station_id, rule, priority, evidence, impact FROM v_opportunities"
        ).fetchall()
    )
    return thresholds, flagged


def test_an_off_list_station_is_neither_flagged_nor_moves_a_threshold(tmp_path):
    absent = build(make_env(tmp_path / "absent"), OTHERS, opportunity_months(False))
    listed = build(make_env(tmp_path / "listed"), OTHERS + [CANDIDATE["listed"]],
                   opportunity_months(True))
    off = build(make_env(tmp_path / "off"), OTHERS + [CANDIDATE["off"]],
                opportunity_months(True))

    # The fixture has teeth: listed, 0003 is flagged and moves the median.
    assert "0003" in {row[0] for row in signals(listed)[1]}
    assert signals(listed)[0] != signals(absent)[0]

    # Dropped from Mobi's list, it is still on the map, and the signals are
    # exactly what they would be if it had never existed.
    assert "0003" in ids(off, "SELECT station_id FROM v_published_stations")
    assert "0003" in ids(off, "SELECT station_id FROM v_opportunity_profile")
    assert "0003" not in {row[0] for row in signals(off)[1]}
    assert signals(off) == signals(absent)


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
