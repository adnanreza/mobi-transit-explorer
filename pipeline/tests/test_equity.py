"""Spec 048: the equity-catchments artifact, extract, and crosswalk.

Everything here runs from TRACKED files (docs/data/, pipeline/mappings/) so
the suite needs no data-raw/ downloads. Checks that need the raw geometry run
at generation time as hard-fails inside equity_catchments.py; their recorded
outcomes are asserted from the artifact's method.invariants block.
"""

import csv
import json

import pytest

import common
import census_fetch

ARTIFACT = common.REPO_ROOT / "docs" / "data" / "equity-catchments.json"
EXTRACT = census_fetch.EXTRACT_PATH
CROSSWALK = common.PIPELINE_DIR / "mappings" / "transit-station-names.csv"


@pytest.fixture(scope="module")
def artifact():
    return json.loads(ARTIFACT.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def extract_rows():
    with EXTRACT.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


@pytest.fixture(scope="module")
def crosswalk():
    with CROSSWALK.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


# --------------------------------------------------------------------------- #
# Crosswalk: all twenty stations resolve across all three naming regimes.
# --------------------------------------------------------------------------- #

def test_crosswalk_has_all_twenty_stations(crosswalk):
    assert len(crosswalk) == 20
    for column in ("geojson_name", "tspr_name", "bcreg_name", "display_name", "lines"):
        values = [row[column] for row in crosswalk]
        assert all(values), f"blank {column}"
        if column != "lines":  # line assignments legitimately repeat
            assert len(set(values)) == 20, f"duplicate {column}"


def test_crosswalk_matches_geojson_when_present(crosswalk):
    geojson = common.GEO_DIR / "rapid-transit-stations.geojson"
    if not geojson.exists():
        pytest.skip("data-raw/geo not present")
    names = {
        f["properties"]["station"]
        for f in json.loads(geojson.read_text(encoding="utf-8"))["features"]
    }
    assert {row["geojson_name"] for row in crosswalk} == names


# --------------------------------------------------------------------------- #
# Extract: reconstruction to the published CSD totals (join/ID/unit check).
# --------------------------------------------------------------------------- #

def test_extract_covers_cd_5915(extract_rows):
    das = [r for r in extract_rows if r["level"] == "DA"]
    assert len(das) == 3590
    assert sum(1 for r in das if r["csduid"] == "5915022") == 1016


def test_cov_population_reconstructs_exactly(extract_rows):
    das = [r for r in extract_rows if r["level"] == "DA" and r["csduid"] == "5915022"]
    csd = next(r for r in extract_rows if r["level"] == "CSD")
    total = sum(int(r["population"]) for r in das if r["population"])
    assert total == int(csd["population"]) == 662248


def test_long_form_counts_reconstruct_within_rounding(extract_rows):
    """Base-5 random rounding: DA sums must land near the CSD value.

    Tolerance: every DA count is rounded to base 5, so the sum of n DAs can
    drift by at most 2.5 * n in the worst case; in practice drift is far
    smaller. 0.5% of the CSD value comfortably covers it and still catches
    wrong characteristic IDs or unit mistakes (those miss by integer factors).
    """
    das = [r for r in extract_rows if r["level"] == "DA" and r["csduid"] == "5915022"]
    csd = next(r for r in extract_rows if r["level"] == "CSD")
    for column in ("renter_households", "immigrants", "vismin", "commute_transit"):
        total = sum(float(r[column]) for r in das if r[column])
        published = float(csd[column])
        assert abs(total - published) <= 0.005 * published, column


def test_suppressed_income_das_are_rare_in_cov(extract_rows):
    das = [r for r in extract_rows if r["level"] == "DA" and r["csduid"] == "5915022"]
    suppressed = sum(1 for r in das if not r["median_hh_income"])
    assert suppressed / len(das) < 0.05


# --------------------------------------------------------------------------- #
# Artifact: structure, the pinned claims, and the generation-time invariants.
# --------------------------------------------------------------------------- #

def test_artifact_has_twenty_stations_split_twelve_eight(artifact):
    stations = artifact["stations"]
    assert len(stations) == 20
    covered = [s for s in stations if s["covered"]]
    assert len(covered) == 12
    # The binary split from the statutory coordinates: nothing in between.
    assert max(s["nearestDockM"] for s in covered) < 500
    assert min(s["nearestDockM"] for s in stations if not s["covered"]) > 1000


def test_uncovered_boardings_pin(artifact):
    """Tier 1 of the pre-registered go/no-go: the demand at dockless stations."""
    uncovered = artifact["groups"]["uncovered"]
    assert uncovered["weekdayBoardings"] == 60845
    joyce = next(s for s in artifact["stations"] if s["display"] == "Joyce–Collingwood")
    assert joyce["weekdayBoardings"] == 15164
    assert joyce["nearestDockM"] == 3067


def test_generation_invariants_recorded_and_clean(artifact):
    invariants = artifact["method"]["invariants"]
    assert invariants["tilingMaxResidual"] < 1e-6
    recon = invariants["populationReconstruction"]
    assert recon["covDaSum"] == recon["csdPublished"] == 662248


def test_suppression_below_gate_everywhere(artifact):
    for station in artifact["stations"]:
        for radius in ("catchment800", "catchment400"):
            for key, share in station[radius]["suppressedPopulationShare"].items():
                assert share <= 0.10, f"{station['display']} {radius} {key}"


def test_every_share_is_a_valid_fraction(artifact):
    share_keys = [
        "limatShare", "immigrantShare", "recentImmigrantShare", "visibleMinorityShare",
        "renterShare", "shelterBurdenShare", "age15to24Share", "transitCommuteShare",
    ]
    for station in artifact["stations"]:
        for radius in ("catchment800", "catchment400"):
            row = station[radius]
            for key in share_keys:
                assert row[key] is None or 0.0 <= row[key] <= 1.0, f"{station['display']} {key}"
            assert row["population"] > 0


def test_group_unions_smaller_than_disc_sums(artifact):
    """The dissolve actually dissolved: overlapping discs shrink to a union."""
    for label in ("covered", "uncovered"):
        for radius in (800, 400):
            union = artifact["groups"][label][f"union{radius}"]
            assert union["unionAreaM2"] <= union["sumOfDiscsAreaM2"]
    # Downtown overlap is heavy at 800 m; the covered union must be well below.
    covered800 = artifact["groups"]["covered"]["union800"]
    assert covered800["unionAreaM2"] < 0.8 * covered800["sumOfDiscsAreaM2"]


def test_licence_attributions_verbatim(artifact):
    attributions = {entry["attribution"] for entry in artifact["licences"]}
    assert (
        "Adapted from Statistics Canada, Census Profile, 2021 Census of "
        "Population (98-401-X2021006) and 2021 Census geography products. "
        "This does not constitute an endorsement by Statistics Canada of "
        "this product."
    ) in attributions
    # The dash is U+2013.
    assert (
        "Contains information licensed under the Open Government Licence – TransLink."
    ) in attributions


def test_method_metadata_pins_the_registered_choices(artifact):
    method = artifact["method"]
    assert method["crs"] == "EPSG:3157"
    assert method["radiiM"] == [800, 400]
    assert method["quadSegs"] == 64
    assert method["coordinateSource"].startswith("BC Reg 265/2023")
    assert method["dockSnapshot"] == "2026-07-21"
    assert method["dockCount"] == 261


def test_tier2_adjudication_recorded(artifact):
    tier2 = artifact["tier2"]
    assert set(tier2["dimensionPass"]) == {"immigrantShare", "medianHhIncome", "limatShare"}
    group_pass = tier2["dimensionPass"]["immigrantShare"] and (
        tier2["dimensionPass"]["medianHhIncome"] or tier2["dimensionPass"]["limatShare"]
    )
    assert tier2["pass"] == (group_pass and tier2["individualOnDisadvantageSide"] >= 6)


def test_baseline_matches_published_csd_values(artifact):
    baseline = artifact["baseline"]
    assert baseline["population"] == 662248
    assert baseline["medianHhIncome"] == 82000
    # Published prevalence is 13.2%; ours derives from count/universe.
    assert abs(baseline["limatShare"] - 0.132) < 0.001


def test_manifest_records_all_five_sources():
    reference = common.load_manifest()["reference"]
    for key in (
        "statcan_da_boundaries", "statcan_census_profile_2021_bc",
        "statcan_gaf_2021", "translink_tspr_2025", "bc_reg_265_2023",
    ):
        entry = reference[key]
        assert entry["file"] and entry["sha256"] and entry["fetched_at"], key
        assert entry["licence"]["url"], key
    # Subset-on-ingest sources carry the derived checksum pair (icbc pattern).
    profile = reference["statcan_census_profile_2021_bc"]
    assert profile["derived_file"] == "docs/data/census-extract-5915.csv"
    assert profile["derived_sha256"] == common.sha256_file(EXTRACT)
