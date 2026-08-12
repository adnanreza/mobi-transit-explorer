import common
import inventory


def make_csv(tmp_path, period, content=None):
    if content is None:
        content = b"a,b\n" + f"{period},1\n".encode() * 50_000
    path = tmp_path / f"{period}.csv"
    path.write_bytes(content)
    return path, common.sha256_file(path)


def test_count_csv_rows(tmp_path):
    path = tmp_path / "x.csv"
    path.write_bytes(b"h1,h2\nr,1\nr,2\nr,3\n")
    assert inventory.count_csv_rows(path) == 3


def test_count_csv_rows_cr_only(tmp_path):
    path = tmp_path / "cr.csv"
    path.write_bytes(b"\xef\xbb\xbfh1,h2\rr,1\rr,2\r")
    assert inventory.count_csv_rows(path) == 2


def test_collect_passes_on_healthy_archive(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "TRIPS_DIR", tmp_path)
    trips = {}
    for period in ("2017", "2018-01"):
        _, sha = make_csv(tmp_path, period)
        trips[period] = {"drive_id": "X", "format": "csv", "sha256": sha}
    records, issues = inventory.collect({"trips": trips, "reference": {}})
    assert issues == []
    assert [r["period"] for r in records] == ["2017", "2018-01"]
    assert records[0]["rows"] == 50_000


def test_collect_flags_gaps_small_files_and_mismatches(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "TRIPS_DIR", tmp_path)
    _, sha_jan = make_csv(tmp_path, "2018-01")
    small_path, small_sha = make_csv(tmp_path, "2018-03", content=b"a,b\n1,2\n")
    trips = {
        "2018-01": {"drive_id": "X", "format": "csv", "sha256": sha_jan},
        "2018-03": {"drive_id": "Y", "format": "csv", "sha256": small_sha.replace(small_sha[0], "f", 1)},
        "2018-04": {"drive_id": "Z"},
    }
    _, issues = inventory.collect({"trips": trips, "reference": {}})
    text = "\n".join(issues)
    assert "missing period: 2017" in text
    assert "missing period: 2018-02" in text
    assert "2018-03: suspiciously small" in text
    assert "2018-03: checksum mismatch" in text
    assert "2018-04: never downloaded" in text


def test_collect_flags_duplicate_content(tmp_path, monkeypatch):
    monkeypatch.setattr(common, "TRIPS_DIR", tmp_path)
    body = b"a,b\n" + b"9,9\n" * 500 * 100
    _, sha1 = make_csv(tmp_path, "2017", content=body)
    _, sha2 = make_csv(tmp_path, "2018-01", content=body)
    trips = {
        "2017": {"drive_id": "X", "format": "csv", "sha256": sha1},
        "2018-01": {"drive_id": "Y", "format": "csv", "sha256": sha2},
    }
    _, issues = inventory.collect({"trips": trips, "reference": {}})
    assert any("duplicate content of 2017" in issue for issue in issues)


def test_write_report_handles_every_real_reference_shape(tmp_path, monkeypatch):
    # The manifest's reference entries do not share a schema. These three
    # shapes all exist in the live manifest; the icbc one (file but no
    # bytes/fetched_at) crashed write_report with a KeyError until spec 047.
    monkeypatch.setattr(common, "DATA_RAW", tmp_path)
    reference = {
        "gbfs_station_information": {
            "file": "geo/station_information.json",
            "bytes": 123_456,
            "fetched_at": "2026-06-01",
            "sha256": "0" * 64,
            "url": "https://example.test/gbfs.json",
        },
        "ec_weather": {"station_id": 889, "station_name": "X", "years": "2017-2026"},
        "icbc_crashes": {
            "file": "icbc/vancouver-ubc-cyclist-crashes.csv",
            "rows": 4526,
            "crashes": 4536,
            "accessed_at": "2026-07-29",
            "filtered_sha256": "f" * 64,
        },
        # Spec 048 shape: a file entry carrying nested dicts (licence,
        # characteristic_ids) plus derived_* scalars. Nested dicts crashed or
        # dumped in earlier inventory versions (specs 039/046, per 047).
        "statcan_census_profile_2021_bc": {
            "file": "census/98-401-X2021006_BC_CB_eng_CSV.zip",
            "bytes": 307_048_228,
            "fetched_at": "2026-08-11",
            "sha256": "a" * 64,
            "url": "https://example.test/profile.zip",
            "licence": {"name": "Statistics Canada Open Licence", "url": "x", "attribution": "y"},
            "characteristic_ids": {"1": "population", "243": "median_hh_income"},
            "derived_file": "docs/data/census-extract-5915.csv",
            "derived_sha256": "b" * 64,
        },
    }
    inventory.write_report([], [], {"trips": {}, "reference": reference})
    text = (tmp_path / "inventory.md").read_text(encoding="utf-8")
    assert "- `geo/station_information.json` (123,456 bytes, fetched 2026-06-01)" in text
    assert "- `icbc/vancouver-ubc-cyclist-crashes.csv` (4,526 rows, fetched 2026-07-29)" in text
    assert "- `ec_weather` (" in text
    assert "- `census/98-401-X2021006_BC_CB_eng_CSV.zip` (307,048,228 bytes, fetched 2026-08-11)" in text
    # The nested dicts must not be dumped wholesale into the report.
    assert "characteristic_ids" not in text
    assert "attribution" not in text
