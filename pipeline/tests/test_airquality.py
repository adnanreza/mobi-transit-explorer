"""Air quality tests (spec 045): schema normalization across both source
layouts, the usable-day rule, and invariants of the committed artifact.
Spec 052: both layouts must put an hour on the same day.
Spec 056: the fetcher follows the province's archive. Those tests drive the
fetcher through a fake archive built from fixture files that carry the real
headers (pipeline/tests/fixtures/bc_env/); nothing here touches the network."""

import copy
import csv
import json
import shutil
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

import airquality_fetch
import common
import publish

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


# ---------------------------------------------------------------------------
# Spec 056: the fetcher follows the province's archive.

FIXTURES = Path(__file__).parent / "fixtures" / "bc_env"
CLARK, KENSINGTON = airquality_fetch.STATIONS
EMS = airquality_fetch.EMS_IDS
NOW = "2027-02-10T21:00:00+00:00"
VERIFIED_STAMP = "2026-08-12T19:02:15+00:00"  # the real 2025 file's MDTM
FEED_STAMP = "2027-02-10T20:06:28+00:00"


def real_header(name: str) -> list[str]:
    with (FIXTURES / name).open(newline="") as handle:
        return next(csv.reader(handle))


HEADERS = {
    "annual": real_header("annual-PM25.header.csv"),
    "ytd": real_header("year-to-date-PM25.header.csv"),
    "aq": real_header("air-quality-PM25.header.csv"),
    EMS[CLARK]: real_header("station-data-E316370.header.csv"),
    EMS[KENSINGTON]: real_header("station-data-0310177.header.csv"),
}


def hour_stamps(first: str, last: str) -> list[datetime]:
    """Hour-ending stamps from first to last inclusive ("YYYY-MM-DD HH:MM")."""
    at, end = datetime.fromisoformat(first), datetime.fromisoformat(last)
    out = []
    while at <= end:
        out.append(at)
        at += timedelta(hours=1)
    return out


def constant(value):
    return lambda stamp, station: value


def write_source(path, layout, first, last, value=constant(5.0), stations=(CLARK, KENSINGTON)):
    """An hourly source file in one of the real layouts. `value` may return
    None for an hour the source holds without a reading."""
    path.parent.mkdir(parents=True, exist_ok=True)
    header = HEADERS[layout]
    value_column = "PM25_RAW" if "PM25_RAW" in header else "RAW_VALUE"
    missing = "NA" if layout == "annual" else ""
    rows = []
    for station in stations:
        for stamp in hour_stamps(first, last):
            row = dict.fromkeys(header, "")
            row["DATE_PST"] = stamp.strftime("%Y-%m-%d %H:%M")
            if "DATE" in row:
                row["DATE"] = (stamp - timedelta(hours=1)).date().isoformat()
                row["TIME"] = "24:00" if stamp.hour == 0 else f"{stamp.hour:02d}:00"
            row["STATION_NAME"] = station
            row["EMS_ID"] = EMS[station]
            reading = value(stamp, station)
            row[value_column] = missing if reading is None else str(reading)
            if "PM25" in row:  # STATION_DATA's rounded column, never read
                row["PM25"] = "" if reading is None else str(round(reading, 1))
            rows.append(row)
    if layout == "aq":  # the 30-day file runs newest first
        rows.sort(key=lambda r: r["DATE_PST"], reverse=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=header, quoting=csv.QUOTE_ALL if layout == "annual" else csv.QUOTE_MINIMAL
        )
        writer.writeheader()
        writer.writerows(rows)


def hours_for(first, last, value=constant(5.0)):
    """Kept-file rows for the hours from first to last."""
    return [
        ((stamp - timedelta(hours=1)).date().isoformat(), station, value(stamp, station))
        for station in (CLARK, KENSINGTON)
        for stamp in hour_stamps(first, last)
        if value(stamp, station) is not None
    ]


class FakeArchive:
    """The archive, served from files under `root` at their archive paths."""

    def __init__(self, root: Path, listing=None, modified=None, fail_listing=False):
        self.root = root
        self.listing = listing
        self.modified = modified or {}
        self.fail_listing = fail_listing
        self.fetched: list[str] = []

    def list_names(self, path):
        assert path == airquality_fetch.ANNUAL_DIR
        if self.fail_listing:
            raise OSError("421 simulated: service not available")
        if self.listing is not None:
            return list(self.listing)
        return sorted(p.name for p in (self.root / path).iterdir())

    def stat(self, path):
        file = self.root / path
        if not file.is_file():
            return None
        default = VERIFIED_STAMP if path.startswith("AnnualSummary/") else FEED_STAMP
        return airquality_fetch.Remote(self.modified.get(path, default), file.stat().st_size)

    def fetch(self, path, dest_dir):
        self.fetched.append(path)
        temp = dest_dir / f".download-{len(self.fetched)}.csv"
        shutil.copyfile(self.root / path, temp)
        return temp


class World:
    """A data-raw/airquality directory, its manifest block and an archive."""

    def __init__(self, tmp_path: Path):
        self.data_raw = tmp_path / "data-raw"
        self.out = self.data_raw / "airquality"
        self.out.mkdir(parents=True)
        self.remote = tmp_path / "archive"
        (self.remote / "AnnualSummary").mkdir(parents=True)
        self.meta: dict = {"years": {}}
        self.archive = FakeArchive(self.remote)
        self.logs: list[str] = []
        self.warnings: list[str] = []

    def annual(self, year, value=constant(7.0), last=None, stations=(CLARK, KENSINGTON)):
        path = self.remote / airquality_fetch.ANNUAL_PATH.format(year=year)
        write_source(path, "annual", f"{year}-01-01 01:00", last or f"{year + 1}-01-01 00:00", value, stations)
        return path

    def year_folder(self, year):
        (self.remote / "AnnualSummary" / str(year)).mkdir(parents=True, exist_ok=True)

    def ytd(self, first, last, value=constant(9.0)):
        write_source(self.remote / airquality_fetch.YTD_PATH, "ytd", first, last, value)

    def station_data(self, first, last, value=constant(6.0)):
        for station in (CLARK, KENSINGTON):
            path = self.remote / airquality_fetch.STATION_DATA_PATH.format(ems_id=EMS[station])
            write_source(path, EMS[station], first, last, value, stations=(station,))

    def air_quality(self, first, last, value=constant(9.0)):
        write_source(self.remote / airquality_fetch.AIR_QUALITY_PATH, "aq", first, last, value)

    def keep(self, year, rows, *, verified, record_upstream=True, sources=None):
        """A kept file and its manifest entry, as an earlier run left them."""
        path = self.out / f"pm25-{year}.csv"
        airquality_fetch.write_filtered(rows, path, verified)
        days = sorted({r[0] for r in rows})
        entry = {
            "file": f"airquality/{path.name}",
            "verified": verified,
            "sources": sources
            or [{"source": "annual" if verified else "year_to_date", "first_day": days[0], "last_day": days[-1]}],
            "first_day": days[0],
            "last_day": days[-1],
            "usable_days": airquality_fetch.usable_days(rows),
            "sha256": common.sha256_file(path),
            "fetched_at": "2026-12-01T17:36:42+00:00",
            "uncovered": [],
        }
        if verified and record_upstream:
            remote = self.archive.stat(airquality_fetch.ANNUAL_PATH.format(year=year))
            entry["upstream_modified"], entry["upstream_size"] = remote.modified, remote.size
        self.meta["years"][str(year)] = entry
        return path

    def keep_verified(self, year, value=constant(7.0), **kwargs):
        """The archive's verified file and the kept copy built from it."""
        source = self.annual(year, value)
        return self.keep(year, airquality_fetch.normalize(source), verified=True, **kwargs)

    def run(self, today, **kwargs):
        airquality_fetch.refresh(
            self.meta, self.archive, self.out, today=today, now=NOW,
            log=self.logs.append, warn=self.warnings.append, **kwargs,
        )

    def files(self):
        return sorted(self.out.glob("pm25-*.csv"))

    def rows(self, year):
        return airquality_fetch.read_kept(self.out / f"pm25-{year}.csv")


def hours_per_day(rows):
    return Counter((day, station) for day, station, _ in rows)


def test_listing_and_mdtm_read_the_real_server_replies():
    lines = (FIXTURES / "AnnualSummary.list.txt").read_text().splitlines()
    names = airquality_fetch.listing_names(lines)
    assert names[0] == "1980" and names[-2:] == ["2025", "README.txt"]
    assert airquality_fetch.mdtm_to_iso("213 20260812190215") == VERIFIED_STAMP
    with pytest.raises(ValueError):
        airquality_fetch.mdtm_to_iso("550 The system cannot find the path specified.")


def test_station_data_reads_the_raw_value_not_the_rounded_one(tmp_path):
    path = tmp_path / "E316370.csv"
    write_source(path, EMS[CLARK], "2026-06-01 01:00", "2026-06-01 02:00", constant(6.22982), stations=(CLARK,))
    assert airquality_fetch.normalize(path) == [("2026-06-01", CLARK, 6.22982)] * 2


def two_years_in_the_feed(tmp_path):
    world = World(tmp_path)
    world.annual(2024)
    world.annual(2025)
    world.year_folder(2023)  # before --start
    world.year_folder(2026)  # a folder the province made, with no PM25.csv yet
    world.ytd("2026-01-01 01:00", "2027-02-10 12:00")
    world.station_data("2026-01-01 01:00", "2027-02-10 11:00")
    world.air_quality("2027-01-11 00:00", "2027-02-10 13:00")
    world.run(date(2027, 2, 10), start=2024)
    return world


def test_verified_years_come_from_the_archive_listing(tmp_path):
    world = two_years_in_the_feed(tmp_path)
    years = world.meta["years"]
    assert world.meta["verified_through"] == 2025
    assert [y for y, e in years.items() if e["verified"]] == ["2024", "2025"]
    for year in ("2024", "2025"):
        remote = world.archive.stat(f"AnnualSummary/{year}/PM25.csv")
        assert (years[year]["upstream_modified"], years[year]["upstream_size"]) == remote
        assert years[year]["sources"] == [
            {"source": "annual", "first_day": f"{year}-01-01", "last_day": f"{year}-12-31"}
        ]
    assert "2023" not in years


def test_a_year_folder_without_pm25_does_not_count(tmp_path):
    world = two_years_in_the_feed(tmp_path)
    entry = world.meta["years"]["2026"]
    assert entry["verified"] is False and "upstream_modified" not in entry
    assert "2026: AnnualSummary/2026/ has no PM25.csv, so 2026 is not verified" in world.logs


def test_a_year_to_date_file_holding_two_years_makes_two_files(tmp_path):
    world = two_years_in_the_feed(tmp_path)
    assert [p.name for p in world.files()] == [
        "pm25-2024.csv", "pm25-2025.csv", "pm25-2026.csv", "pm25-2027.csv",
    ]
    assert publish.pm25_overlaps(world.files()) == []
    publish.verify_pm25_inputs(world.meta, world.data_raw)
    rows_2026, rows_2027 = world.rows(2026), world.rows(2027)
    assert {d[:4] for d, _, _ in rows_2026} == {"2026"}
    assert {d[:4] for d, _, _ in rows_2027} == {"2027"}
    # the hour stamped 2027-01-01 00:00 is December 31's, in the 2026 file
    hours = hours_per_day(rows_2026)
    assert hours[("2026-12-31", CLARK)] == hours[("2026-12-31", KENSINGTON)] == 24
    assert world.meta["years"]["2026"]["sources"] == [
        {"source": "year_to_date", "first_day": "2026-01-01", "last_day": "2026-12-31"}
    ]
    assert world.meta["year_to_date"]["first_stamp"] == "2026-01-01 01:00"
    assert world.meta["year_to_date"]["last_stamp"] == "2027-02-10 12:00"


def test_a_partial_last_day_comes_from_the_fuller_source(tmp_path):
    # The year-to-date file stops at 12:00 on February 10; the 30-day file
    # runs to 13:00, so it supplies that one day whole.
    world = two_years_in_the_feed(tmp_path)
    runs = world.meta["years"]["2027"]["sources"]
    assert runs == [
        {"source": "year_to_date", "first_day": "2027-01-01", "last_day": "2027-02-09"},
        {"source": "air_quality", "first_day": "2027-02-10", "last_day": "2027-02-10"},
    ]
    assert hours_per_day(world.rows(2027))[("2027-02-10", CLARK)] == 13


def test_a_failed_listing_aborts_with_nothing_changed(tmp_path, monkeypatch):
    world = World(tmp_path)
    world.keep_verified(2025)
    world.keep(2026, hours_for("2026-01-01 01:00", "2026-12-01 12:00", constant(9.0)), verified=False)
    world.ytd("2026-01-01 01:00", "2027-02-10 12:00")
    world.archive.fail_listing = True
    before = {p.name: p.read_bytes() for p in world.files()}
    meta_before = copy.deepcopy(world.meta)
    with pytest.raises(airquality_fetch.FetchAborted, match="could not list AnnualSummary"):
        world.run(date(2027, 2, 10))
    assert world.meta == meta_before
    assert {p.name: p.read_bytes() for p in world.files()} == before
    assert list(world.out.glob(".*")) == []
    assert world.archive.fetched == []

    # the same through main(): exit 1, and the manifest on disk untouched
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"trips": {}, "reference": {"bc_env_airquality": world.meta}}))
    saved = manifest.read_bytes()
    monkeypatch.setattr(common, "MANIFEST_PATH", manifest)
    monkeypatch.setattr(airquality_fetch, "AIRQUALITY_DIR", world.out)
    assert airquality_fetch.main([], archive=world.archive, today=date(2027, 2, 10)) == 1
    assert manifest.read_bytes() == saved
    assert {p.name: p.read_bytes() for p in world.files()} == before


def test_the_verified_file_landing_while_the_feed_still_holds_that_year(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2025)
    world.keep(2026, hours_for("2026-01-01 01:00", "2027-01-01 00:00", constant(9.0)), verified=False)
    world.annual(2026, constant(7.0))
    world.ytd("2026-01-01 01:00", "2027-08-15 12:00", constant(9.0))
    world.station_data("2026-01-01 01:00", "2027-08-15 11:00")
    world.air_quality("2027-07-16 00:00", "2027-08-15 13:00")
    world.run(date(2027, 8, 15))
    entry = world.meta["years"]["2026"]
    assert entry["verified"] is True and world.meta["verified_through"] == 2026
    assert (entry["upstream_modified"], entry["upstream_size"]) == world.archive.stat(
        "AnnualSummary/2026/PM25.csv"
    )
    rows = world.rows(2026)
    assert {v for _, _, v in rows} == {7.0}
    assert all(line.endswith(",true") for line in (world.out / "pm25-2026.csv").read_text().splitlines()[1:])
    assert publish.pm25_overlaps(world.files()) == []
    assert "2026 verified file adopted: usable days 365 -> 365" in world.logs
    assert any(line.startswith("year-to-date: ignored 17520 rows in verified year 2026") for line in world.logs)
    assert {d[:4] for d, _, _ in world.rows(2027)} == {"2027"}


def dropped_year(tmp_path, station_data_first):
    """2026 was kept through December 20 (a full day), then the year-to-date
    file dropped 2026 before any verified 2026 file existed."""
    world = World(tmp_path)
    world.keep_verified(2025)
    kept = world.keep(2026, hours_for("2026-01-01 01:00", "2026-12-21 00:00", constant(5.0)), verified=False)
    world.ytd("2027-01-01 01:00", "2027-02-10 12:00", constant(9.0))
    world.station_data(station_data_first, "2027-02-10 11:00", constant(6.0))
    world.air_quality("2027-01-11 00:00", "2027-02-10 13:00", constant(9.0))
    before = kept.read_bytes()
    world.run(date(2027, 2, 10))
    return world, kept, before


def test_a_dropped_year_keeps_its_rows_and_takes_the_tail_from_station_data(tmp_path):
    world, kept, before = dropped_year(tmp_path, "2026-01-01 01:00")
    after = kept.read_bytes()
    # the kept rows stay byte for byte; STATION_DATA's different values for
    # the same days are not used, only its days after December 20
    assert after.startswith(before) and after != before
    rows = world.rows(2026)
    assert {v for d, _, v in rows if d <= "2026-12-20"} == {5.0}
    assert {v for d, _, v in rows if d > "2026-12-20"} == {6.0}
    hours = hours_per_day(rows)
    assert all(hours[(f"2026-12-{d}", s)] == 24 for d in range(21, 32) for s in (CLARK, KENSINGTON))
    entry = world.meta["years"]["2026"]
    assert entry["uncovered"] == [] and entry["verified"] is False
    assert entry["sources"] == [
        {"source": "year_to_date", "first_day": "2026-01-01", "last_day": "2026-12-20"},
        {"source": "station_data", "first_day": "2026-12-21", "last_day": "2026-12-31"},
    ]
    assert any("2026 HAS DROPPED OUT OF THE YEAR-TO-DATE FILE" in w for w in world.warnings)
    clark = world.meta["station_data"]["files"]["E316370"]
    assert (clark["first_stamp"], clark["last_stamp"]) == ("2026-01-01 01:00", "2027-02-10 11:00")
    assert clark["upstream_size"] == (world.remote / airquality_fetch.STATION_DATA_PATH.format(ems_id="E316370")).stat().st_size
    assert publish.pm25_overlaps(world.files()) == []


def test_a_dropped_year_no_source_still_holds_is_recorded_uncovered(tmp_path, monkeypatch):
    """What the archive showed on 2026-12-01: the year-to-date file has
    dropped a year and STATION_DATA no longer holds it either. The kept file
    stays byte for byte, nothing is invented for the missing tail, the tail
    is recorded as uncovered, and the run succeeds."""
    world, kept, before = dropped_year(tmp_path, "2027-01-01 01:00")
    assert kept.read_bytes() == before
    entry = world.meta["years"]["2026"]
    assert entry["sha256"] == common.sha256_file(kept)
    assert entry["fetched_at"] == "2026-12-01T17:36:42+00:00"  # nothing new came in
    assert entry["last_day"] == "2026-12-20"
    assert entry["uncovered"] == [{"from": "2026-12-21", "to": "2026-12-31"}]
    assert publish.pm25_uncovered(world.meta) == [{"from": "2026-12-21", "to": "2026-12-31"}]
    assert any("no source holds 2026-12-21 to 2026-12-31" in w for w in world.warnings)
    publish.verify_pm25_inputs(world.meta, world.data_raw)

    # through main() as well: exit 0 and the record saved
    world2, kept2, before2 = World(tmp_path / "again"), None, None
    world2.keep_verified(2025)
    kept2 = world2.keep(2026, hours_for("2026-01-01 01:00", "2026-12-21 00:00", constant(5.0)), verified=False)
    before2 = kept2.read_bytes()
    world2.ytd("2027-01-01 01:00", "2027-02-10 12:00")
    world2.station_data("2027-01-01 01:00", "2027-02-10 11:00")
    world2.air_quality("2027-01-11 00:00", "2027-02-10 13:00")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"trips": {}, "reference": {"bc_env_airquality": world2.meta}}))
    monkeypatch.setattr(common, "MANIFEST_PATH", manifest)
    monkeypatch.setattr(airquality_fetch, "AIRQUALITY_DIR", world2.out)
    assert airquality_fetch.main([], archive=world2.archive, today=date(2027, 2, 10)) == 0
    saved = json.loads(manifest.read_text())["reference"]["bc_env_airquality"]
    assert saved["years"]["2026"]["uncovered"] == [{"from": "2026-12-21", "to": "2026-12-31"}]
    assert kept2.read_bytes() == before2


def test_a_january_1_midnight_row_while_the_previous_year_is_verified(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2026, constant(7.0))
    # a year-to-date file that starts with the hour stamped 2027-01-01 00:00
    world.ytd("2027-01-01 00:00", "2027-02-10 12:00", constant(99.0))
    world.station_data("2027-01-01 01:00", "2027-02-10 11:00")
    world.air_quality("2027-01-11 00:00", "2027-02-10 13:00")
    world.run(date(2027, 2, 10))
    everything = [row for path in world.files() for row in airquality_fetch.read_kept(path)]
    hours = hours_per_day(everything)
    assert hours[("2026-12-31", CLARK)] == hours[("2026-12-31", KENSINGTON)] == 24
    assert {v for d, _, v in everything if d == "2026-12-31"} == {7.0}
    assert {d[:4] for d, _, _ in world.rows(2027)} == {"2027"}
    assert "year-to-date: ignored 2 rows in verified year 2026 (2 of them stamped 2027-01-01 00:00)" in world.logs
    assert publish.pm25_overlaps(world.files()) == []


def test_a_half_uploaded_verified_file_is_not_adopted(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2025)
    world.keep(2026, hours_for("2026-01-01 01:00", "2027-01-01 00:00", constant(9.0)), verified=False)
    # Burnaby sorts first, so an upload cut short loses Clark Drive's tail
    world.annual(2026, stations=(KENSINGTON,))
    path = world.remote / "AnnualSummary/2026/PM25.csv"
    full = path.read_text()
    world.annual(2026, stations=(CLARK,), last="2026-12-15 10:00")
    path.write_text(full + "".join(path.read_text().splitlines(keepends=True)[1:]))
    world.ytd("2026-01-01 01:00", "2027-08-15 12:00", constant(9.0))
    world.station_data("2026-01-01 01:00", "2027-08-15 11:00")
    world.air_quality("2027-07-16 00:00", "2027-08-15 13:00")
    world.run(date(2027, 8, 15))
    entry = world.meta["years"]["2026"]
    assert entry["verified"] is False and "upstream_modified" not in entry
    assert world.meta["verified_through"] == 2025
    assert any("2026: not adopted" in w and "Vancouver Clark Drive has no December 31 24:00 row" in w for w in world.warnings)
    assert {v for _, _, v in world.rows(2026)} == {9.0}


@pytest.mark.parametrize("listing", [["2024", "2025"], ["2024"]], ids=["folder-without-file", "folder-gone"])
def test_a_verified_year_is_never_demoted(tmp_path, listing):
    world = World(tmp_path)
    kept = world.keep_verified(2025)
    before = kept.read_bytes()
    (world.remote / "AnnualSummary/2025/PM25.csv").unlink()
    world.archive.listing = listing
    world.ytd("2025-12-20 01:00", "2026-03-01 12:00", constant(9.0))  # still holds some 2025
    world.station_data("2026-01-01 01:00", "2026-03-01 11:00")
    world.air_quality("2026-01-30 00:00", "2026-03-01 13:00")
    world.run(date(2026, 3, 1), start=2025)
    entry = world.meta["years"]["2025"]
    assert entry["verified"] is True and world.meta["verified_through"] == 2025
    assert kept.read_bytes() == before
    assert any("never demoted" in w for w in world.warnings)
    assert {d[:4] for d, _, _ in world.rows(2026)} == {"2026"}
    assert publish.pm25_overlaps(world.files()) == []


def test_a_revised_verified_file_is_picked_up_and_its_changes_reported(tmp_path):
    world = World(tmp_path)

    def first_release(stamp, station):
        return 40.0 if (stamp - timedelta(hours=1)).date() == date(2025, 8, 5) else 10.0

    def revision(stamp, station):
        return 30.0 if (stamp - timedelta(hours=1)).date() == date(2025, 8, 6) else 10.0

    kept = world.keep_verified(2025, first_release)
    before = kept.read_bytes()
    world.annual(2025, revision)
    world.archive.modified["AnnualSummary/2025/PM25.csv"] = "2027-06-01T18:00:00+00:00"
    world.ytd("2026-01-01 01:00", "2026-03-01 12:00")
    world.station_data("2026-01-01 01:00", "2026-03-01 11:00")
    world.air_quality("2026-01-30 00:00", "2026-03-01 13:00")
    world.run(date(2026, 3, 1), start=2025)
    entry = world.meta["years"]["2025"]
    assert entry["upstream_modified"] == "2027-06-01T18:00:00+00:00"
    assert kept.read_bytes() != before and entry["sha256"] == common.sha256_file(kept)
    assert entry["fetched_at"] == NOW
    report = world.logs[world.logs.index("2025 verified file revised: usable days 365 -> 365"):]
    assert report[1:3] == ["  2025-08-05: smoke -> clear", "  2025-08-06: clear -> smoke"]


def test_seeding_records_the_archive_without_downloading_before_the_cutoff(tmp_path):
    world = World(tmp_path)
    kept = world.keep_verified(2025, record_upstream=False)
    before = kept.read_bytes()
    world.ytd("2026-01-01 01:00", "2026-03-01 12:00")
    world.station_data("2026-01-01 01:00", "2026-03-01 11:00")
    world.air_quality("2026-01-30 00:00", "2026-03-01 13:00")
    world.run(date(2026, 3, 1), start=2025)
    entry = world.meta["years"]["2025"]
    assert entry["upstream_modified"] == VERIFIED_STAMP
    assert "AnnualSummary/2025/PM25.csv" not in world.archive.fetched
    assert kept.read_bytes() == before and entry["fetched_at"] == "2026-12-01T17:36:42+00:00"


def test_seeding_downloads_a_file_the_archive_changed_on_or_after_the_cutoff(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2025, record_upstream=False)
    world.archive.modified["AnnualSummary/2025/PM25.csv"] = "2026-12-01T00:00:00+00:00"
    world.ytd("2026-01-01 01:00", "2026-03-01 12:00")
    world.station_data("2026-01-01 01:00", "2026-03-01 11:00")
    world.air_quality("2026-01-30 00:00", "2026-03-01 13:00")
    world.run(date(2026, 3, 1), start=2025)
    assert "AnnualSummary/2025/PM25.csv" in world.archive.fetched
    assert world.meta["years"]["2025"]["upstream_modified"] == "2026-12-01T00:00:00+00:00"
    assert "2025 verified file revised: usable days 365 -> 365" in world.logs


def test_the_migration_renames_the_year_to_date_file(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2025)
    ytd = world.out / "pm25-ytd.csv"
    airquality_fetch.write_filtered(hours_for("2026-01-01 01:00", "2026-11-30 12:00"), ytd, verified=False)
    before = ytd.read_bytes()
    world.meta["years"]["ytd"] = {
        "file": "airquality/pm25-ytd.csv", "usable_days": 333, "verified": False,
        "sha256": common.sha256_file(ytd), "fetched_at": "2026-12-01T17:36:42+00:00",
    }
    assert airquality_fetch.migrate_ytd(world.meta, world.out, log=world.logs.append)
    assert "ytd" not in world.meta["years"] and not ytd.exists()
    assert (world.out / "pm25-2026.csv").read_bytes() == before
    entry = world.meta["years"]["2026"]
    assert entry["sha256"] == world.meta["years"]["2026"]["sha256"] == common.sha256_file(world.out / "pm25-2026.csv")
    assert (entry["first_day"], entry["last_day"], entry["usable_days"]) == ("2026-01-01", "2026-11-30", 333)
    assert list(world.meta["years"]) == ["2025", "2026"]


def kept_files(tmp_path, files: dict[str, list[tuple[str, str, float]]]):
    data_raw = tmp_path / "data-raw"
    (data_raw / "airquality").mkdir(parents=True)
    reference = {"years": {}}
    for name, rows in files.items():
        path = data_raw / "airquality" / name
        airquality_fetch.write_filtered(rows, path, verified=True)
        reference["years"][name] = {"file": f"airquality/{name}", "sha256": common.sha256_file(path)}
    return data_raw, reference


def test_publish_passes_files_that_give_each_day_one_owner(tmp_path):
    data_raw, reference = kept_files(tmp_path, {
        "pm25-2025.csv": hours_for("2025-12-31 01:00", "2026-01-01 00:00"),
        "pm25-2026.csv": hours_for("2026-01-01 01:00", "2026-01-02 00:00"),
    })
    publish.verify_pm25_inputs(reference, data_raw)


def test_publish_fails_when_two_files_share_a_day_and_station(tmp_path):
    data_raw, reference = kept_files(tmp_path, {
        "pm25-2025.csv": hours_for("2025-12-31 01:00", "2026-01-01 00:00"),
        # a year-to-date copy that also holds December 31
        "pm25-2026.csv": hours_for("2025-12-31 13:00", "2026-01-02 00:00"),
    })
    with pytest.raises(SystemExit, match="2 day and station pairs are in more than one file"):
        publish.verify_pm25_inputs(reference, data_raw)


def test_publish_fails_on_a_day_with_more_than_24_hours(tmp_path):
    day = hours_for("2026-03-01 01:00", "2026-03-02 00:00")
    data_raw, reference = kept_files(tmp_path, {"pm25-2026.csv": day + [("2026-03-01", CLARK, 5.0)]})
    with pytest.raises(SystemExit, match="1 day and station pairs have more than 24 hours"):
        publish.verify_pm25_inputs(reference, data_raw)


def test_committed_artifact_verified_through_matches_the_manifest():
    aq = json.loads((common.REPO_ROOT / "src" / "data" / "generated" / "airquality.json").read_text())
    reference = json.loads((common.REPO_ROOT / "pipeline" / "manifest.json").read_text())["reference"]
    block = reference["bc_env_airquality"]
    assert int(aq["verifiedThrough"][:4]) == block["verified_through"]
    assert aq["uncovered"] == publish.pm25_uncovered(block)
    assert "ytd" not in block["years"]
    for year, entry in block["years"].items():
        assert entry["file"] == f"airquality/pm25-{year}.csv"
        assert ("upstream_modified" in entry) == entry["verified"]
