"""Publish the warehouse into the small JSON artifacts the app ships.

Reads the DuckDB star schema, runs pipeline/sql/50_publish.sql, and writes
src/data/generated/*.json. Enforces the size budget (420 KB raw / 120 KB
gzipped total, counting every artifact that ships including the ones written
by train_model.py and geo_publish.py) so per-trip data can never leak into
the bundle.

Usage: python pipeline/publish.py [--db PATH]
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb

import common
import icbc_context
import station_locations

OUT_DIR = common.REPO_ROOT / "src" / "data" / "generated"
# The guard exists so per-trip data can never reach the bundle, which would be
# megabytes rather than kilobytes. The raw ceiling moved from 400 KB when the
# check started counting forecast.json and geo/land.json as well: those 12.6 KB
# always shipped but were never measured, so keeping 400 would have silently
# tightened the real limit rather than holding it steady.
BUDGET_RAW = 420_000
BUDGET_GZIP = 120_000

# The CoV rapid-transit dataset has no line attribute; Canada Line stations
# within the city are enumerated here, everything else is Expo/Millennium.
# Names match the dataset's own spellings ("Center", "- 41st Avenue").
CANADA_LINE = {
    "Waterfront", "Vancouver City Center", "Yaletown - Roundhouse",
    "Olympic Village", "Broadway - City Hall", "King Edward",
    "Oakridge - 41st Avenue", "Langara - 49th Avenue", "Marine Drive",
}


def rows(con, sql: str) -> list[dict]:
    cur = con.execute(sql)
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def one(con, sql: str):
    return con.execute(sql).fetchone()[0]


VANCOUVER = ZoneInfo("America/Vancouver")


def vancouver_date(stamp: str) -> str:
    """The Vancouver calendar date of a record timestamp ("...T02:23:41Z")."""
    return station_locations.parse_stamp(stamp).astimezone(VANCOUVER).date().isoformat()


def display_name(full: str | None) -> str:
    if not full:
        return "Unknown station"
    return full.split(" ", 1)[1] if full[:4].isdigit() and " " in full else full


def build_stations(con) -> list[dict]:
    """stations.json's station list: every station in v_published_stations,
    busiest first. A station Mobi no longer lists carries offList (Vancouver
    dates); a listed one carries nothing extra (spec 054)."""
    station_years: dict[str, dict[str, int]] = {}
    for r in rows(con, "SELECT * FROM v_station_year ORDER BY station_id, year"):
        station_years.setdefault(r["station_id"], {})[str(r["year"])] = r["trips"]

    name_by_id = {
        r["station_id"]: r["station_name"]
        for r in rows(con, "SELECT station_id, station_name FROM dim_station")
    }

    leisure_by_station = {
        r["station_id"]: r["leisure_share_pct"]
        for r in rows(con, "SELECT * FROM v_station_leisure")
    }

    stations = []
    for r in rows(con, """
        SELECT t.*, p.station_name, p.lat, p.lon, p.capacity, p.first_seen,
               p.nearest_transit_station, p.nearest_transit_m,
               p.listed_now, p.last_listed, p.missing_since, p.last_departure,
               c.connector_score, c.comp_transit_proximity, c.comp_trip_volume,
               c.comp_commute_pattern, c.comp_ebike_share, c.comp_destination_diversity
        FROM v_published_stations p
        JOIN v_station_t12 t USING (station_id)
        JOIN v_connector c USING (station_id)
        ORDER BY t.trips DESC, t.station_id"""):
        station = {
            "id": r["station_id"],
            "name": display_name(r["station_name"]),
            "fullName": r["station_name"],
            "lat": r["lat"],
            "lon": r["lon"],
            "capacity": r["capacity"],
            "firstSeen": str(r["first_seen"])[:7],
            "leisureSharePct": leisure_by_station.get(r["station_id"]),
            "tripsByYear": station_years.get(r["station_id"], {}),
            "trailing12": {
                "trips": r["trips"],
                "ebikeSharePct": r["ebike_share_pct"],
                "commuteSharePct": r["commute_share_pct"],
                "weekendSharePct": r["weekend_share_pct"],
                "distinctDestinations": r["distinct_destinations"],
                "topDestinations": [
                    {
                        "id": d["stationId"],
                        "name": display_name(name_by_id.get(d["stationId"])),
                        "trips": d["trips"],
                    }
                    for d in (r["top_destinations"] or [])
                ],
            },
            "nearestTransit": {
                "name": r["nearest_transit_station"],
                "distanceM": r["nearest_transit_m"],
            },
            "connector": {
                "score": r["connector_score"],
                "components": {
                    "transitProximity": r["comp_transit_proximity"],
                    "tripVolume": r["comp_trip_volume"],
                    "commutePattern": r["comp_commute_pattern"],
                    "ebikeShare": r["comp_ebike_share"],
                    "destinationDiversity": r["comp_destination_diversity"],
                },
            },
        }
        if not r["listed_now"]:
            station["offList"] = {
                "lastListed": vancouver_date(r["last_listed"]),
                "missingSince": vancouver_date(r["missing_since"]),
                "lastTrip": str(r["last_departure"]),
            }
        stations.append(station)

    # One definition, used everywhere: a station the score or the rules saw
    # and the map did not (or the reverse) would be a second rule.
    published = {r["station_id"] for r in rows(con, "SELECT station_id FROM v_published_stations")}
    for view in ("v_connector", "v_opportunity_profile"):
        seen = {r["station_id"] for r in rows(con, f"SELECT station_id FROM {view}")}
        if seen != published:
            raise SystemExit(
                f"{view} holds {len(seen)} stations but v_published_stations holds "
                f"{len(published)}; the published set must be defined once"
            )
    if {s["id"] for s in stations} != published:
        raise SystemExit("stations.json does not hold exactly v_published_stations")
    return stations


def build_station_list(con) -> dict:
    """meta.json's account of the station list: the Vancouver date of the
    newest copy of Mobi's list in the record, and the stations with recent
    trips that cannot be placed (spec 054)."""
    return {
        "asOf": vancouver_date(one(con, "SELECT max(last_listed) FROM station_locations")),
        "cannotPlace": [
            {"id": r["station_id"], "name": display_name(r["station_name"]), "trips": r["trips"]}
            for r in rows(con, "SELECT * FROM v_unplaced_stations ORDER BY trips DESC, station_id")
        ],
    }


PM25_FILE = re.compile(r"pm25-(\d{4})\.csv")


def pm25_overlaps(paths: list[Path]) -> list[str]:
    """Problems with who owns a PM2.5 day; empty when each day and station is
    in one file only, named for the day's year, with at most 24 hours.

    v_pm25_daily groups every pm25-*.csv by day and station, so a day in two
    files would be pooled silently (up to 48 hours and a blended mean). The
    fetcher keeps one owner per day (spec 056); this is the backstop.
    """
    problems: list[str] = []
    files: dict[tuple[str, str], set[str]] = defaultdict(set)
    hours: Counter[tuple[str, str]] = Counter()
    for path in paths:
        match = PM25_FILE.fullmatch(path.name)
        if not match:
            problems.append(f"{path.name} is not named pm25-YEAR.csv")
            continue
        stray = 0
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                key = (row["obs_date"], row["station_name"])
                files[key].add(path.name)
                hours[key] += 1
                stray += not row["obs_date"].startswith(f"{match.group(1)}-")
        if stray:
            problems.append(f"{path.name} holds {stray} rows of another year")
    shared = sorted(key for key, names in files.items() if len(names) > 1)
    if shared:
        day, station = shared[0]
        problems.append(
            f"{len(shared)} day and station pairs are in more than one file "
            f"(first: {day} {station} in {', '.join(sorted(files[shared[0]]))})"
        )
    over = sorted(key for key, n in hours.items() if n > 24)
    if over:
        day, station = over[0]
        problems.append(
            f"{len(over)} day and station pairs have more than 24 hours "
            f"(first: {day} {station}, {hours[over[0]]} hours)"
        )
    return problems


def verify_pm25_inputs(reference: dict, data_raw: Path) -> None:
    """Fail unless the kept PM2.5 files are exactly the manifest's, byte for
    byte, and no two of them share a day (specs 047 and 056).

    Mirrors the ICBC check below: v_pm25_daily globs airquality/pm25-*.csv,
    so a truncated year, a stray file or an overlap would otherwise shift
    smokeDayCount silently instead of failing here.
    """
    manifest_pm25: set[str] = set()
    for _, entry in sorted(reference["years"].items()):
        pm25_path = data_raw / entry["file"]
        if not pm25_path.exists():
            raise SystemExit(f"missing {pm25_path}; run pipeline/airquality_fetch.py")
        if common.sha256_file(pm25_path) != entry["sha256"]:
            raise SystemExit(
                f"{pm25_path.name} does not match its manifest checksum. Do not rebuild over "
                "it: for an unverified year it may be the only copy of days the province's "
                "archive has dropped. Restore the file, or its entry in pipeline/manifest.json, "
                "from the run that wrote it; or delete the file and run "
                "pipeline/airquality_fetch.py to rebuild that year from the archive alone "
                "(pipeline/README.md, Air quality)."
            )
        manifest_pm25.add(pm25_path.name)
    kept = sorted((data_raw / "airquality").glob("pm25-*.csv"))
    on_disk_pm25 = {p.name for p in kept}
    if on_disk_pm25 != manifest_pm25:
        raise SystemExit(
            f"airquality/ holds {sorted(on_disk_pm25)} but the manifest records "
            f"{sorted(manifest_pm25)}; the publish views read every pm25-*.csv"
        )
    problems = pm25_overlaps(kept)
    if problems:
        raise SystemExit("PM2.5 files do not give each day one owner: " + "; ".join(problems))


def last_verified_day(aq_rows: list[dict], through: int | None) -> str:
    """The last verified day with trips, no later than the manifest's
    `verified_through` year: the end of the unbroken run of verified years,
    so a verified year after an unverified gap does not move it (spec 056)."""
    return str(
        max(
            (r["date_key"] for r in aq_rows
             if r["verified"] and (through is None or r["date_key"].year <= through)),
            default="",
        )
    )


def pm25_uncovered(reference: dict) -> list[dict[str, str]]:
    """The day ranges the fetcher could not recover from any source."""
    ranges = [
        {"from": r["from"], "to": r["to"]}
        for entry in reference["years"].values()
        for r in entry.get("uncovered", [])
    ]
    return sorted(ranges, key=lambda r: r["from"])


def build_artifacts(con) -> dict[str, object]:
    window = rows(con, "SELECT * FROM v_window")[0]
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    yearly_membership: dict[int, dict[str, int]] = {}
    for r in rows(con, "SELECT * FROM v_yearly_membership"):
        yearly_membership.setdefault(r["year"], {})[r["membership_group"]] = r["trips"]
    yearly = [
        {
            "year": r["year"],
            "trips": r["trips"],
            "distanceKm": r["distance_km"],
            "medianDurationMin": r["median_duration_min"],
            "ebikeSharePct": r["ebike_share_pct"],
            "activeStations": r["active_stations"],
            "avgTempC": r["avg_temp_c"],
            "membershipMix": yearly_membership.get(r["year"], {}),
        }
        for r in rows(con, "SELECT * FROM v_yearly")
    ]

    monthly = [
        {
            "month": r["month"],
            "trips": r["trips"],
            "ebikeTrips": r["ebike_trips"] if r["trips_with_ebike_flag"] else None,
        }
        for r in rows(con, "SELECT * FROM v_monthly")
    ]

    # months outside the published window are null (no data), not zero trips
    seasonality: dict[int, list[int | None]] = {}
    for r in monthly:
        year, month = int(r["month"][:4]), int(r["month"][5:])
        seasonality.setdefault(year, [None] * 12)[month - 1] = r["trips"]

    hourly: dict[int, dict[str, list[int]]] = {}
    for r in rows(con, "SELECT * FROM v_hourly"):
        hourly.setdefault(r["year"], {"weekday": [0] * 24, "weekend": [0] * 24})[
            r["day_type"]
        ][r["hour"]] = r["trips"]

    weather = [
        {
            "tempBandC": r["temp_band_c"],
            "tripsPerDay": r["trips_per_day"],
            "daysObserved": r["days_observed"],
        }
        for r in rows(con, "SELECT * FROM v_weather")
    ]

    stations = build_stations(con)

    transit = [
        {
            "name": r["name"],
            "line": "Canada Line" if r["name"] in CANADA_LINE else "SkyTrain",
            "area": r["area"],
            "lat": r["lat"],
            "lon": r["lon"],
        }
        for r in rows(con, f"""
            -- multi-line stations (Waterfront, Commercial-Broadway) appear once
            -- per platform in the CoV dataset; collapse to one point per name
            SELECT name, min(area) AS area, avg(lat) AS lat, avg(lon) AS lon
            FROM (
              SELECT f.properties.station AS name, f.properties.geo_local_area AS area,
                     CAST(f.geometry.coordinates[2] AS DOUBLE) AS lat,
                     CAST(f.geometry.coordinates[1] AS DOUBLE) AS lon
              FROM (SELECT unnest(features) AS f
                    FROM read_json_auto(getvariable('data_raw') || '/geo/rapid-transit-stations.geojson'))
            )
            GROUP BY name ORDER BY name""")
    ]

    # Flows: hourly departure/return profiles + balance stats, limited to the
    # station set the app already renders (v_published_stations).
    station_ids = {s["id"] for s in stations}
    flow_profiles: dict[str, dict] = {
        sid: {
            "weekday": {"dep": [0] * 24, "ret": [0] * 24},
            "weekend": {"dep": [0] * 24, "ret": [0] * 24},
        }
        for sid in station_ids
    }
    for r in rows(con, "SELECT * FROM v_station_flows"):
        profile = flow_profiles.get(r["station_id"])
        if profile is None:
            continue
        profile[r["day_type"]]["dep"][r["hour"]] = r["departures"]
        profile[r["day_type"]]["ret"][r["hour"]] = r["returns"]
    balance = {
        r["station_id"]: r
        for r in rows(con, "SELECT * FROM v_station_balance")
    }
    day_counts = rows(con, "SELECT * FROM v_flow_day_counts")[0]
    flows = {
        "networkDailyRebalancing": one(con, "SELECT bikes_per_day FROM v_network_rebalancing"),
        "weekdayCount": day_counts["weekday_count"],
        "weekendCount": day_counts["weekend_count"],
        "stations": [
            {
                "id": s["id"],
                "avgDailyNet": balance.get(s["id"], {}).get("avg_daily_net", 0),
                "avgAbsDailyNet": balance.get(s["id"], {}).get("avg_abs_daily_net", 0),
                "avgPeakSwing": balance.get(s["id"], {}).get("avg_peak_swing", 0),
                **flow_profiles[s["id"]],
            }
            for s in stations
        ],
    }

    # E-bike vs classic + trip-purpose heuristic outputs.
    compare = {
        ("ebike" if r["is_ebike"] else "classic"): {
            "trips": r["trips"],
            "medianDurationMin": r["median_duration_min"],
            "medianDistanceKm": r["median_distance_km"],
            "medianSpeedKmh": r["median_speed_kmh"],
            "medianDetour": r["median_detour"],
        }
        for r in rows(con, "SELECT * FROM v_ebike_compare")
    }
    purpose = rows(con, "SELECT * FROM v_network_purpose")[0]
    ebike = {
        "since": "2022-08",
        "compare": compare,
        "shareByTempBand": [
            {"tempBandC": r["temp_band_c"], "ebikeSharePct": r["ebike_share_pct"]}
            for r in rows(con, "SELECT * FROM v_ebike_share_by_temp")
        ],
        "purpose": {
            "leisureSharePct": purpose["leisure_share_pct"],
            "classifiedTrips": purpose["trips"],
            "definition": "leisure when score >= 4: same-station round trip +3, "
            "weekend +1, midday depart +1, >20min +1 / >40min +2, detour >1.8x +1, "
            "seawall-adjacent endpoint +2",
        },
    }

    # Air quality (spec 045): smoke days against riding. A smoke day needs
    # BOTH stations over BC's 24-hour objective (v_smoke_days); each smoke
    # day's reference is the mean of clear days in the SAME year and month,
    # so seasonality can never masquerade as an air-quality effect.
    #
    aq_reference = common.load_manifest().get("reference", {}).get("bc_env_airquality")
    if not aq_reference:
        raise SystemExit(
            "manifest has no reference.bc_env_airquality; run pipeline/airquality_fetch.py first"
        )
    verify_pm25_inputs(aq_reference, common.DATA_RAW)

    aq_rows = rows(con, """
        WITH daily AS (
          SELECT date_key, count(*) AS trips FROM countable_trips GROUP BY 1
        )
        SELECT s.date_key, s.clark_pm25, s.kensington_pm25, s.verified,
               s.is_smoke, d.trips
        FROM v_smoke_days s
        JOIN daily d USING (date_key)
        ORDER BY s.date_key""")
    clear_by_month: dict[tuple[int, int], list[int]] = {}
    for r in aq_rows:
        if not r["is_smoke"]:
            key = (r["date_key"].year, r["date_key"].month)
            clear_by_month.setdefault(key, []).append(r["trips"])
    smoke_days = []
    for r in aq_rows:
        if not r["is_smoke"]:
            continue
        clear = clear_by_month.get((r["date_key"].year, r["date_key"].month), [])
        # a fair reference needs enough clear days in the same month
        drop_pct = (
            round(100 * (1 - r["trips"] / (sum(clear) / len(clear))), 1)
            if len(clear) >= 5
            else None
        )
        smoke_days.append(
            {
                "date": str(r["date_key"]),
                "pm25": r["clark_pm25"],
                "trips": r["trips"],
                "dropPct": drop_pct,
            }
        )
    drops = sorted(d["dropPct"] for d in smoke_days if d["dropPct"] is not None)
    median_drop = (
        round((drops[len(drops) // 2] + drops[(len(drops) - 1) // 2]) / 2, 1)
        if drops
        else None
    )
    events: dict[int, dict] = {}
    for d in smoke_days:
        year = int(d["date"][:4])
        entry = events.setdefault(year, {"year": year, "days": 0, "drops": []})
        entry["days"] += 1
        if d["dropPct"] is not None:
            entry["drops"].append(d["dropPct"])
    worst = max(smoke_days, key=lambda d: d["pm25"]) if smoke_days else None
    airquality = {
        "primaryStation": "Vancouver Clark Drive",
        "corroboratingStation": "Burnaby Kensington Park",
        # Attribution rides in the artifact, exactly as crashcontext.json
        # does for ICBC, so the app derives it instead of hand-writing it.
        "source": {"catalogueRecord": aq_reference["source"]},
        "licence": aq_reference["licence"],
        "smokeThresholdUgM3": 25,
        "verifiedThrough": last_verified_day(aq_rows, aq_reference.get("verified_through")),
        "coverage": {
            "firstDay": str(aq_rows[0]["date_key"]) if aq_rows else None,
            "lastDay": str(aq_rows[-1]["date_key"]) if aq_rows else None,
            "days": len(aq_rows),
        },
        # Days of a finished year that no file in the province's archive
        # still holds (spec 056). Empty normally; the methodology names them.
        "uncovered": pm25_uncovered(aq_reference),
        "smokeDayCount": len(smoke_days),
        # Two summaries of the same per-day, within-month comparison: the mean
        # is pulled around by the September 2020 event; the median is the
        # typical smoke day. A pooled cross-month ratio is deliberately NOT
        # published: it re-weights by month volume, which the within-month
        # design exists to prevent.
        "avgSmokeDayDropPct": round(sum(drops) / len(drops), 1) if drops else None,
        "medianSmokeDayDropPct": median_drop,
        "worstDay": worst,
        "events": [
            {
                "year": e["year"],
                "days": e["days"],
                "avgDropPct": round(sum(e["drops"]) / len(e["drops"]), 1)
                if e["drops"]
                else None,
            }
            for e in sorted(events.values(), key=lambda e: e["year"])
        ],
        # The chapter's chart: the September 2020 smoke event in daily detail.
        "sept2020": [
            {
                "date": str(r["date_key"]),
                "trips": r["trips"],
                "pm25": r["clark_pm25"],
                "smoke": r["is_smoke"],
            }
            for r in aq_rows
            if "2020-08-24" <= str(r["date_key"]) <= "2020-10-04"
        ],
    }

    # Crash context (spec 046): reported cyclist-involved crashes near each
    # dock. All cyclists, not Mobi riders, and no per-trip rate; see
    # icbc_context for why the ratio is deliberately absent.
    reference = common.load_manifest().get("reference", {}).get("icbc_crashes")
    if not reference:
        raise SystemExit(
            "manifest has no reference.icbc_crashes; run pipeline/icbc_fetch.py first"
        )
    crash_path = common.DATA_RAW / reference["file"]
    if not crash_path.exists():
        raise SystemExit(f"missing {crash_path}; run pipeline/icbc_fetch.py first")
    # Trust the manifest, not the filename: a stale or truncated CSV would
    # otherwise publish silently with the manifest's vintage stamped on it.
    if common.sha256_file(crash_path) != reference["filtered_sha256"]:
        raise SystemExit(
            f"{crash_path.name} does not match its manifest checksum; "
            "re-run pipeline/icbc_fetch.py --force"
        )
    crashes = icbc_context.load_crashes(crash_path)
    if len(crashes) != reference["rows"] or sum(c["weight"] for c in crashes) != reference["crashes"]:
        raise SystemExit(
            f"{crash_path.name} holds {len(crashes)} rows / "
            f"{sum(c['weight'] for c in crashes)} crashes; the manifest records "
            f"{reference['rows']} / {reference['crashes']}"
        )
    vintage = reference["vintage"]
    years_present = {c["year"] for c in crashes}
    if years_present != set(range(vintage["from"], vintage["to"] + 1)):
        raise SystemExit(
            f"crash years {sorted(years_present)} do not match the manifest vintage {vintage}"
        )
    crash_context = icbc_context.build_context(
        crashes,
        [{"id": s["id"], "lat": s["lat"], "lon": s["lon"]} for s in stations],
        reference,
    )

    rule_labels = {
        "dock-capacity-pressure": "Increase dock capacity",
        "ebike-gap": "Prioritize e-bikes",
        "transit-connector-gap": "Promote as transit connector",
        "seasonal-underuse": "Monitor demand",
    }
    opportunities = [
        {
            "rank": r["rank"],
            "stationId": r["station_id"],
            "stationName": display_name(r["station_name"]),
            "rule": r["rule"],
            "type": rule_labels[r["rule"]],
            "priority": r["priority"],
            # the SQL UNION widens evidence structs across rules; drop the null keys
            "evidence": {k: v for k, v in r["evidence"].items() if v is not None},
        }
        for r in rows(con, "SELECT * FROM v_opportunities")
    ]

    metrics = {
        (s, m): v
        for s, m, v in con.execute("SELECT stage, metric, value FROM etl_metrics").fetchall()
    }

    # Station analytics silently losing trips is exactly the failure mode the
    # mid-2025 prefixless files caused; gate on trailing-12-month coverage.
    station_coverage = one(con, """
        SELECT 100.0 * sum(CASE WHEN departure_station_id IS NOT NULL THEN 1 ELSE 0 END)
               / count(*)
        FROM countable_trips
        WHERE trip_month IN (SELECT trip_month FROM v_t12_months)""")
    if station_coverage < 95:
        raise SystemExit(
            f"station-ID coverage over the trailing 12 months is {station_coverage:.1f}% "
            "(minimum 95%); fix the crosswalk before publishing"
        )
    unknown_membership = one(
        con, "SELECT count(*) FROM countable_trips WHERE membership_raw IS NULL"
    )
    meta = {
        "generatedAt": generated_at,
        "sourceWindow": {"firstMonth": window["first_month"], "lastMonth": window["last_month"]},
        "totals": {
            "trips": sum(y["trips"] for y in yearly),
            "distanceKm": sum(y["distanceKm"] for y in yearly),
            "years": len(yearly),
            # every station on the map, listed or not (spec 054)
            "activeStations": len(stations),
            # of those, the ones on Mobi's current list
            "listedStations": sum(1 for s in stations if "offList" not in s),
            "stationsEverSeen": one(con, "SELECT count(*) FROM dim_station"),
            "ebikeSharePctLatestYear": yearly[-1]["ebikeSharePct"] if yearly else None,
        },
        "stationList": build_station_list(con),
        "quality": {
            "rowsLanded": metrics[("extract", "rows_landed")],
            "filesProcessed": metrics[("extract", "files_landed")],
            "headerLayouts": metrics[("extract", "header_layouts")],
            "rowsKept": metrics[("clean", "rows_kept")],
            "droppedBlankStations": metrics[("clean", "rows_dropped_blank_stations")],
            "droppedBadTimestamp": metrics[("clean", "rows_dropped_bad_timestamp")],
            "droppedDuplicates": metrics[("clean", "rows_dropped_duplicates")],
            "rowsFlagged": metrics[("conform", "rows_flagged")],
            "stationIdCoveragePctT12": round(station_coverage, 1),
            "unknownMembershipTrips": unknown_membership,
        },
        "sources": {
            "trips": "https://www.mobibikes.ca/en/system-data",
            "gbfs": station_locations.FEED_URL,
            "cityOfVancouver": "https://opendata.vancouver.ca",
        },
    }

    return {
        "meta.json": meta,
        "yearly.json": yearly,
        "monthly.json": monthly,
        "seasonality.json": [
            {"year": year, "tripsByMonth": months} for year, months in sorted(seasonality.items())
        ],
        "hourly.json": [
            {"year": year, **profiles} for year, profiles in sorted(hourly.items())
        ],
        "weather.json": weather,
        "stations.json": {"stations": stations, "transit": transit},
        "opportunities.json": opportunities,
        "flows.json": flows,
        "ebike.json": ebike,
        "airquality.json": airquality,
        "crashcontext.json": crash_context,
    }


def write_artifacts(artifacts: dict[str, object], out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    total_raw = total_gzip = 0
    for name, payload in artifacts.items():
        blob = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        (out_dir / name).write_bytes(blob + b"\n")
        gz = len(gzip.compress(blob))
        total_raw += len(blob)
        total_gzip += gz
        print(f"{name}: {len(blob) / 1e3:.1f} KB raw / {gz / 1e3:.1f} KB gzip")
    # forecast.json (train_model.py) and geo/land.json (geo_publish.py) ship in
    # the same bundle, so the budget has to see them; counting only what this
    # script writes understated the real payload by ~12 KB.
    for other in sorted(out_dir.rglob("*.json")):
        if other.name in artifacts:
            continue
        blob = other.read_bytes()
        total_raw += len(blob)
        total_gzip += len(gzip.compress(blob))
        print(f"{other.relative_to(out_dir)}: {len(blob) / 1e3:.1f} KB raw (not written here)")
    print(f"TOTAL: {total_raw / 1e3:.1f} KB raw / {total_gzip / 1e3:.1f} KB gzip")
    if total_raw > BUDGET_RAW or total_gzip > BUDGET_GZIP:
        print(
            f"error: over budget ({BUDGET_RAW / 1e3:.0f} KB raw / {BUDGET_GZIP / 1e3:.0f} KB gzip)",
            file=sys.stderr,
        )
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db", type=Path, default=common.REPO_ROOT / "data-warehouse" / "mobi.duckdb"
    )
    args = parser.parse_args()
    con = duckdb.connect(str(args.db))  # read-write: publish views live in the warehouse
    con.execute("SET VARIABLE data_raw = ?", [str(common.DATA_RAW)])
    con.execute((common.PIPELINE_DIR / "sql" / "50_publish.sql").read_text(encoding="utf-8"))
    return write_artifacts(build_artifacts(con), OUT_DIR)


if __name__ == "__main__":
    sys.exit(main())
