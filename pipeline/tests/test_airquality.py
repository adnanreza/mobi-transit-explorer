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
        self.stats: list[str] = []

    def list_names(self, path):
        assert path == airquality_fetch.ANNUAL_DIR
        if self.fail_listing:
            raise OSError("421 simulated: service not available")
        if self.listing is not None:
            return list(self.listing)
        return sorted(p.name for p in (self.root / path).iterdir())

    def stat(self, path):
        self.stats.append(path)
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
            "partial": [],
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
        day = (stamp - timedelta(hours=1)).date()
        if day == date(2025, 3, 3) and station == KENSINGTON and stamp.hour < 10:
            return None  # ten hours withdrawn: the day stops being usable
        return 30.0 if day == date(2025, 8, 6) else 10.0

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
    report = world.logs[world.logs.index("2025 verified file revised: usable days 365 -> 364"):]
    assert report[1:5] == [
        "  stopped being usable: 2025-03-03",
        "  started being usable: none",
        "  smoke flag changed: 2025-08-05 smoke -> clear; 2025-08-06 clear -> smoke",
        "  day means changed: 4 (largest 2025-08-05 Burnaby Kensington Park: 40.0 -> 10.0 ug/m3)",
    ]
    # the same summary is stored for the pre-merge review to read
    change = entry["last_change"]
    assert (change["at"], change["what"]) == (NOW, "verified file revised")
    assert change["smoke_flag_changes"] == [
        {"day": "2025-08-05", "before": "smoke", "after": "clear"},
        {"day": "2025-08-06", "before": "clear", "after": "smoke"},
    ]
    assert change["day_means_changed"] == 4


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
        assert {"sources", "first_day", "last_day", "usable_days", "sha256", "uncovered", "partial"} <= set(entry)


# ---------------------------------------------------------------------------
# Spec 056, fixes from the pre-merge diff review.


def snapshot(world):
    return {p.name: p.read_bytes() for p in sorted(world.out.iterdir())}


def feed_2027(world, last="2027-02-10 12:00"):
    """Live sources that hold 2027 only."""
    world.ytd("2027-01-01 01:00", last)
    world.station_data("2027-01-01 01:00", "2027-02-10 11:00")
    world.air_quality("2027-01-11 00:00", "2027-02-10 13:00")


def kept_through_december_20(world):
    return world.keep(2026, hours_for("2026-01-01 01:00", "2026-12-21 00:00", constant(5.0)), verified=False)


# H1: a kept unverified file that cannot be trusted stops the run.

def test_an_unverified_kept_file_that_fails_its_checksum_stops_the_run(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2025)
    kept_through_december_20(world)
    world.meta["years"]["2026"]["sha256"] = "0" * 64  # e.g. a manifest checked out from before
    feed_2027(world)
    before, meta_before = snapshot(world), copy.deepcopy(world.meta)
    with pytest.raises(airquality_fetch.FetchAborted, match="pm25-2026.csv does not match its manifest checksum") as exc:
        world.run(date(2027, 2, 10))
    assert "may be the only copy" in str(exc.value)
    assert "delete the file to rebuild 2026 from the archive alone" in str(exc.value)
    assert snapshot(world) == before and world.meta == meta_before
    assert world.archive.fetched == []


def test_a_kept_file_the_manifest_does_not_know_stops_the_run(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2025)
    airquality_fetch.write_filtered(hours_for("2026-01-01 01:00", "2026-12-21 00:00"), world.out / "pm25-2026.csv", False)
    feed_2027(world)
    before = snapshot(world)
    with pytest.raises(airquality_fetch.FetchAborted, match="pm25-2026.csv is on disk but pipeline/manifest.json has no entry"):
        world.run(date(2027, 2, 10))
    assert snapshot(world) == before


def test_a_failed_write_leaves_every_file_and_the_manifest_as_they_were(tmp_path, monkeypatch):
    world = World(tmp_path)
    world.keep_verified(2025)
    world.keep(2026, hours_for("2026-01-01 01:00", "2026-12-21 00:00", constant(5.0)), verified=False)
    world.keep(2027, hours_for("2027-01-01 01:00", "2027-02-01 00:00", constant(5.0)), verified=False)
    world.ytd("2026-01-01 01:00", "2027-02-10 12:00")
    world.station_data("2026-01-01 01:00", "2027-02-10 11:00")
    world.air_quality("2027-01-11 00:00", "2027-02-10 13:00")
    real = airquality_fetch.write_filtered

    def disk_full_on_2027(rows, dest, verified):
        if "2027" in dest.name:
            dest.write_text("obs_date,station_name,raw_value,verified\n2027-01-01,Vanc")
            raise OSError(28, "No space left on device")
        return real(rows, dest, verified)

    monkeypatch.setattr(airquality_fetch, "write_filtered", disk_full_on_2027)
    saved = []
    before, meta_before = snapshot(world), copy.deepcopy(world.meta)
    with pytest.raises(OSError):
        world.run(date(2027, 2, 10), save=lambda: saved.append(True))
    assert snapshot(world) == before  # 2026 not replaced, no temporary files left
    assert world.meta == meta_before and saved == []
    monkeypatch.setattr(airquality_fetch, "write_filtered", real)
    world.run(date(2027, 2, 10), save=lambda: saved.append(True))
    assert saved == [True]
    publish.verify_pm25_inputs(world.meta, world.data_raw)


def test_publish_does_not_tell_the_operator_to_rebuild_over_a_mismatched_file(tmp_path):
    data_raw, reference = kept_files(tmp_path, {"pm25-2026.csv": hours_for("2026-03-01 01:00", "2026-03-02 00:00")})
    with (data_raw / "airquality" / "pm25-2026.csv").open("a") as handle:
        handle.write("2026-03-02,Vancouver Clark Drive,5.0,true\n")
    with pytest.raises(SystemExit) as exc:
        publish.verify_pm25_inputs(reference, data_raw)
    message = str(exc.value)
    assert "may be the only copy" in message and "re-run" not in message


# M1: days the province published without readings stay covered after a drop.

def test_a_dropped_year_keeps_days_published_without_readings(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2025)

    def published(stamp, station):
        day = (stamp - timedelta(hours=1)).date()
        if day == date(2026, 1, 1):
            return None  # like 2018-01-01: no reading at either station
        if station == KENSINGTON and day >= date(2026, 12, 30):
            return None
        return 5.0

    kept = world.keep(
        2026, hours_for("2026-01-01 01:00", "2027-01-01 00:00", published), verified=False,
        sources=[{"source": "year_to_date", "first_day": "2026-01-01", "last_day": "2026-12-31"}],
    )
    before = kept.read_bytes()
    feed_2027(world)
    world.run(date(2027, 2, 10))
    entry = world.meta["years"]["2026"]
    assert kept.read_bytes() == before
    assert entry["uncovered"] == [] and entry["partial"] == []
    assert entry["sources"] == [{"source": "year_to_date", "first_day": "2026-01-01", "last_day": "2026-12-31"}]


# M2: a checksum is never re-recorded for a year the run did not rebuild.

@pytest.mark.parametrize("case", ["below-start", "folder-not-listed", "folder-without-file"])
def test_a_verified_year_the_run_does_not_rebuild_keeps_its_recorded_checksum(tmp_path, case):
    world = World(tmp_path)
    world.keep_verified(2024)
    world.keep_verified(2025)
    path = world.out / "pm25-2024.csv"
    good = world.meta["years"]["2024"]["sha256"]
    lines = path.read_text().splitlines(keepends=True)
    path.write_text("".join(lines[: len(lines) // 2]))  # truncated
    start = 2025 if case == "below-start" else 2024
    if case == "folder-not-listed":
        world.archive.listing = ["2025"]
    if case == "folder-without-file":
        (world.remote / "AnnualSummary/2024/PM25.csv").unlink()
    world.ytd("2026-01-01 01:00", "2026-03-01 12:00")
    world.station_data("2026-01-01 01:00", "2026-03-01 11:00")
    world.air_quality("2026-01-30 00:00", "2026-03-01 13:00")
    world.run(date(2026, 3, 1), start=start)
    assert world.meta["years"]["2024"]["sha256"] == good
    assert any("pm25-2024.csv is missing or does not match" in w for w in world.warnings)
    with pytest.raises(SystemExit, match="pm25-2024.csv does not match its manifest checksum"):
        publish.verify_pm25_inputs(world.meta, world.data_raw)


# M3: a kept day never loses readings, and a lone midnight row does not hide a drop.

def test_a_feed_that_starts_with_the_midnight_row_still_shows_the_drop(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2025)
    kept = world.keep(2026, hours_for("2026-01-01 01:00", "2027-01-01 00:00", constant(5.0)), verified=False)
    before = kept.read_bytes()
    world.ytd("2027-01-01 00:00", "2027-01-20 12:00", constant(9.0))
    world.station_data("2027-01-01 01:00", "2027-01-20 11:00", constant(6.0))
    # the 30-day file's first day is a single hour, December 20's last
    world.air_quality("2026-12-21 00:00", "2027-01-20 13:00", constant(7.0))
    world.run(date(2027, 1, 20))
    assert any("2026 HAS DROPPED OUT OF THE YEAR-TO-DATE FILE" in w for w in world.warnings)
    assert kept.read_bytes() == before
    assert hours_per_day(world.rows(2026))[("2026-12-20", CLARK)] == 24


def test_station_data_never_replaces_a_dropped_years_kept_rows(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2025)
    kept = world.keep(2026, hours_for("2026-01-01 01:00", "2027-01-01 00:00", constant(5.0)), verified=False)
    before = kept.read_bytes()
    world.ytd("2027-01-01 00:00", "2027-01-20 12:00", constant(9.0))
    world.station_data("2026-01-01 01:00", "2027-01-20 11:00", constant(6.0))  # still holds 2026
    world.air_quality("2026-12-21 00:00", "2027-01-20 13:00", constant(7.0))
    world.run(date(2027, 1, 20))
    assert kept.read_bytes() == before


def test_a_kept_day_never_loses_readings_to_absent_rows(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2026)
    world.keep(2027, hours_for("2027-01-01 01:00", "2027-02-10 00:00", constant(5.0)), verified=False)
    world.ytd("2027-01-01 01:00", "2027-02-10 12:00", constant(5.0))
    feed = world.remote / airquality_fetch.YTD_PATH
    lines = feed.read_text().splitlines(keepends=True)
    feed.write_text("".join(l for l in lines if not l.startswith(("2027-01-20 ", "2027-01-21 ", "2027-01-22 "))))
    world.run(date(2027, 2, 10))
    hours = hours_per_day(world.rows(2027))
    assert all(hours[(f"2027-01-{d}", s)] == 24 for d in (20, 21) for s in (CLARK, KENSINGTON))


# M4: a station missing from the feed stops the run.

def test_a_station_missing_from_the_feed_stops_the_run(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2026)
    world.keep(2027, hours_for("2027-01-01 01:00", "2027-02-01 00:00"), verified=False)
    feed_2027(world)
    for path in (world.remote / airquality_fetch.YTD_PATH, world.remote / airquality_fetch.AIR_QUALITY_PATH):
        path.write_text(path.read_text().replace("Burnaby Kensington Park", "Burnaby Kensington Pk"))
    before = snapshot(world)
    with pytest.raises(airquality_fetch.FetchAborted, match="has no rows for Burnaby Kensington Park"):
        world.run(date(2027, 2, 10))
    assert snapshot(world) == before


# M5 and D2: the change summary is printed and stored.

def test_the_change_summary_names_gained_and_revised_days(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2026)

    def first(stamp, station):
        return 40.0 if (stamp - timedelta(hours=1)).date() == date(2027, 1, 15) else 5.0

    def now(stamp, station):
        day = (stamp - timedelta(hours=1)).date()
        return {date(2027, 1, 15): 10.0, date(2027, 1, 20): 9.0}.get(day, 5.0)

    world.keep(2027, hours_for("2027-01-01 01:00", "2027-02-09 12:00", first), verified=False)
    world.ytd("2027-01-01 01:00", "2027-02-10 12:00", now)
    world.station_data("2027-01-01 01:00", "2027-02-10 11:00", now)
    world.air_quality("2027-01-11 00:00", "2027-02-10 13:00", now)
    world.run(date(2027, 2, 10))
    change = world.meta["years"]["2027"]["last_change"]
    assert change["what"] == "unverified readings changed" and change["at"] == NOW
    assert (change["usable_days_before"], change["usable_days_after"]) == (39, 40)
    assert change["stopped_being_usable"] == []
    assert change["started_being_usable"] == [{"from": "2027-02-09", "to": "2027-02-09"}]
    assert change["smoke_flag_changes"] == [{"day": "2027-01-15", "before": "smoke", "after": "clear"}]
    assert change["day_means_changed"] == 4  # January 15 and 20 at both stations
    assert change["largest_mean_change"] == {
        "day": "2027-01-15", "station": KENSINGTON, "before": 40.0, "after": 10.0,
    }
    assert "  smoke flag changed: 2027-01-15 smoke -> clear" in world.logs


# D1: a replacement that loses many usable days is refused.

def withdrawn(days: int):
    """Kensington Park's readings withdrawn on the first `days` days of 2025."""
    def value(stamp, station):
        day = (stamp - timedelta(hours=1)).date()
        if station == KENSINGTON and (day - date(2025, 1, 1)).days < days:
            return None
        return 7.0
    return value


def revised_2025(tmp_path, value, **run_kwargs):
    world = World(tmp_path)
    kept = world.keep_verified(2025)
    before, recorded = kept.read_bytes(), world.meta["years"]["2025"]["upstream_modified"]
    world.annual(2025, value)
    world.archive.modified["AnnualSummary/2025/PM25.csv"] = "2027-06-01T18:00:00+00:00"
    world.ytd("2026-01-01 01:00", "2026-03-01 12:00")
    world.station_data("2026-01-01 01:00", "2026-03-01 11:00")
    world.air_quality("2026-01-30 00:00", "2026-03-01 13:00")
    world.run(date(2026, 3, 1), start=2025, **run_kwargs)
    return world, kept, before, recorded


def test_a_hollow_revision_is_refused(tmp_path):
    def hollow(stamp, station):  # first and last rows kept, nothing between at Kensington Park
        return 7.0 if station == CLARK or (stamp.month, stamp.day) == (1, 1) else None

    world, kept, before, recorded = revised_2025(tmp_path, hollow)
    entry = world.meta["years"]["2025"]
    assert kept.read_bytes() == before and entry["upstream_modified"] == recorded
    assert entry["refused"] == {
        "at": NOW, "upstream_modified": "2027-06-01T18:00:00+00:00",
        "upstream_size": (world.remote / "AnnualSummary/2025/PM25.csv").stat().st_size,
        "usable_days_kept": 365, "usable_days_offered": 1,
    }
    assert any("2025: NOT ADOPTED" in w and "1 usable days where the kept verified copy has 365" in w for w in world.warnings)


@pytest.mark.parametrize(("days", "adopted"), [(36, True), (37, False)])
def test_the_ninety_percent_threshold(tmp_path, days, adopted):
    # 365 kept; 0.9 x 365 = 328.5, so 329 usable days are adopted and 328 refused
    world, kept, before, _ = revised_2025(tmp_path, withdrawn(days))
    entry = world.meta["years"]["2025"]
    assert entry["usable_days"] == (365 - days if adopted else 365)
    assert ("refused" in entry) is (not adopted)
    assert (kept.read_bytes() == before) is (not adopted)


def test_force_adopts_a_refused_revision(tmp_path):
    world, kept, before, _ = revised_2025(tmp_path, withdrawn(200), force=True)
    entry = world.meta["years"]["2025"]
    assert entry["usable_days"] == 165 and "refused" not in entry
    assert entry["upstream_modified"] == "2027-06-01T18:00:00+00:00"


def test_a_new_verified_year_is_checked_against_the_unverified_copy(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2025)
    world.keep(2026, hours_for("2026-01-01 01:00", "2027-01-01 00:00", constant(9.0)), verified=False)

    def most_withdrawn(stamp, station):
        return None if station == KENSINGTON and stamp.month < 4 else 7.0

    world.annual(2026, most_withdrawn)
    world.ytd("2026-01-01 01:00", "2027-08-15 12:00", constant(9.0))
    world.station_data("2026-01-01 01:00", "2027-08-15 11:00")
    world.air_quality("2027-07-16 00:00", "2027-08-15 13:00")
    world.run(date(2027, 8, 15))
    entry = world.meta["years"]["2026"]
    assert entry["verified"] is False and world.meta["verified_through"] == 2025
    assert entry["refused"]["usable_days_kept"] == 365
    assert any("2026: NOT ADOPTED" in w and "kept unverified copy" in w for w in world.warnings)


# Low: which folders count, verified_through, and when days are uncovered.

def test_current_and_future_year_folders_are_not_checked(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2025)
    world.annual(2026, last="2026-02-20 00:00")
    world.annual(2031)
    world.ytd("2026-01-01 01:00", "2026-03-01 12:00")
    world.station_data("2026-01-01 01:00", "2026-03-01 11:00")
    world.air_quality("2026-01-30 00:00", "2026-03-01 13:00")
    world.run(date(2026, 3, 1), start=2025)
    assert world.meta["verified_through"] == 2025
    assert {y: e["verified"] for y, e in world.meta["years"].items()} == {"2025": True, "2026": False}
    assert "2031: has not ended, so its AnnualSummary/2031/ folder is not checked" in world.logs
    assert "AnnualSummary/2031/PM25.csv" not in world.archive.stats


def test_verified_through_stops_at_a_gap(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2025)
    world.keep(2026, hours_for("2026-01-01 01:00", "2027-01-01 00:00"), verified=False)
    world.annual(2026, stations=(CLARK,))  # never passes the coverage check
    world.annual(2027)
    world.ytd("2028-01-01 01:00", "2028-08-15 12:00")
    world.station_data("2028-01-01 01:00", "2028-08-15 11:00")
    world.air_quality("2028-07-16 00:00", "2028-08-15 13:00")
    world.run(date(2028, 8, 15))
    assert world.meta["years"]["2027"]["verified"] is True
    assert world.meta["years"]["2026"]["verified"] is False
    assert world.meta["verified_through"] == 2025
    assert any(w.startswith("2026 is not verified but later years are") for w in world.warnings)
    # publish caps the artifact's verifiedThrough the same way
    rows = [{"date_key": date(y, 12, 31), "verified": v} for y, v in ((2025, True), (2026, False), (2027, True))]
    assert publish.last_verified_day(rows, 2025) == "2025-12-31"


def test_uncovered_waits_until_the_feed_has_moved_past_the_year(tmp_path):
    # The calendar has turned, but the feed still ends on December 28
    world = World(tmp_path)
    world.keep_verified(2025)
    kept_through_december_20(world)
    world.ytd("2026-01-01 01:00", "2026-12-28 12:00", constant(5.0))
    world.station_data("2026-01-01 01:00", "2026-12-28 11:00", constant(5.0))
    world.air_quality("2026-11-29 00:00", "2026-12-28 13:00", constant(5.0))
    world.run(date(2027, 1, 2))
    entry = world.meta["years"]["2026"]
    assert entry["uncovered"] == []
    assert entry["partial"] == [{"from": "2026-12-28", "to": "2026-12-28"}]


@pytest.mark.parametrize(
    ("aq_first", "uncovered"),
    [
        ("2026-12-25 00:00", "2026-12-24"),  # December 24 holds one hour: not held
        ("2026-12-24 06:00", "2026-12-23"),  # December 24 holds 19 readings: usable, so held
    ],
)
def test_a_fragment_counts_as_held_only_when_usable(tmp_path, aq_first, uncovered):
    world = World(tmp_path)
    world.keep_verified(2025)
    kept_through_december_20(world)
    world.ytd("2027-01-01 01:00", "2027-01-20 12:00")
    world.station_data("2027-01-01 01:00", "2027-01-20 11:00")
    world.air_quality(aq_first, "2027-01-20 13:00")
    world.run(date(2027, 1, 20))
    assert world.meta["years"]["2026"]["uncovered"] == [{"from": "2026-12-21", "to": uncovered}]


def test_unverified_suffix_folders_and_repeated_names_do_not_count(tmp_path):
    lines = (FIXTURES / "AnnualSummary.list.txt").read_text().splitlines()
    lines += ["08-01-27  10:00AM       <DIR>          2026_Unverified"]
    assert "2026_Unverified" in airquality_fetch.listing_names(lines)
    world = World(tmp_path)
    world.keep_verified(2025)
    write_source(world.remote / "AnnualSummary/2026_Unverified/PM25.csv", "annual",
                 "2026-01-01 01:00", "2027-01-01 00:00")
    world.archive.listing = ["2025", "2025", "2026_Unverified", "README.txt"]
    feed_2027(world)
    world.ytd("2026-01-01 01:00", "2027-02-10 12:00")
    world.archive.stats.clear()
    world.run(date(2027, 2, 10))
    assert world.meta["verified_through"] == 2025
    assert world.meta["years"]["2026"]["verified"] is False
    assert world.archive.stats.count("AnnualSummary/2025/PM25.csv") == 1  # listed twice, checked once


# M6: behaviour the first tests let mutations through on.

def test_a_download_whose_size_differs_from_the_listing_stops_the_run(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2025)
    world.ytd("2026-01-01 01:00", "2026-03-01 12:00")
    world.station_data("2026-01-01 01:00", "2026-03-01 11:00")
    world.air_quality("2026-01-30 00:00", "2026-03-01 13:00")
    real = world.archive.stat

    def grown(path):
        remote = real(path)
        return airquality_fetch.Remote(remote.modified, remote.size - 100) if path == airquality_fetch.AIR_QUALITY_PATH else remote

    world.archive.stat = grown
    before = snapshot(world)
    with pytest.raises(airquality_fetch.FetchAborted, match="it may be mid-upload"):
        world.run(date(2026, 3, 1), start=2025)
    assert snapshot(world) == before


def test_a_late_download_failure_changes_nothing(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2025)
    world.keep(2026, hours_for("2026-01-01 01:00", "2027-01-01 00:00", constant(9.0)), verified=False)
    world.annual(2026)  # a verified file that would be adopted
    world.ytd("2026-01-01 01:00", "2027-08-15 12:00")
    world.station_data("2026-01-01 01:00", "2027-08-15 11:00")
    world.air_quality("2027-07-16 00:00", "2027-08-15 13:00")
    real = world.archive.fetch

    def lost_connection(path, dest):
        if path == airquality_fetch.AIR_QUALITY_PATH:
            raise OSError("425 simulated: data connection lost")
        return real(path, dest)

    world.archive.fetch = lost_connection
    before, meta_before = snapshot(world), copy.deepcopy(world.meta)
    with pytest.raises(airquality_fetch.FetchAborted, match="could not download"):
        world.run(date(2027, 8, 15))
    assert snapshot(world) == before  # the verified 2026 file was not written, no temp files left
    assert world.meta == meta_before


def test_a_verified_kept_file_that_fails_its_checksum_is_downloaded_again(tmp_path):
    world = World(tmp_path)
    kept = world.keep_verified(2025)
    good = kept.read_bytes()
    with kept.open("a") as handle:
        handle.write("2025-12-31,Vancouver Clark Drive,99.0,true\n")
    world.ytd("2026-01-01 01:00", "2026-03-01 12:00")
    world.station_data("2026-01-01 01:00", "2026-03-01 11:00")
    world.air_quality("2026-01-30 00:00", "2026-03-01 13:00")
    world.run(date(2026, 3, 1), start=2025)
    assert "AnnualSummary/2025/PM25.csv" in world.archive.fetched
    assert kept.read_bytes() == good


def test_seeding_downloads_when_the_kept_file_fails_its_checksum(tmp_path):
    world = World(tmp_path)
    kept = world.keep_verified(2025, record_upstream=False)
    with kept.open("a") as handle:
        handle.write("2025-12-31,Vancouver Clark Drive,99.0,true\n")
    world.ytd("2026-01-01 01:00", "2026-03-01 12:00")
    world.station_data("2026-01-01 01:00", "2026-03-01 11:00")
    world.air_quality("2026-01-30 00:00", "2026-03-01 13:00")
    world.run(date(2026, 3, 1), start=2025)
    assert "AnnualSummary/2025/PM25.csv" in world.archive.fetched


def test_a_missing_year_to_date_file_stops_the_run(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2025)
    world.station_data("2026-01-01 01:00", "2026-03-01 11:00")
    world.air_quality("2026-01-30 00:00", "2026-03-01 13:00")
    meta_before = copy.deepcopy(world.meta)
    with pytest.raises(airquality_fetch.FetchAborted, match="the archive has no Hourly_Raw_Air_Data/Year_to_Date/PM25.csv"):
        world.run(date(2026, 3, 1), start=2025)
    assert world.meta == meta_before


def test_publish_fails_on_a_file_holding_another_years_rows(tmp_path):
    data_raw, reference = kept_files(tmp_path, {"pm25-2026.csv": hours_for("2025-12-31 01:00", "2026-01-01 00:00")})
    with pytest.raises(SystemExit, match="pm25-2026.csv holds 48 rows of another year"):
        publish.verify_pm25_inputs(reference, data_raw)


def test_a_verified_file_missing_its_first_hours_is_not_adopted(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2025)
    world.keep(2026, hours_for("2026-01-01 01:00", "2027-01-01 00:00", constant(9.0)), verified=False)
    path = world.annual(2026)
    lines = path.read_text().splitlines(keepends=True)
    path.write_text("".join(l for l in lines if not (CLARK in l and l.startswith('"2026-01-01 0'))))
    world.ytd("2026-01-01 01:00", "2027-08-15 12:00", constant(9.0))
    world.station_data("2026-01-01 01:00", "2027-08-15 11:00")
    world.air_quality("2027-07-16 00:00", "2027-08-15 13:00")
    world.run(date(2027, 8, 15))
    assert world.meta["years"]["2026"]["verified"] is False
    assert any("Vancouver Clark Drive has no January 1 01:00 row" in w for w in world.warnings)


def test_a_tie_on_a_partial_last_day_goes_to_the_earlier_source(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2026)
    world.ytd("2027-01-01 01:00", "2027-02-10 12:00", constant(9.0))
    world.station_data("2027-01-01 01:00", "2027-02-10 13:00", constant(6.0))
    world.air_quality("2027-01-11 00:00", "2027-02-10 13:00", constant(7.0))
    world.run(date(2027, 2, 10))
    assert {v for d, _, v in world.rows(2027) if d == "2027-02-10"} == {6.0}


def test_force_downloads_an_unchanged_verified_year(tmp_path):
    world = World(tmp_path)
    world.keep_verified(2025)
    world.ytd("2026-01-01 01:00", "2026-03-01 12:00")
    world.station_data("2026-01-01 01:00", "2026-03-01 11:00")
    world.air_quality("2026-01-30 00:00", "2026-03-01 13:00")
    world.run(date(2026, 3, 1), start=2025)
    assert "AnnualSummary/2025/PM25.csv" not in world.archive.fetched
    world.run(date(2026, 3, 1), start=2025, force=True)
    assert "AnnualSummary/2025/PM25.csv" in world.archive.fetched


def test_a_run_leaves_no_temporary_files(tmp_path, monkeypatch):
    world = World(tmp_path)
    world.keep_verified(2025)
    world.ytd("2026-01-01 01:00", "2026-03-01 12:00")
    world.station_data("2026-01-01 01:00", "2026-03-01 11:00")
    world.air_quality("2026-01-30 00:00", "2026-03-01 13:00")
    world.run(date(2026, 3, 1), start=2025)
    assert [p.name for p in world.out.iterdir() if p.name.startswith(".")] == []
    # main() replaces the manifest in one step and leaves no temporary copy
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"trips": {}, "reference": {"bc_env_airquality": world.meta}}))
    monkeypatch.setattr(common, "MANIFEST_PATH", manifest)
    monkeypatch.setattr(airquality_fetch, "AIRQUALITY_DIR", world.out)
    assert airquality_fetch.main(["--start", "2025"], archive=world.archive, today=date(2026, 3, 1)) == 0
    assert [p.name for p in tmp_path.iterdir() if p.name.startswith(".")] == []
    assert json.loads(manifest.read_text())["reference"]["bc_env_airquality"]["verified_through"] == 2025


def test_a_record_written_before_partial_existed_does_not_carry_its_newest_day_as_held(tmp_path):
    # The first commit of spec 056 wrote no `partial`. Its newest day (here
    # December 20, twelve hours) must not count as held after a drop.
    world = World(tmp_path)
    world.keep_verified(2025)
    world.keep(2026, hours_for("2026-01-01 01:00", "2026-12-20 12:00", constant(5.0)), verified=False)
    del world.meta["years"]["2026"]["partial"]
    feed_2027(world)
    world.run(date(2027, 2, 10))
    assert world.meta["years"]["2026"]["uncovered"] == [{"from": "2026-12-20", "to": "2026-12-31"}]
    assert world.meta["years"]["2026"]["partial"] == [{"from": "2026-12-20", "to": "2026-12-20"}]
