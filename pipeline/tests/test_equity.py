"""Spec 048: the equity-catchments artifact, extract, and crosswalk.

Everything here runs from TRACKED files (docs/data/, pipeline/mappings/) so
the suite needs no data-raw/ downloads. Checks that need the raw geometry run
at generation time as hard-fails inside equity_catchments.py; their recorded
outcomes are asserted from the artifact's method.invariants block.
"""

import csv
import json
from pathlib import Path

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


def test_crosswalk_resolves_in_tspr_when_present(crosswalk):
    if not census_fetch.TSPR_CSV.exists():
        pytest.skip("data-raw/translink not present")
    with census_fetch.TSPR_CSV.open(encoding="utf-8-sig") as handle:
        tspr_names = {row["StationName"] for row in csv.DictReader(handle)}
    unresolved = [r["tspr_name"] for r in crosswalk if r["tspr_name"] not in tspr_names]
    assert unresolved == []


def test_crosswalk_resolves_in_bcreg_schedule_when_present(crosswalk):
    if not census_fetch.BCREG_STATIONS.exists():
        pytest.skip("data-raw/geo bcreg parse not present")
    schedule = json.loads(census_fetch.BCREG_STATIONS.read_text(encoding="utf-8"))
    reg_names = {s["name"] for s in schedule["stations"]}
    unresolved = [r["bcreg_name"] for r in crosswalk if r["bcreg_name"] not in reg_names]
    assert unresolved == []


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
    for label in ("covered", "uncovered"):
        for radius in ("union800", "union400"):
            block = artifact["groups"][label][radius]
            for key, share in block["suppressedPopulationShare"].items():
                assert share <= 0.10, f"{label} {radius} {key}"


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
    # Spec 050 re-dated the study once, deliberately, to the frozen dock list
    # (the 2026-07-21 / 261-dock file was overwritten and has no backup).
    # Moving these pins again means replacing docs/data/equity-dock-snapshot.json
    # and its manifest checksum on purpose.
    assert method["dockSnapshot"] == "2026-12-01"
    assert method["dockCount"] == 262
    assert method["dockSource"].startswith("docs/data/equity-dock-snapshot.json")


def test_tier2_recomputes_from_station_rows(artifact):
    """Re-derive the adjudication from the per-station values, independently
    of the tier2 block's own recorded components, at both radii."""
    import statistics

    for radius, key in (("radius800", "catchment800"), ("radius400", "catchment400")):
        block = artifact["tier2"][radius]
        covered = [s[key] for s in artifact["stations"] if s["covered"]]
        uncovered = [s[key] for s in artifact["stations"] if not s["covered"]]
        cov_med = {
            k: statistics.median(r[k] for r in covered)
            for k in ("immigrantShare", "medianHhIncome", "limatShare")
        }
        unc_med = {
            k: statistics.median(r[k] for r in uncovered)
            for k in ("immigrantShare", "medianHhIncome", "limatShare")
        }
        assert block["coveredMedians"] == pytest.approx(cov_med)
        assert block["uncoveredMedians"] == pytest.approx(unc_med)
        individual = sum(
            1 for r in uncovered
            if r["immigrantShare"] > cov_med["immigrantShare"]
            and (
                r["medianHhIncome"] < cov_med["medianHhIncome"]
                or r["limatShare"] > cov_med["limatShare"]
            )
        )
        assert block["individualOnDisadvantageSide"] == individual
        group_pass = unc_med["immigrantShare"] > cov_med["immigrantShare"] and (
            unc_med["medianHhIncome"] < cov_med["medianHhIncome"]
            or unc_med["limatShare"] > cov_med["limatShare"]
        )
        assert block["pass"] == (group_pass and individual >= 6)


def test_tier2_fragility_is_disclosed(artifact):
    """The knife-edge adjudication must stay disclosed in-band: nominal pass
    at 800 m only, failure at 400 m and under the income-only reading.
    These pins are the statistical-honesty review's findings 1-2; if the data
    changes enough to move them, the paper's framing needs re-adjudication."""
    tier2 = artifact["tier2"]
    assert tier2["radius800"]["pass"] is True
    assert tier2["radius800"]["individualOnDisadvantageSide"] == 6
    assert tier2["radius800"]["individualIncomeOnlyReading"] == 5
    assert tier2["radius400"]["pass"] is False
    assert tier2["radius400"]["individualOnDisadvantageSide"] == 5
    assert "fails at the 400 m companion radius" in tier2["disclosure"]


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


# --------------------------------------------------------------------------- #
# Spec 050: the study reads its own frozen dock list, never the live feed.
# --------------------------------------------------------------------------- #

DOCK_SNAPSHOT = common.REPO_ROOT / "docs" / "data" / "equity-dock-snapshot.json"


def test_equity_reads_docks_only_from_the_frozen_snapshot():
    """A routine month must not move the study. download.py rewrites
    data-raw/gbfs/station_information.json and reference.gbfs_station_information
    on every full run, so neither may appear anywhere in equity_catchments.py."""
    import ast

    import equity_catchments

    assert equity_catchments.DOCK_SNAPSHOT == DOCK_SNAPSHOT
    assert common.DATA_RAW not in DOCK_SNAPSHOT.parents

    dock_inputs = [i for i in equity_catchments.INPUTS if i[2] == DOCK_SNAPSHOT]
    assert [(key, field) for key, field, *_ in dock_inputs] == [
        ("equity_dock_snapshot", "derived_sha256")
    ]
    for _key, _field, path, _remedy in equity_catchments.INPUTS:
        assert common.GBFS_DIR not in path.parents, path

    tree = ast.parse(Path(equity_catchments.__file__).read_text(encoding="utf-8"))
    attributes = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    strings = {
        n.value for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, str)
    }
    assert "GBFS_DIR" not in attributes | names
    assert "REFERENCE_SOURCES" not in attributes | names
    assert "gbfs_station_information" not in strings
    # The live file can also be reached by spelling its path out
    # (common.DATA_RAW / "gbfs" / "station_information.json"); the review of
    # spec 050 made exactly that change and every test above still passed.
    assert "DATA_RAW" not in attributes | names
    assert not {"gbfs", "station_information.json"} & strings
    # download.py writes exactly the REFERENCE_SOURCES keys; the frozen key
    # must never join them or the monthly run would overwrite it.
    assert "equity_dock_snapshot" not in common.REFERENCE_SOURCES
    # Spec 054: the station location record moves with every full run too
    # (download.py merges each new feed copy into it), so the study must not
    # read it either, whether through the module, its path constant, or the
    # file name spelled out.
    import station_locations

    for _key, _field, path, _remedy in equity_catchments.INPUTS:
        assert path != station_locations.RECORD, path
    assert "station_locations" not in attributes | names
    assert "RECORD" not in attributes | names
    assert not any(station_locations.RECORD.name in s for s in strings)
    assert not any("station_locations" in s for s in strings)


def test_frozen_dock_snapshot_matches_its_manifest_checksum():
    entry = common.load_manifest()["reference"]["equity_dock_snapshot"]
    assert entry["derived_file"] == "docs/data/equity-dock-snapshot.json"
    assert entry["derived_sha256"] == common.sha256_file(DOCK_SNAPSHOT)
    assert entry["bytes"] == DOCK_SNAPSHOT.stat().st_size
    # The fields a person types when re-dating the study must describe the
    # file that is actually there.
    from datetime import datetime, timezone

    feed = json.loads(DOCK_SNAPSHOT.read_text(encoding="utf-8"))
    stamp = datetime.fromtimestamp(feed["last_updated"], tz=timezone.utc)
    assert entry["docks"] == len(feed["data"]["stations"])
    assert datetime.fromisoformat(entry["feed_last_updated"]) == stamp
    # A verbatim copy of someone else's database is committed here, so its
    # licence travels with it (the feed's system_information declares ODbL-1.0).
    assert entry["licence"]["name"] == "Open Database License 1.0"


def test_artifact_dock_fields_come_from_the_frozen_snapshot(artifact):
    from datetime import datetime, timezone

    feed = json.loads(DOCK_SNAPSHOT.read_text(encoding="utf-8"))
    stamp = datetime.fromtimestamp(feed["last_updated"], tz=timezone.utc)
    assert artifact["method"]["dockSnapshot"] == stamp.date().isoformat()
    assert artifact["method"]["dockFeedLastUpdated"] == stamp.isoformat(timespec="seconds")
    assert artifact["method"]["dockCount"] == len(feed["data"]["stations"])


def test_download_reference_leaves_the_frozen_key_alone(tmp_path, monkeypatch):
    """The monthly GBFS refresh rewrites its own keys and nothing else."""
    import download
    import station_locations

    # Spec 054: an empty station list is now refused before it can reach the
    # station record, so the fake feed lists one station, and the record it
    # merges into is a scratch file, never the committed one.
    def fake_fetch(url, dest):
        dest.write_text(
            '{"data": {"stations": [{"station_id": "0001", "name": "A", '
            '"lat": 49.28, "lon": -123.12, "capacity": 10}]}, "last_updated": 1796091821}',
            encoding="utf-8",
        )
        return "unknown"

    monkeypatch.setattr(common, "DATA_RAW", tmp_path)
    monkeypatch.setattr(station_locations, "RECORD", tmp_path / "station_locations.csv")
    # download_reference saves the manifest once the GBFS step succeeds, so
    # it must be a scratch file too.
    monkeypatch.setattr(common, "MANIFEST_PATH", tmp_path / "manifest.json")
    monkeypatch.setattr(download, "fetch_to_file", fake_fetch)
    frozen = {"derived_file": "docs/data/equity-dock-snapshot.json", "derived_sha256": "abc"}
    manifest = {"trips": {}, "reference": {"equity_dock_snapshot": dict(frozen)}}
    assert download.download_reference(manifest) == []
    assert manifest["reference"]["equity_dock_snapshot"] == frozen
    assert "gbfs_station_information" in manifest["reference"]
