"""E-bike comparison and trip-purpose heuristic tests on fixtures.

The fixture GBFS stations sit ~950 m apart (0001 at 49.2828,-123.1189 and
0002 at 49.2745,-123.1216), so detour factors are checkable by hand."""

import etl
from test_conform import (  # noqa: F401
    LISTED_STATIONS, MODERN_HEADER, env, modern_row, run_pipeline, write_locations,
)
from test_publish import run_publish_views


def test_detour_factor_from_real_coordinates(env):  # noqa: F811
    con, data_raw, _ = env
    # odometer 2500 m over ~950 m straight-line -> detour ~2.6
    may = data_raw / "trips" / "2026-05.csv"
    may.write_text(MODERN_HEADER + "\n" + modern_row(dist="2500") + "\n", encoding="utf-8")
    run_pipeline(con, data_raw, {"2026-05": (may, "csv")})
    run_publish_views(con)

    straight, detour = con.execute(
        "SELECT straight_m, detour_factor FROM v_trip_geometry"
    ).fetchone()
    assert 900 < straight < 1000
    assert 2.5 < detour < 2.8


def test_ebike_medians_split_by_flag(env):  # noqa: F811
    con, data_raw, _ = env
    rows = [
        modern_row(ebike="False", dist="2000", dur="720"),
        modern_row(dep="2026-05-02 09:00:00", ret="2026-05-02 09:10:00",
                   ebike="True", dist="3000", dur="600"),
    ]
    may = data_raw / "trips" / "2026-05.csv"
    may.write_text(MODERN_HEADER + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    run_pipeline(con, data_raw, {"2026-05": (may, "csv")})
    run_publish_views(con)

    medians = {
        r[0]: (r[1], r[2])
        for r in con.execute(
            "SELECT is_ebike, median_distance_km, median_speed_kmh FROM v_ebike_compare"
        ).fetchall()
    }
    assert medians[False] == (2.0, 10.0)  # 2 km in 12 min
    assert medians[True] == (3.0, 18.0)  # 3 km in 10 min


def test_leisure_heuristic_separates_obvious_cases(env):  # noqa: F811
    con, data_raw, _ = env
    rows = [
        # utility: weekday 08:00, A -> B, direct-ish, 8 minutes -> score 0
        modern_row(dep="2026-05-01 08:00:00", ret="2026-05-01 08:08:00",
                   dist="1100", dur="480"),
        # leisure: same-station round trip (+3), 50 min (+2) -> score >= 5
        modern_row(dep="2026-05-01 09:00:00", ret="2026-05-01 09:50:00",
                   ret_st="0001 Alpha & First", dist="9000", dur="3000"),
    ]
    may = data_raw / "trips" / "2026-05.csv"
    may.write_text(MODERN_HEADER + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    run_pipeline(con, data_raw, {"2026-05": (may, "csv")})
    run_publish_views(con)

    scores = dict(
        con.execute(
            "SELECT duration_s, leisure_score FROM v_trip_purpose"
        ).fetchall()
    )
    assert scores[480] < 4
    assert scores[3000] >= 4

    share = con.execute(
        "SELECT leisure_share_pct FROM v_station_leisure WHERE station_id = '0001'"
    ).fetchone()[0]
    assert share == 50.0


def test_spanish_banks_is_a_destination_and_a_seawall_park_is_not(env):  # noqa: F811
    """Spec 057. Three Saturday midday rides of 25 minutes, each worth 3
    points before the destination: weekend +1, midday +1, >20 min +1.
    Spanish Banks East, a beach whose name lacks "Beach", adds 2 and tips
    its ride into leisure, whether the ride ends there or starts there: a
    station's published share is counted on its departures, and the first
    version of this test only had a ride ending there, so a rule that
    looked at the return name alone passed it. David Lam Park, a park on
    the seawall that works as an ordinary dock, stays out of the pattern.
    The stations sit at their real coordinates and the odometer readings
    keep each detour near 1.2x, under the 1.8x that would add a point."""
    con, data_raw, mappings = env
    write_locations(mappings, LISTED_STATIONS + [
        "0801,Spanish Banks East,49.27594,-123.21482,20,false,false,"
        "2026-05-01T00:00:00Z,2026-06-01T00:00:00Z,,gbfs",
        "0136,David Lam Park,49.270905,-123.126006,18,false,false,"
        "2026-05-01T00:00:00Z,2026-06-01T00:00:00Z,,gbfs",
    ])
    rows = [
        # ~7.0 km straight line, 8.4 km ridden
        modern_row(dep="2026-05-02 13:00:00", ret="2026-05-02 13:25:00",
                   ret_st="0801 Spanish Banks East", dist="8400", dur="1500"),
        # ~1.4 km straight line, 1.7 km ridden
        modern_row(dep="2026-05-02 13:00:00", ret="2026-05-02 13:25:00",
                   ret_st="0136 David Lam Park", dist="1700", dur="1500"),
        # the same beach ride the other way: it departs from Spanish Banks
        modern_row(dep="2026-05-02 13:00:00", ret="2026-05-02 13:25:00",
                   dep_st="0801 Spanish Banks East", ret_st="0001 Alpha & First",
                   dist="8400", dur="1500"),
    ]
    may = data_raw / "trips" / "2026-05.csv"
    may.write_text(MODERN_HEADER + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    run_pipeline(con, data_raw, {"2026-05": (may, "csv")})
    run_publish_views(con)

    scored = {
        (dep, ret): (round(detour, 2), score)
        for dep, ret, detour, score in con.execute(
            "SELECT departure_station_name, return_station_name, detour_factor, leisure_score "
            "FROM v_trip_purpose"
        ).fetchall()
    }
    to_beach = ("0001 Alpha & First", "0801 Spanish Banks East")
    to_park = ("0001 Alpha & First", "0136 David Lam Park")
    from_beach = ("0801 Spanish Banks East", "0001 Alpha & First")
    assert set(scored) == {to_beach, to_park, from_beach}
    for detour, _ in scored.values():
        assert 1.0 < detour < 1.8
    assert scored[to_beach][1] == 5  # 3 + destination 2: leisure
    assert scored[to_park][1] == 3  # no destination points: not leisure
    assert scored[from_beach][1] == 5  # the departure end earns the points too
    # the station's own share, which is what the site publishes, is counted
    # on its departures
    assert con.execute(
        "SELECT leisure_share_pct FROM v_station_leisure WHERE station_id = '0801'"
    ).fetchone()[0] == 100.0
