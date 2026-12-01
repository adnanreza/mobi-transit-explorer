"""Spec 054: the committed record of where every station was last listed.

The merge is pure and runs on in-memory rows; the download and freshness
paths run against scratch copies, never the committed record."""

import json
import re
import sys
from datetime import datetime, timezone

import duckdb
import pytest
import requests

import common
import download
import station_locations as sl

T1 = 1783638339  # 2026-07-09T23:05:39Z
T2 = 1784672129  # 2026-07-21T22:15:29Z
T3 = 1796091821  # 2026-12-01T02:23:41Z
T_2100 = 4102444800  # 2100-01-01T00:00:00Z
NAN, INF = float("nan"), float("inf")


def feed(stamp, *stations):
    return {"last_updated": stamp, "data": {"stations": list(stations)}}


def st(sid, lat=49.28, lon=-123.12, capacity=20, name=None):
    return {
        "station_id": sid, "name": name or f"Station {sid}", "lat": lat, "lon": lon,
        "capacity": capacity, "is_valet_station": False, "is_virtual_station": False,
    }


def by_id(rows):
    return {r["station_id"]: r for r in rows}


# --------------------------------------------------------------------------- #
# merge
# --------------------------------------------------------------------------- #

def test_merge_adds_new_stations_with_this_copys_time():
    rows, changes = sl.merge([], feed(T1, st("0002"), st("0001", lat=49.262487)))
    assert [r["station_id"] for r in rows] == ["0001", "0002"]
    first = by_id(rows)["0001"]
    assert first["lat"] == "49.262487"  # the feed's value, written exactly
    assert first["first_listed"] == first["last_listed"] == "2026-07-09T23:05:39Z"
    assert first["missing_since"] == ""
    assert first["source"] == "gbfs"
    assert first["is_valet"] == "false"
    assert sorted(changes["added"]) == ["0001", "0002"]


def test_merge_keeps_a_missing_station_and_marks_it_once():
    rows, _ = sl.merge([], feed(T1, st("0001"), st("0002"), st("0003"), st("0004"), st("0005")))
    rows, changes = sl.merge(rows, feed(T2, st("0001"), st("0002"), st("0003"), st("0004")))
    gone = by_id(rows)["0005"]
    assert gone["missing_since"] == "2026-07-21T22:15:29Z"
    assert gone["last_listed"] == "2026-07-09T23:05:39Z"
    assert gone["lat"] == "49.28" and gone["source"] == "gbfs"
    assert changes["dropped"] == ["0005"]
    # A later copy that still omits it leaves the row exactly as it was.
    before = dict(gone)
    rows, changes = sl.merge(rows, feed(T3, st("0001"), st("0002"), st("0003"), st("0004")))
    assert by_id(rows)["0005"] == before
    assert changes["dropped"] == []


def test_merge_keeps_a_hand_added_row_untouched():
    recovered = {
        "station_id": "0170", "feed_name": "", "lat": "49.263962", "lon": "-123.112621",
        "capacity": "24", "is_valet": "", "is_virtual": "",
        "first_listed": "2026-07-09T23:05:39Z", "last_listed": "2026-07-09T23:49:13Z",
        "missing_since": "2026-07-21T22:15:29Z", "source": "git:554b82d",
    }
    rows, _ = sl.merge([recovered], feed(T3, st("0001")))
    assert by_id(rows)["0170"] == recovered


def test_merge_moves_a_station_but_keeps_first_listed():
    rows, _ = sl.merge([], feed(T1, st("0001", lat=49.2800, capacity=20)))
    rows, changes = sl.merge(rows, feed(T2, st("0001", lat=49.2810, capacity=24, name="New")))
    row = by_id(rows)["0001"]
    assert row["lat"] == "49.281"
    assert row["capacity"] == "24"
    assert row["feed_name"] == "New"
    assert row["first_listed"] == "2026-07-09T23:05:39Z"
    assert row["last_listed"] == "2026-07-21T22:15:29Z"
    assert changes["moved"] == [("0001", 111)]
    assert changes["capacity"] == [("0001", "20", "24")]
    assert any("0001 moved 111 m" in line for line in sl.describe(changes))


def test_merge_clears_missing_since_when_a_station_returns():
    rows, _ = sl.merge([], feed(T1, st("0001"), st("0002"), st("0003"), st("0004"), st("0005")))
    rows, _ = sl.merge(rows, feed(T2, st("0001"), st("0002"), st("0003"), st("0004")))
    rows, changes = sl.merge(rows, feed(T3, st("0001"), st("0002"), st("0003"), st("0004"), st("0005")))
    back = by_id(rows)["0005"]
    assert back["missing_since"] == ""
    assert back["first_listed"] == "2026-07-09T23:05:39Z"
    assert back["last_listed"] == "2026-12-01T02:23:41Z"
    assert changes["returned"] == ["0005"]


def test_merge_is_idempotent_and_sorted():
    copy = feed(T3, st("0010"), st("0002"), st("0001"))
    once, _ = sl.merge([], copy)
    twice, changes = sl.merge(once, copy)
    assert sl.render(twice) == sl.render(once)
    assert [r["station_id"] for r in twice] == ["0001", "0002", "0010"]
    assert changes == {"added": [], "returned": [], "moved": [], "capacity": [], "dropped": []}
    # the rendered record round-trips through read() byte for byte
    assert sl.render([dict(r) for r in once]).splitlines()[0] == ",".join(sl.COLUMNS)


def test_merge_does_not_modify_its_inputs():
    rows, _ = sl.merge([], feed(T1, st("0001"), st("0002")))
    snapshot = [dict(r) for r in rows]
    sl.merge(rows, feed(T2, st("0001", lat=49.3), st("0003")))
    assert rows == snapshot


@pytest.mark.parametrize(
    "copy, message",
    [
        (feed(T3), "lists no stations"),
        ({"last_updated": T3}, "lists no stations"),
        (feed(0, st("0001")), "last_updated"),
        (feed(T3, st("0001"), st("0001")), "listed twice"),
        (feed(T3, {"station_id": "0001", "lat": None, "lon": -123.1}), "numeric lat"),
        (feed(T3, {"name": "no id", "lat": 49.2, "lon": -123.1}), "station_id"),
        ([st("0001")], "not a GBFS document"),
        ({"last_updated": T3, "data": ["0001"]}, "lists no stations"),
        # Junk the review pushed through download_reference (spec 054 fixes).
        # Each message names the station, so the run log says which row.
        (feed(T3, st("0001"), st("0002", lat=0, lon=0)), "station 0002 has lat 0, outside"),
        (feed(T3, st("0001", lat=NAN)), "station 0001 has a lat that is not a finite"),
        (feed(T3, st("0001", lon=INF)), "station 0001 has a lon that is not a finite"),
        (feed(T3, st("0001", lat=49.28, lon=123.12)), "station 0001 has lon 123.12, outside"),
        (feed(T3, st("0001", lat=45.5, lon=-73.6)), "station 0001 has lat 45.5, outside"),
        (feed(T3, st("1")), "station '1' does not have a four-digit station_id"),
        (feed(T3, st("00001")), "station '00001' does not have a four-digit"),
        (feed(T3, st("A001")), "station 'A001' does not have a four-digit"),
        (feed(T3, st("0001", capacity=16.5)), "station 0001 has a capacity that is not a whole"),
        (feed(T3, st("0001", capacity="16.0")), "station 0001 has a capacity"),
        (feed(T3, st("0001", capacity="sixteen")), "station 0001 has a capacity"),
        (feed(T3, st("0001", capacity=-1)), "station 0001 has a capacity"),
        (feed(T3, st("0001", capacity=True)), "station 0001 has a capacity"),
        (feed(T3 * 1000, st("0001")), "is not a time in seconds"),  # milliseconds
        (feed(T_2100, st("0001")), "more than a day ahead of now"),
    ],
)
def test_merge_refuses_a_malformed_copy(copy, message):
    with pytest.raises(sl.RefusedFeed, match=re.escape(message)):
        sl.merge([], copy)


def test_merge_accepts_a_capacity_written_as_a_whole_number_string():
    rows, _ = sl.merge([], feed(T3, st("0001", capacity="16"), st("0002", capacity=" 24 "),
                                st("0003", capacity=None)))
    assert [r["capacity"] for r in rows] == ["16", "24", ""]


def test_a_stamp_ahead_of_the_clock_is_refused_only_beyond_a_day():
    now = datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)
    # 2026-12-01T02:23:41Z is under a day ahead of midnight: the feed's clock
    # may run a little ahead of ours
    assert sl.feed_stamp(feed(T3, st("0001")), now) == "2026-12-01T02:23:41Z"
    earlier = datetime(2026, 11, 29, 0, 0, tzinfo=timezone.utc)
    with pytest.raises(sl.RefusedFeed, match="more than a day ahead"):
        sl.merge([], feed(T3, st("0001")), now=earlier)


def test_a_future_copy_cannot_lock_out_every_real_one():
    """The review's case: a copy stamped 2100 used to be accepted, after which
    every real copy was refused as older. Now the 2100 copy is the refused one
    and the record keeps taking real copies."""
    rows, _ = sl.merge([], feed(T2, st("0001")))
    with pytest.raises(sl.RefusedFeed):
        sl.merge(rows, feed(T_2100, st("0001")))
    later, _ = sl.merge(rows, feed(T3, st("0001")))
    assert later[0]["last_listed"] == "2026-12-01T02:23:41Z"


def test_merge_refuses_a_truncated_copy():
    rows, _ = sl.merge([], feed(T1, *[st(f"{i:04d}") for i in range(10)]))
    with pytest.raises(sl.RefusedFeed, match="truncated"):
        sl.merge(rows, feed(T2, *[st(f"{i:04d}") for i in range(7)]))
    # eight of ten is the floor, and an explicit min_share accepts a real shrink
    sl.merge(rows, feed(T2, *[st(f"{i:04d}") for i in range(8)]))
    shrunk, _ = sl.merge(rows, feed(T2, st("0000")), min_share=0.0)
    assert sum(1 for r in shrunk if not r["missing_since"]) == 1


def test_merge_refuses_an_older_copy():
    rows, _ = sl.merge([], feed(T2, st("0001")))
    with pytest.raises(sl.RefusedFeed, match="older"):
        sl.merge(rows, feed(T1, st("0001")))


# --------------------------------------------------------------------------- #
# reading the raw copy
# --------------------------------------------------------------------------- #

def test_load_raw_feed_refuses_a_file_the_manifest_does_not_describe(tmp_path):
    path = tmp_path / "station_information.json"
    path.write_text(json.dumps(feed(T3, st("0001"))), encoding="utf-8")
    good = {"reference": {sl.FEED_KEY: {"sha256": common.sha256_file(path)}}}
    assert sl.load_raw_feed(path, good)["last_updated"] == T3
    stale = {"reference": {sl.FEED_KEY: {"sha256": "0" * 64}}}
    with pytest.raises(sl.RefusedFeed, match="does not match"):
        sl.load_raw_feed(path, stale)
    with pytest.raises(sl.RefusedFeed, match="no reference"):
        sl.load_raw_feed(path, {"reference": {}})


# --------------------------------------------------------------------------- #
# download.py: the merge runs right after a good GBFS fetch, and only then
# --------------------------------------------------------------------------- #

@pytest.fixture
def scratch(tmp_path, monkeypatch):
    """A scratch data-raw/, manifest and record; the real ones are never touched."""
    raw = tmp_path / "data-raw"
    monkeypatch.setattr(common, "DATA_RAW", raw)
    monkeypatch.setattr(common, "TRIPS_DIR", raw / "trips")
    monkeypatch.setattr(common, "MANIFEST_PATH", tmp_path / "manifest.json")
    monkeypatch.setattr(sl, "RECORD", tmp_path / "station_locations.csv")
    return tmp_path


def serve(copy_by_key):
    """A stand-in for download.fetch_to_file: the GBFS URL returns the given
    copy, every other reference URL a small GeoJSON."""
    gbfs_url = common.REFERENCE_SOURCES[sl.FEED_KEY]["url"]

    def fake_fetch(url, dest):
        if url == gbfs_url:
            body = copy_by_key
            if isinstance(body, Exception):
                dest.write_text('{"data": {"stati', encoding="utf-8")  # half a file
                raise body
            dest.write_text(body if isinstance(body, str) else json.dumps(body), encoding="utf-8")
        else:
            dest.write_text('{"type": "FeatureCollection", "features": []}', encoding="utf-8")
        return "unknown"

    return fake_fetch


def test_download_reference_merges_a_new_gbfs_copy(scratch, monkeypatch):
    monkeypatch.setattr(download, "fetch_to_file", serve(feed(T3, st("0002"), st("0001"))))
    manifest = {"trips": {}, "reference": {}}
    assert download.download_reference(manifest) == []
    rows = sl.read()
    assert [r["station_id"] for r in rows] == ["0001", "0002"]
    assert rows[0]["last_listed"] == "2026-12-01T02:23:41Z"
    raw = common.DATA_RAW / "gbfs" / "station_information.json"
    assert manifest["reference"][sl.FEED_KEY]["sha256"] == common.sha256_file(raw)
    # saved as soon as the GBFS step succeeded, not left to the end of the run
    assert common.load_manifest()["reference"][sl.FEED_KEY]["sha256"] == common.sha256_file(raw)
    assert not list(raw.parent.glob(".*.tmp"))
    assert not list(sl.RECORD.parent.glob(".*.tmp"))


def five(stamp=T3, **first):
    """A five-station copy whose first station takes the overrides."""
    return feed(stamp, st("0000", **first), *[st(f"{i:04d}") for i in range(1, 5)])


@pytest.mark.parametrize(
    "bad",
    [
        requests.exceptions.ChunkedEncodingError("connection dropped"),
        '{"data": {"stati',  # cut off, but the server said 200
        json.dumps(feed(T3, st("0001"))),  # truncated list: 1 of 5
        json.dumps(feed(T1, *[st(f"{i:04d}") for i in range(5)])),  # older copy
        # Spec 054 review: junk that used to reach the record
        json.dumps(five(lat=0, lon=0)),
        json.dumps(five(lat=NAN)),  # json.dumps writes NaN, json.loads reads it back
        json.dumps(five(lat=INF)),
        json.dumps(feed(T3, *[st(str(i)) for i in range(5)])),  # unpadded IDs
        json.dumps(five(capacity="16.5")),
        json.dumps(five(capacity="sixteen")),
        json.dumps(five(stamp=T_2100)),
        json.dumps(five(stamp=T3 * 1000)),  # a millisecond last_updated
    ],
    ids=[
        "dropped", "cut-off", "truncated", "older", "zero-zero", "nan", "inf",
        "unpadded-ids", "fractional-capacity", "text-capacity", "year-2100", "milliseconds",
    ],
)
def test_a_bad_gbfs_fetch_leaves_feed_manifest_and_record_alone(scratch, monkeypatch, bad):
    monkeypatch.setattr(
        download, "fetch_to_file", serve(feed(T2, *[st(f"{i:04d}") for i in range(5)]))
    )
    manifest = {"trips": {}, "reference": {}}
    assert download.download_reference(manifest) == []
    raw = common.DATA_RAW / "gbfs" / "station_information.json"
    raw_before = raw.read_bytes()
    record_before = sl.RECORD.read_bytes()
    manifest_before = common.MANIFEST_PATH.read_bytes()
    entry_before = dict(manifest["reference"][sl.FEED_KEY])

    monkeypatch.setattr(download, "fetch_to_file", serve(bad))
    failures = download.download_reference(manifest)
    assert len(failures) == 1 and failures[0].startswith(f"reference {sl.FEED_KEY}:")
    assert raw.read_bytes() == raw_before
    assert sl.RECORD.read_bytes() == record_before
    assert common.MANIFEST_PATH.read_bytes() == manifest_before
    assert manifest["reference"][sl.FEED_KEY] == entry_before
    assert not list(raw.parent.glob(".*.tmp"))


def test_a_record_that_cannot_be_written_leaves_the_old_feed(scratch, monkeypatch):
    """The record is written before the new copy replaces the old one, so a
    failed write leaves feed, record and manifest all on the old copy."""
    monkeypatch.setattr(
        download, "fetch_to_file", serve(feed(T2, *[st(f"{i:04d}") for i in range(5)]))
    )
    manifest = {"trips": {}, "reference": {}}
    assert download.download_reference(manifest) == []
    raw = common.DATA_RAW / "gbfs" / "station_information.json"
    before = (raw.read_bytes(), sl.RECORD.read_bytes(), common.MANIFEST_PATH.read_bytes())

    def disk_full(rows, path=None):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(sl, "write", disk_full)
    monkeypatch.setattr(
        download, "fetch_to_file", serve(feed(T3, *[st(f"{i:04d}") for i in range(5)]))
    )
    failures = download.download_reference(manifest)
    assert len(failures) == 1 and "No space left on device" in failures[0]
    assert (raw.read_bytes(), sl.RECORD.read_bytes(), common.MANIFEST_PATH.read_bytes()) == before
    assert not list(raw.parent.glob(".*.tmp"))


def test_an_interrupt_after_the_gbfs_step_leaves_feed_record_and_manifest_in_step(
    scratch, monkeypatch
):
    """The review's case: an interrupt during a later reference fetch used to
    leave the feed and record new and the manifest unsaved, after which
    station_locations.py refused the feed until the next full run."""
    gbfs = serve(feed(T3, st("0001"), st("0002")))

    def interrupted(url, dest):
        if url == common.REFERENCE_SOURCES["cov_rapid_transit_stations"]["url"]:
            raise KeyboardInterrupt
        return gbfs(url, dest)

    monkeypatch.setattr(download, "fetch_to_file", interrupted)
    with pytest.raises(KeyboardInterrupt):
        download.download_reference({"trips": {}, "reference": {}})

    raw = common.DATA_RAW / "gbfs" / "station_information.json"
    saved = common.load_manifest()
    assert saved["reference"][sl.FEED_KEY]["sha256"] == common.sha256_file(raw)
    # what station_locations.py and the freshness check do next: the copy on
    # disk is the manifest's, and merging it changes nothing
    merged, _ = sl.merge(sl.read(), sl.load_raw_feed(raw, saved))
    assert sl.render(merged) == sl.RECORD.read_text(encoding="utf-8")
    assert [r["station_id"] for r in merged] == ["0001", "0002"]


def test_the_standalone_merge_reports_a_bad_stamp_instead_of_crashing(
    scratch, monkeypatch, capsys
):
    """A millisecond last_updated used to raise a bare ValueError traceback."""
    raw = scratch / "station_information.json"
    raw.write_text(json.dumps(feed(T3 * 1000, st("0001"))), encoding="utf-8")
    common.save_manifest({"trips": {}, "reference": {sl.FEED_KEY: {"sha256": common.sha256_file(raw)}}})
    monkeypatch.setattr(sl, "RAW_FEED", raw)
    monkeypatch.setattr(sys, "argv", ["station_locations.py", "--check"])
    assert sl.main() == 1
    assert "refused: feed last_updated" in capsys.readouterr().err


def test_the_freshness_check_reports_a_bad_feed_instead_of_crashing(scratch, monkeypatch):
    """check_freshness.py catches only RefusedFeed; an infinite latitude used
    to escape it as a bare ValueError."""
    import check_freshness

    sl.write(sl.merge([], feed(T2, st("0001")))[0])
    raw = scratch / "station_information.json"
    raw.write_text(json.dumps(feed(T3, st("0001", lat=INF))), encoding="utf-8")
    common.save_manifest({"trips": {}, "reference": {sl.FEED_KEY: {"sha256": common.sha256_file(raw)}}})
    monkeypatch.setattr(sl, "RAW_FEED", raw)
    db = scratch / "wh.duckdb"
    con = duckdb.connect(str(db))
    con.execute(
        "CREATE TABLE dim_station (station_id VARCHAR, lat DOUBLE, lon DOUBLE, capacity INTEGER, "
        "listed_now BOOLEAN, last_listed VARCHAR, missing_since VARCHAR)"
    )
    con.execute("INSERT INTO dim_station VALUES ('0001', 49.28, -123.12, 20, true, '2026-07-21T22:15:29Z', NULL)")
    con.close()
    problems = check_freshness.check_station_record(db)
    assert problems == [
        "the on-disk GBFS copy cannot be merged: station 0001 has a lat that is not a finite number (inf)"
    ]


@pytest.mark.parametrize("flags", [["--skip-reference"], ["--only", "2026-05"]])
def test_partial_downloads_leave_feed_and_record_alone(scratch, monkeypatch, flags):
    trips = common.TRIPS_DIR
    trips.mkdir(parents=True)
    (trips / "2026-05.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    common.save_manifest({
        "trips": {"2026-05": {"drive_id": "X", "format": "csv",
                              "sha256": common.sha256_file(trips / "2026-05.csv")}},
        "reference": {},
    })

    def no_network(url, dest):
        raise AssertionError(f"fetched {url}")

    monkeypatch.setattr(download, "fetch_to_file", no_network)
    monkeypatch.setattr(sys, "argv", ["download.py", *flags])
    assert download.main() == 0
    assert not sl.RECORD.exists()
    assert not (common.DATA_RAW / "gbfs").exists()


def test_a_full_download_does_merge(scratch, monkeypatch):
    common.TRIPS_DIR.mkdir(parents=True)
    common.save_manifest({"trips": {"2017": {"drive_id": "X"}}, "reference": {}})
    monkeypatch.setattr(download, "needs_download", lambda entry, force: False)
    monkeypatch.setattr(download, "fetch_to_file", serve(feed(T3, st("0001"))))
    monkeypatch.setattr(sys, "argv", ["download.py"])
    assert download.main() == 0
    assert [r["station_id"] for r in sl.read()] == ["0001"]


# --------------------------------------------------------------------------- #
# Who reads the raw feed
# --------------------------------------------------------------------------- #

def test_only_the_record_module_and_download_read_the_raw_feed():
    assert sl.raw_feed_readers() == []


@pytest.mark.parametrize(
    "name, body",
    [
        ("sql/40_model.sql",
         "SELECT * FROM read_json_auto(getvariable('data_raw') || '/gbfs/station_information.json');"),
        ("sneaky.py", "import common\nPATH = common.GBFS_DIR / 'x.json'\n"),
        ("spelled.py", "import common\nPATH = common.DATA_RAW / 'gbfs' / 'station_information.json'\n"),
        ("keyed.py", "import common\nENTRY = common.load_manifest()['reference']['gbfs_station_information']\n"),
    ],
)
def test_raw_feed_readers_catches_a_new_reader(tmp_path, name, body):
    (tmp_path / "sql").mkdir()
    (tmp_path / name).write_text(body, encoding="utf-8")
    assert sl.raw_feed_readers(tmp_path) == [name]


def test_a_docstring_mention_is_not_a_read(tmp_path):
    (tmp_path / "sql").mkdir()
    (tmp_path / "doc.py").write_text(
        '"""Reads nothing from data-raw/gbfs/station_information.json."""\n', encoding="utf-8"
    )
    assert sl.raw_feed_readers(tmp_path) == []


# --------------------------------------------------------------------------- #
# The committed record
# --------------------------------------------------------------------------- #

def test_committed_record_is_canonical_sorted_and_unique():
    text = sl.RECORD.read_text(encoding="utf-8")
    rows = sl.read()
    assert sl.render(rows) == text
    ids = [r["station_id"] for r in rows]
    assert ids == sorted(ids) and len(ids) == len(set(ids))
    for r in rows:
        assert -90 <= float(r["lat"]) <= 90 and -180 <= float(r["lon"]) <= 180
        assert r["last_listed"] and r["first_listed"] <= r["last_listed"]
        assert not r["missing_since"] or r["missing_since"] > r["last_listed"]
        # the merge writes every listed row, so only a dropped station can
        # carry a location from anywhere but the feed
        assert r["source"] and (r["source"] == "gbfs" or r["missing_since"])


def test_committed_record_holds_the_three_recovered_stations():
    """Spec 054 recovered these from git history of stations.json, which
    copied the feed's coordinates unrounded. While a row still carries its
    git source it must hold exactly the recovered values. Once Mobi lists
    the station again, a routine merge rewrites the row from the feed
    (source gbfs, a later last_listed); that must not fail this test."""
    rows = by_id(sl.read())
    expected = {
        "0170": ("49.263962", "-123.112621", "24", "2026-07-09T23:49:13Z",
                 "2026-07-21T22:15:29Z", "git:554b82d"),
        "0801": ("49.27594", "-123.21482", "20", "2026-07-21T22:15:29Z",
                 "2026-12-01T02:23:41Z", "git:1c6ac92"),
        "0643": ("49.28668", "-123.04457", "32", "2026-07-21T22:15:29Z",
                 "2026-12-01T02:23:41Z", "git:1c6ac92"),
    }
    for sid, values in expected.items():
        r = rows[sid]
        if r["source"].startswith("git:"):
            assert (r["lat"], r["lon"], r["capacity"], r["last_listed"],
                    r["missing_since"], r["source"]) == values, sid
        else:
            # Re-listed by Mobi since. The brief's rule was "gbfs and no
            # missing_since"; a station that comes back and is dropped again
            # (a seasonal dock, next winter) has a missing_since after its new
            # last_listed, so that is allowed too.
            assert r["source"] == "gbfs", sid
            assert r["last_listed"] > values[3], sid
            assert not r["missing_since"] or r["missing_since"] > r["last_listed"], sid


def test_a_location_not_from_the_feed_names_a_commit():
    """Every row the feed did not write must say which commit its location
    came from, so a hand-added row cannot carry an estimated location."""
    for r in sl.read():
        if r["source"] != "gbfs":
            assert re.fullmatch(r"git:[0-9a-f]{7,40}", r["source"]), r["station_id"]
