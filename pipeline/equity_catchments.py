"""Station catchment equity artifact (spec 048).

For each of the twenty rapid-transit stations in the City of Vancouver:
walking-catchment census profile (2021 DA-level), TransLink boardings, and
nearest-Mobi-dock distance. Catchments are 800 m (with a 400 m companion)
straight-line buffers centred on the statutory coordinates in BC Reg
265/2023's Schedule — the legally prescribed construction for Vancouver
transit-oriented areas; rail tiers are 200/400/800 m.

Method (all pre-registered in docs/features/048-station-catchment-equity.md):
  - Areal interpolation: each DA contributes population x (share of DA area
    inside the buffer). Uniform within-DA density is assumed and stated.
  - Every rate divides a numerator by ITS OWN census universe. Median
    household income aggregates as the household-weighted mean of DA medians
    and is labelled exactly that; average household income is the robustness
    companion.
  - Suppressed DAs (StatCan publishes 'x'/blank) are excluded from both the
    numerator and the denominator of the affected measure; each measure
    carries the population share it lost to suppression, gated at 10%.
  - Group summaries aggregate over the DISSOLVED UNION of each group's
    buffers so overlapping downtown catchments never double-count residents;
    per-station medians are reported alongside.
  - Geometry in EPSG:3157 (NAD83(CSRS) / UTM 10N); buffers quad_segs=64;
    nearest-dock distances haversine, matching the project convention.

Docks come from docs/data/equity-dock-snapshot.json, a committed byte-for-byte
copy of the Mobi GBFS station_information feed, and from nowhere else. The
monthly refresh (download.py) rewrites the live copy under data-raw/gbfs/ on
every run; reading that copy here let a routine data month re-date the study
(spec 050). Re-dating the study means replacing the frozen file and its
manifest checksum (reference.equity_dock_snapshot) on purpose.

Hard-fails (the 045/047 pattern: stop rather than guess): manifest checksum
mismatch on any input, a crosswalk miss, tiling residual above tolerance,
weights outside [0,1], population reconstruction failure against the
published CSD 5915022 count, or suppression above the gate.

Adapted from Statistics Canada, Census Profile, 2021 Census of Population
(98-401-X2021006) and 2021 Census geography products. This does not
constitute an endorsement by Statistics Canada of this product.
Contains information licensed under the Open Government Licence – TransLink.

Usage: python pipeline/equity_catchments.py
"""

from __future__ import annotations

import csv
import json
import math
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

import pyproj
import shapely
from shapely.geometry import Point, shape
from shapely.ops import transform as shp_transform, unary_union
from shapely.strtree import STRtree

import common
import census_fetch

OUT = common.REPO_ROOT / "docs" / "data" / "equity-catchments.json"
CROSSWALK = common.PIPELINE_DIR / "mappings" / "transit-station-names.csv"
# The study's own frozen dock list (spec 050). Never common.GBFS_DIR: that
# copy is refreshed by download.py every month.
DOCK_SNAPSHOT = common.REPO_ROOT / "docs" / "data" / "equity-dock-snapshot.json"

_CENSUS_REMEDY = "run pipeline/census_fetch.py"
_DOCK_REMEDY = (
    "restore docs/data/equity-dock-snapshot.json from git; replacing it re-dates "
    "the study and needs a new reference.equity_dock_snapshot.derived_sha256"
)
# Every input, checksummed against the manifest before a row is read:
# (manifest reference key, checksum field, path, how to restore it).
INPUTS = [
    ("statcan_da_boundaries", "derived_sha256", census_fetch.DA_GEOMETRY, _CENSUS_REMEDY),
    ("statcan_census_profile_2021_bc", "derived_sha256", census_fetch.EXTRACT_PATH, _CENSUS_REMEDY),
    ("translink_tspr_2025", "sha256", census_fetch.TSPR_CSV, _CENSUS_REMEDY),
    ("bc_reg_265_2023", "derived_sha256", census_fetch.BCREG_STATIONS, _CENSUS_REMEDY),
    ("equity_dock_snapshot", "derived_sha256", DOCK_SNAPSHOT, _DOCK_REMEDY),
]

RADII = (800, 400)
QUAD_SEGS = 64
COVERED_THRESHOLD_M = 500  # matches the site's DOCKED_TRANSIT_RADIUS_M
SUPPRESSION_GATE = 0.10
# A missed DA registers at 1e-4 or worse (a few hundred m² against a ~2 km²
# buffer); observed floating-point/GEOS residual is ~8e-7. 1e-5 separates the
# two regimes with headroom for GEOS patch releases inside the pinned minor.
TILING_TOLERANCE = 1e-5
BOARDINGS_YEAR = "2024"
# The two covered stations whose buffers touch the Downtown Eastside; the
# pre-registered Tier 2 sensitivity recomputes covered medians without them.
DTES_ADJACENT = {"Stadium–Chinatown", "Main Street–Science World"}

_TO_3157 = pyproj.Transformer.from_crs("EPSG:3347", "EPSG:3157", always_xy=True).transform
_LL_TO_3157 = pyproj.Transformer.from_crs("EPSG:4326", "EPSG:3157", always_xy=True).transform


def fail(message: str) -> None:
    raise SystemExit(f"equity_catchments: {message}")


def verify_against_manifest() -> dict:
    """Every input must exist and match its manifest checksum before a row is read."""
    manifest = common.load_manifest()
    reference = manifest.get("reference", {})
    for key, field, path, remedy in INPUTS:
        entry = reference.get(key)
        if not entry or field not in entry:
            fail(f"manifest has no reference.{key}.{field}; {remedy}")
        if not path.exists():
            fail(f"missing {path}; {remedy}")
        if common.sha256_file(path) != entry[field]:
            fail(f"{path.name} does not match its manifest checksum; {remedy}")
    return reference


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle metres, lat-first — the argument order icbc_context.py and
    src/data/index.ts already use; a second convention in the same package
    would invite transposed call sites."""
    rad = math.pi / 180
    h = (
        math.sin((lat2 - lat1) * rad / 2) ** 2
        + math.cos(lat1 * rad) * math.cos(lat2 * rad) * math.sin((lon2 - lon1) * rad / 2) ** 2
    )
    return 2 * 6371000 * math.asin(math.sqrt(h))


def load_stations() -> list[dict]:
    """Crosswalk-join the three station sources; hard-fail on any miss (n=20)."""
    with CROSSWALK.open(encoding="utf-8") as handle:
        crosswalk = list(csv.DictReader(handle))
    if len(crosswalk) != 20:
        fail(f"crosswalk has {len(crosswalk)} rows, expected 20")

    reg = json.loads(census_fetch.BCREG_STATIONS.read_text(encoding="utf-8"))
    reg_by_name = {s["name"]: s for s in reg["stations"]}

    with census_fetch.TSPR_CSV.open(encoding="utf-8-sig") as handle:
        boardings = {
            row["StationName"]: row
            for row in csv.DictReader(handle)
            if row["CalendarYear"] == BOARDINGS_YEAR
        }

    stations = []
    for row in crosswalk:
        reg_station = reg_by_name.get(row["bcreg_name"])
        tspr_row = boardings.get(row["tspr_name"])
        if reg_station is None:
            fail(f"crosswalk bcreg_name not in Schedule: {row['bcreg_name']!r}")
        if tspr_row is None:
            fail(f"crosswalk tspr_name not in TSPR {BOARDINGS_YEAR}: {row['tspr_name']!r}")
        stations.append(
            {
                "display": row["display_name"],
                "lines": row["lines"].split("; "),
                "lon": reg_station["lon"],
                "lat": reg_station["lat"],
                "weekdayBoardings": round(float(tspr_row["AvgStationBrdgs_MF"])),
                "annualBoardings": round(float(tspr_row["AnnualStationBrdgs"])),
            }
        )
    return sorted(stations, key=lambda s: s["display"])


def load_das() -> tuple[list[str], list, dict[str, dict]]:
    """DA polygons reprojected to EPSG:3157 plus the extract's census values."""
    geometry = json.loads(census_fetch.DA_GEOMETRY.read_text(encoding="utf-8"))
    if geometry["crs"] != "EPSG:3347":
        fail(f"da-5915.json CRS is {geometry['crs']}, expected EPSG:3347")

    with census_fetch.EXTRACT_PATH.open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    values = {r["geoid"]: r for r in rows if r["level"] == "DA"}
    baseline = next(r for r in rows if r["level"] == "CSD")

    ids, polygons = [], []
    for dauid, geom in geometry["das"].items():
        if dauid not in values:
            fail(f"DA {dauid} has geometry but no extract row")
        ids.append(dauid)
        polygons.append(shp_transform(_TO_3157, shape(geom)))
    if len(ids) != len(values):
        fail(f"{len(values)} extract DAs but {len(ids)} geometries")
    return ids, polygons, {"values": values, "baseline": baseline}


def num(row: dict, column: str) -> float | None:
    """A census value, or None when StatCan suppressed it ('x', 'F', '..', '')."""
    raw = row.get(column, "")
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


# share measures: (output key, numerator column(s), universe column)
SHARES = [
    ("limatShare", ("limat_count",), "limat_universe"),
    ("immigrantShare", ("immigrants",), "immigration_universe"),
    ("recentImmigrantShare", ("immigrants_2016_2021",), "immigration_universe"),
    ("visibleMinorityShare", ("vismin",), "vismin_universe"),
    ("renterShare", ("renter_households",), "tenure_households"),
    ("shelterBurdenShare", ("shelter_30pct",), "shelter_households"),
    ("age15to24Share", ("age_15_19", "age_20_24"), "age_universe"),
    ("transitCommuteShare", ("commute_transit",), "commute_universe"),
]
# weighted-mean measures: (output key, value column, weight column)
MEANS = [
    ("medianHhIncome", "median_hh_income", "income_households"),
    ("avgHhIncome", "avg_hh_income", "avg_income_households"),
]


def profile_polygon(polygon, ids, polygons, tree, values) -> dict:
    """Areal-interpolated census profile of one polygon (a buffer or a union)."""
    weights: list[tuple[str, float, float]] = []  # (dauid, weight, intersect m2)
    covered_area = 0.0
    for idx in tree.query(polygon):
        da_poly = polygons[idx]
        intersection = polygon.intersection(da_poly)
        if intersection.is_empty:
            continue
        w = intersection.area / da_poly.area
        if not 0.0 <= w <= 1.0 + 1e-9:
            fail(f"weight {w} outside [0,1] for DA {ids[idx]}")
        weights.append((ids[idx], min(w, 1.0), intersection.area))
        covered_area += intersection.area

    total_pop = sum(w * (num(values[d], "population") or 0.0) for d, w, _ in weights)
    cov_area = sum(a for d, _, a in weights if values[d]["csduid"] == census_fetch.COV_CSD)

    out = {
        "population": round(total_pop),
        "daCount": len(weights),
        "landAreaM2": round(covered_area),
        "covAreaShare": round(cov_area / covered_area, 4) if covered_area else None,
    }
    suppressed = {}
    for key, numerators, universe in SHARES:
        needed = list(numerators) + [universe]
        good_num = good_den = supp_pop = 0.0
        for dauid, w, _ in weights:
            row = values[dauid]
            vals = [num(row, c) for c in needed]
            pop = num(row, "population") or 0.0
            if any(v is None for v in vals):
                supp_pop += w * pop
                continue
            good_num += w * sum(vals[:-1])
            good_den += w * vals[-1]
        out[key] = round(good_num / good_den, 4) if good_den else None
        suppressed[key] = round(supp_pop / total_pop, 4) if total_pop else 0.0
    for key, value_col, weight_col in MEANS:
        acc = wacc = supp_pop = 0.0
        for dauid, w, _ in weights:
            row = values[dauid]
            value, households = num(row, value_col), num(row, weight_col)
            pop = num(row, "population") or 0.0
            if value is None or households is None:
                supp_pop += w * pop
                continue
            acc += w * households * value
            wacc += w * households
        out[key] = round(acc / wacc) if wacc else None
        suppressed[key] = round(supp_pop / total_pop, 4) if total_pop else 0.0
    out["suppressedPopulationShare"] = suppressed
    worst = max(suppressed.values(), default=0.0)
    if worst > SUPPRESSION_GATE:
        fail(f"suppressed population share {worst} exceeds the {SUPPRESSION_GATE} gate")
    return out


def tier2_at(stations: list[dict], radius_key: str) -> dict:
    """The pre-registered rule evaluated at one radius.

    The individual clause is implemented with the OR reading of "income and
    LIM-AT count as one dimension" (a station is on the disadvantage side if
    its income is below OR its LIM-AT above the covered median). The stricter
    income-only count is reported alongside so the paper can disclose that
    the adjudication is not robust to the reading — the statistical-honesty
    review showed the two readings disagree."""
    covered = [s for s in stations if s["covered"]]
    uncovered = [s for s in stations if not s["covered"]]

    def medians(group, exclude=frozenset()):
        rows = [s[radius_key] for s in group if s["display"] not in exclude]
        return {
            "immigrantShare": statistics.median(r["immigrantShare"] for r in rows),
            "medianHhIncome": statistics.median(r["medianHhIncome"] for r in rows),
            "limatShare": statistics.median(r["limatShare"] for r in rows),
        }

    cov_med, unc_med = medians(covered), medians(uncovered)
    dims = {
        "immigrantShare": unc_med["immigrantShare"] > cov_med["immigrantShare"],
        "medianHhIncome": unc_med["medianHhIncome"] < cov_med["medianHhIncome"],
        "limatShare": unc_med["limatShare"] > cov_med["limatShare"],
    }
    group_pass = dims["immigrantShare"] and (dims["medianHhIncome"] or dims["limatShare"])

    individual = income_only = 0
    for s in uncovered:
        row = s[radius_key]
        if row["immigrantShare"] > cov_med["immigrantShare"]:
            if row["medianHhIncome"] < cov_med["medianHhIncome"]:
                income_only += 1
                individual += 1
            elif row["limatShare"] > cov_med["limatShare"]:
                individual += 1

    return {
        "coveredMedians": cov_med,
        "uncoveredMedians": unc_med,
        "coveredMediansExDtes": medians(covered, DTES_ADJACENT),
        "dimensionPass": dims,
        "individualOnDisadvantageSide": individual,
        "individualIncomeOnlyReading": income_only,
        "pass": bool(group_pass and individual >= 6),
    }


def tier2(stations: list[dict]) -> dict:
    """Both statutory radii adjudicated and the fragility stated in-band."""
    at800 = tier2_at(stations, "catchment800")
    at400 = tier2_at(stations, "catchment400")
    return {
        "rule": (
            "uncovered-8 median on the disadvantage side of the covered-12 median on "
            "immigrant share AND at least one of {median household income, LIM-AT} "
            "(income and LIM-AT count as one dimension), AND at least 6 of 8 uncovered "
            "stations individually on the disadvantage side of those dimensions; "
            "primary radius 800 m (the statutory outer tier)"
        ),
        "radius800": at800,
        "radius400": at400,
        "disclosure": (
            "The 800 m pass is knife-edge: exactly 6/8, with the sixth station "
            "qualifying via a 0.4 pp LIM-AT margin on a dimension whose group-level "
            "direction is reversed; the rule fails at the 400 m companion radius and "
            "under the income-only reading of the individual clause. The robust "
            "contrast, stable across radii, readings, and estimators, is immigrant "
            "share and visible-minority share."
        ),
    }


def main() -> int:
    verify_against_manifest()
    stations = load_stations()
    ids, polygons, extract = load_das()
    values, baseline = extract["values"], extract["baseline"]
    tree = STRtree(polygons)
    land_union = unary_union(polygons)

    gbfs = json.loads(DOCK_SNAPSHOT.read_text(encoding="utf-8"))
    docks = gbfs["data"]["stations"]
    dock_coords = [(d["lat"], d["lon"]) for d in docks]
    # Derived from the frozen feed's own last_updated, not hand-written: when
    # the frozen file is replaced on purpose, this date follows it.
    dock_feed_updated = datetime.fromtimestamp(gbfs["last_updated"], tz=timezone.utc)
    # dockSnapshot is the UTC date of that stamp. A feed fetched on a Vancouver
    # evening carries the next day's date, so the artifact also records the
    # full timestamp and nobody has to guess which calendar the date is in.
    dock_snapshot = dock_feed_updated.date().isoformat()

    max_tiling_residual = 0.0
    for station in stations:
        station["nearestDockM"] = round(
            min(haversine_m(station["lat"], station["lon"], lat, lon) for lat, lon in dock_coords)
        )
        station["covered"] = station["nearestDockM"] < COVERED_THRESHOLD_M
        centre = shp_transform(_LL_TO_3157, Point(station["lon"], station["lat"]))
        for radius in RADII:
            buffer_poly = centre.buffer(radius, quad_segs=QUAD_SEGS)
            profile = profile_polygon(buffer_poly, ids, polygons, tree, values)
            # Tiling invariant: the weighted pieces must add up to the buffer's
            # land area (buffer ∩ union of all DA polygons). Catches missed DAs.
            land_area = buffer_poly.intersection(land_union).area
            residual = abs(profile["landAreaM2"] - land_area) / land_area if land_area else 0.0
            max_tiling_residual = max(max_tiling_residual, residual)
            if residual > TILING_TOLERANCE:
                fail(f"tiling residual {residual:.2e} at {station['display']} r={radius}")
            station[f"catchment{radius}"] = profile

    covered_names = sorted(s["display"] for s in stations if s["covered"])
    if len(covered_names) != 12:
        fail(f"expected the 12/8 split, got {len(covered_names)} covered")

    # Group summaries over dissolved unions (each resident counted once).
    groups: dict[str, dict] = {}
    for label, members in (
        ("covered", [s for s in stations if s["covered"]]),
        ("uncovered", [s for s in stations if not s["covered"]]),
    ):
        entry: dict = {"stations": [s["display"] for s in members]}
        for radius in RADII:
            buffers = [
                shp_transform(_LL_TO_3157, Point(s["lon"], s["lat"])).buffer(radius, quad_segs=QUAD_SEGS)
                for s in members
            ]
            union = unary_union(buffers)
            profile = profile_polygon(union, ids, polygons, tree, values)
            profile["unionAreaM2"] = round(union.area)
            profile["sumOfDiscsAreaM2"] = round(sum(b.area for b in buffers))
            entry[f"union{radius}"] = profile
            entry[f"stationMedians{radius}"] = {
                key: round(statistics.median(s[f"catchment{radius}"][key] for s in members), 4)
                for key, *_ in SHARES
            } | {
                key: round(statistics.median(s[f"catchment{radius}"][key] for s in members))
                for key, *_ in MEANS
            }
        entry["weekdayBoardings"] = sum(s["weekdayBoardings"] for s in members)
        groups[label] = entry

    # Reconstruction invariant: CoV DA populations must sum to the published
    # CSD count exactly (100% data is not rounded).
    cov_sum = sum(
        int(r["population"]) for r in values.values()
        if r["csduid"] == census_fetch.COV_CSD and r["population"]
    )
    csd_pop = int(baseline["population"])
    if cov_sum != csd_pop:
        fail(f"CoV DA population sum {cov_sum} != CSD 5915022 population {csd_pop}")

    baseline_out = {
        "population": csd_pop,
        "medianHhIncome": round(float(baseline["median_hh_income"])),
        "avgHhIncome": round(float(baseline["avg_hh_income"])),
        "limatShare": round(float(baseline["limat_count"]) / float(baseline["limat_universe"]), 4),
        "immigrantShare": round(float(baseline["immigrants"]) / float(baseline["immigration_universe"]), 4),
        "recentImmigrantShare": round(float(baseline["immigrants_2016_2021"]) / float(baseline["immigration_universe"]), 4),
        "visibleMinorityShare": round(float(baseline["vismin"]) / float(baseline["vismin_universe"]), 4),
        "renterShare": round(float(baseline["renter_households"]) / float(baseline["tenure_households"]), 4),
        "shelterBurdenShare": round(float(baseline["shelter_30pct"]) / float(baseline["shelter_households"]), 4),
        "age15to24Share": round(
            (float(baseline["age_15_19"]) + float(baseline["age_20_24"])) / float(baseline["age_universe"]), 4
        ),
        "transitCommuteShare": round(float(baseline["commute_transit"]) / float(baseline["commute_universe"]), 4),
    }

    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "spec": "048",
        "method": {
            "coordinateSource": "BC Reg 265/2023 Schedule (statutory TOA centre points)",
            "coordinateDatum": (
                "the regulation states no datum; coordinates treated as WGS84 "
                "(a NAD83(CSRS) reading differs by ~1 m here, immaterial at these margins)"
            ),
            "crs": "EPSG:3157",
            "radiiM": list(RADII),
            "quadSegs": QUAD_SEGS,
            "coveredThresholdM": COVERED_THRESHOLD_M,
            "nearestDockMethod": "haversine to all docks in the GBFS snapshot",
            "dockSource": (
                "docs/data/equity-dock-snapshot.json, a frozen copy of the Mobi GBFS 2.2 "
                "station_information feed, which its publisher offers under ODbL-1.0 (spec 050)"
            ),
            "dockSnapshot": dock_snapshot,
            "dockFeedLastUpdated": dock_feed_updated.isoformat(timespec="seconds"),
            "dockCount": len(dock_coords),
            "boardings": f"TSPR 2025 CSV, calendar {BOARDINGS_YEAR}, average weekday (M-F)",
            "arealInterpolation": "DA weight = population x (DA area share inside buffer); uniform within-DA density assumed",
            "incomeAggregation": "household-weighted mean of DA median household incomes",
            "suppressionRule": "suppressed DAs excluded from numerator and denominator; population share recorded per measure; gate 0.10",
            "censusCaveats": [
                "2021 income describes the 2020 income year; pandemic transfers lowered low-income prevalence (StatCan, The Daily 2022-07-13)",
                "transit-commute shares reflect May 2021 pandemic commuting and are excluded from the Tier 2 rule",
                "counts randomly rounded to base 5 by StatCan",
                "tenure, shelter, immigration, visible-minority, and commuting measures are 25%-sample (long-form) data and carry sampling variability; income and LIM-AT are 100% data",
            ],
            "versions": {"shapely": shapely.__version__, "pyproj": pyproj.__version__},
            "invariants": {
                # Two significant figures: enough to see the headroom against
                # TILING_TOLERANCE, coarse enough that a GEOS patch bump does
                # not break the byte-for-byte freshness comparison.
                "tilingMaxResidual": float(f"{max_tiling_residual:.1e}"),
                "populationReconstruction": {"covDaSum": cov_sum, "csdPublished": csd_pop},
            },
        },
        "licences": [census_fetch.STATCAN_LICENCE, census_fetch.TRANSLINK_LICENCE],
        "baseline": baseline_out,
        "stations": [
            {k: s[k] for k in (
                "display", "lines", "lon", "lat", "covered", "nearestDockM",
                "weekdayBoardings", "annualBoardings", "catchment800", "catchment400",
            )}
            for s in stations
        ],
        "groups": groups,
        "tier2": tier2(stations),
    }

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    # OUT may be redirected outside the repo by check_freshness; print as-is then.
    try:
        shown = OUT.relative_to(common.REPO_ROOT)
    except ValueError:
        shown = OUT
    print(f"wrote {shown}")
    print(f"  covered {len(covered_names)} / uncovered {20 - len(covered_names)}")
    print(f"  uncovered weekday boardings: {groups['uncovered']['weekdayBoardings']:,}")
    print(f"  tiling max residual: {max_tiling_residual:.2e}")
    tier = payload["tier2"]
    print(
        f"  tier2: 800 m pass={tier['radius800']['pass']} "
        f"({tier['radius800']['individualOnDisadvantageSide']}/8, "
        f"income-only {tier['radius800']['individualIncomeOnlyReading']}/8); "
        f"400 m pass={tier['radius400']['pass']} "
        f"({tier['radius400']['individualOnDisadvantageSide']}/8)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
