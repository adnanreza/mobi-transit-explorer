"""Fetch BC ENV hourly PM2.5 for the smoke-day analysis (specs 045, 052, 056).

Two stations of record, chosen empirically from the archive itself (the
station metadata sheet's opened dates are wrong; coverage is derived from
the data files, never the metadata):

  - Vancouver Clark Drive (EMS E316370): the only station inside Mobi's
    service area with full hourly coverage across the whole trip window. It
    sits beside a truck route, so alone it would overstate local traffic
    pollution.
  - Burnaby Kensington Park (EMS 0310177): the regional corroborator.
    Wildfire smoke is regional and elevates both stations at once; truck
    traffic cannot.

What the province publishes under ftp://ftp.env.gov.bc.ca/pub/outgoing/AIR/
(spec 056, read from the archive itself):

  - AnnualSummary/{year}/PM25.csv: the verified readings for one year. Each
    has appeared in the summer after its year (2023's in August 2024, 2024's
    in July 2025, 2025's in August 2026), and the province has rewritten
    published files later (2021 and 2022, about a year after release).
  - Hourly_Raw_Air_Data/Year_to_Date/PM25.csv: unverified readings from the
    day after the last verified year to the latest hour, rebuilt daily. It
    does not reset on January 1, as this docstring and specs 049 and 052 once
    said. It drops a year when that year's verified file is published, so in
    January 2027 it holds 2026 and 2027.
  - Hourly_Raw_Air_Data/Year_to_Date/STATION_DATA/{EMS_ID}.csv: one file per
    station with every parameter (PM2.5 is PM25_RAW), rebuilt daily, with
    the same values hour for hour. How long it keeps a year is not known.
    The 2026-12-01 investigation read it as "until that year's weather data
    is verified". That day's midday rebuild dropped 2025 from both files
    while 2025 weather was still unverified, and the afternoon rebuild put
    2025 back in both. No rule is established,
    so nothing here assumes one: STATION_DATA is a second source that may or
    may not still hold a year the year-to-date file has dropped. Each run
    uses the hours the files hold and records their first and last hour in
    the manifest.
  - Hourly_Raw_Air_Data/Air_Quality/PM25.csv: a rolling 30 days.

How the kept files are built:

  - One file per year, data-raw/airquality/pm25-{year}.csv, and one manifest
    entry per year. A source row belongs to the year of its day (the DATE
    column, or hour_ending_day of DATE_PST), so no two files share a day.
  - Verified years are read from the archive, not from a constant: a year
    counts once AnnualSummary/{year}/PM25.csv exists and holds both stations
    from the January 1 01:00 row to the December 31 24:00 row. A verified
    year is never demoted. Its upstream modification time and size are
    recorded; when either changes, the file is downloaded again and the run
    prints the usable days before and after and every day whose smoke flag
    changed. The same report prints when a year's verified file first
    appears and replaces the unverified one; the year-to-date rows for that
    year are ignored from then on.
  - An unverified year takes each day, at each station, whole from the first
    of these whose span (its first to last day at that station) includes the
    day: the year-to-date file, the STATION_DATA files, the 30-day file, the
    kept file. On a source's last day, when that source has fewer than 24
    readings, the source with the most readings that day supplies it.
  - A year has dropped out of the year-to-date file when it is unverified,
    kept, and the year-to-date file starts after the kept file ends. The run
    says so, keeps the kept rows as they are, and takes later days from
    STATION_DATA or the 30-day file only where they still hold them. Days of
    a finished year that no source covers are recorded as "uncovered" and
    the site names them. Nothing is estimated.

Source files are up to ~110 MB with every BC station; only the two stations'
rows are kept, normalized to obs_date,station_name,raw_value,verified. The
layouts differ (annual and STATION_DATA files carry DATE and TIME, the
year-to-date and 30-day files only DATE_PST; STATION_DATA names the value
PM25_RAW), which is why normalization happens here and not in SQL.

The archive is read with an anonymous FTP login. A failed listing, check or
download stops the run before anything is written. Run it on its own: it
rewrites pipeline/manifest.json.

Contains information licensed under the Open Government Licence - British
Columbia. https://catalogue.data.gov.bc.ca/dataset/77eeadf4-0c19-48bf-a47a-fa9eef01f409

Usage: python pipeline/airquality_fetch.py [--start 2017] [--force] [--migrate-only]
"""

from __future__ import annotations

import argparse
import csv
import ftplib
import os
import re
import sys
import tempfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, NamedTuple, Protocol

import common

AIRQUALITY_DIR = common.DATA_RAW / "airquality"
FTP_HOST = "ftp.env.gov.bc.ca"
FTP_ROOT = "/pub/outgoing/AIR"
ANNUAL_DIR = "AnnualSummary"
ANNUAL_PATH = "AnnualSummary/{year}/PM25.csv"
YTD_PATH = "Hourly_Raw_Air_Data/Year_to_Date/PM25.csv"
STATION_DATA_PATH = "Hourly_Raw_Air_Data/Year_to_Date/STATION_DATA/{ems_id}.csv"
AIR_QUALITY_PATH = "Hourly_Raw_Air_Data/Air_Quality/PM25.csv"
SOURCE_URL = "https://catalogue.data.gov.bc.ca/dataset/77eeadf4-0c19-48bf-a47a-fa9eef01f409"

PRIMARY_STATION = "Vancouver Clark Drive"
CORROBORATING_STATION = "Burnaby Kensington Park"
STATIONS = (PRIMARY_STATION, CORROBORATING_STATION)
EMS_IDS = {PRIMARY_STATION: "E316370", CORROBORATING_STATION: "0310177"}

# Carried through the manifest into airquality.json so the app can render
# attribution from the artifact, exactly as crashcontext.json does for ICBC.
LICENCE = {
    "name": "Open Government Licence - British Columbia",
    "version": "2.0",
    "url": "https://www2.gov.bc.ca/gov/content/data/policy-standards/open-data/open-government-licence-bc",
    # Verbatim from the licence text; the dash is U+2013, not ASCII.
    "attribution": "Contains information licensed under the Open Government Licence – British Columbia.",
}

# A day needs most of its hours at BOTH stations to yield an honest 24h mean.
MIN_HOURS_PER_DAY = 18
# The smoke rule in v_smoke_days: both stations' 24-hour mean above this.
SMOKE_UGM3 = 25.0
# Stamps are hour-ending PST (UTC-8) whatever the local clock says.
PST = timezone(timedelta(hours=-8), "PST")

# Source names as the manifest records them, in order of preference for an
# unverified year. "kept" is the year's own file from the previous run.
ANNUAL = "annual"
YEAR_TO_DATE = "year_to_date"
STATION_DATA = "station_data"
AIR_QUALITY = "air_quality"
KEPT = "kept"
SOURCE_ORDER = (ANNUAL, YEAR_TO_DATE, STATION_DATA, AIR_QUALITY, KEPT)

# Spec 056 seeding. The nine annual files on disk were rebuilt byte for byte
# from fresh downloads for spec 052, so a verified year whose kept file still
# matches its manifest checksum may record the archive's modification time
# and size without downloading again, when the archive last changed the file
# before 2026-12-01. A later change is downloaded and compared like any
# revision. Once every verified year has its upstream fields, this is unused.
SEED_BEFORE = datetime(2026, 12, 1, tzinfo=timezone.utc)

KEPT_HEADER = ["obs_date", "station_name", "raw_value", "verified"]


class FetchAborted(Exception):
    """Stop the run before anything is written."""


# --------------------------------------------------------------------------
# The archive


class Remote(NamedTuple):
    modified: str  # ISO 8601, UTC
    size: int


class Archive(Protocol):
    """What the fetcher needs from the province's archive. Paths are relative
    to the AIR folder. Tests drive it from fixture files."""

    def list_names(self, path: str) -> list[str]: ...

    def stat(self, path: str) -> Remote | None:
        """Modification time and size, or None when there is no such file."""
        ...

    def fetch(self, path: str, dest_dir: Path) -> Path:
        """Download to a temporary file in dest_dir and return its path."""
        ...


def listing_names(lines: list[str]) -> list[str]:
    """Entry names from FTP LIST lines. The server answers in the MS-DOS
    style ("08-12-26  12:02PM       <DIR>          2025"); a Unix-style line
    also ends with the name. The names read here never hold spaces."""
    return [line.split()[-1] for line in lines if line.strip()]


def mdtm_to_iso(reply: str) -> str:
    """An MDTM reply ("213 20260812190215", UTC per RFC 3659) as ISO 8601."""
    match = re.fullmatch(r"213 (\d{14})(?:\.\d+)?", reply.strip())
    if not match:
        raise ValueError(f"unexpected MDTM reply {reply!r}")
    stamp = datetime.strptime(match.group(1), "%Y%m%d%H%M%S").replace(tzinfo=timezone.utc)
    return stamp.isoformat()


class FtpArchive:
    """BC ENV's public FTP server, read with an anonymous login. ftplib sends
    the user "anonymous" and the password "anonymous@", nothing else."""

    def __init__(self, host: str = FTP_HOST, root: str = FTP_ROOT, timeout: int = 300):
        self.host, self.root, self.timeout = host, root, timeout
        self._ftp: ftplib.FTP | None = None

    def _connect(self) -> ftplib.FTP:
        ftp = ftplib.FTP(self.host, timeout=self.timeout)
        ftp.login()
        return ftp

    def _session(self) -> ftplib.FTP:
        # Downloads use their own connections, so this one can sit idle for
        # minutes and be closed by the server; check it before reuse.
        if self._ftp is not None:
            try:
                self._ftp.voidcmd("NOOP")
            except (OSError, EOFError, ftplib.Error):
                self._ftp = None
        if self._ftp is None:
            self._ftp = self._connect()
        return self._ftp

    def list_names(self, path: str) -> list[str]:
        lines: list[str] = []
        self._session().retrlines(f"LIST {self.root}/{path}", lines.append)
        return listing_names(lines)

    def stat(self, path: str) -> Remote | None:
        ftp = self._session()
        full = f"{self.root}/{path}"
        try:
            ftp.voidcmd("TYPE I")
            size = ftp.size(full)
            modified = mdtm_to_iso(ftp.sendcmd(f"MDTM {full}"))
        except ftplib.error_perm as exc:
            if str(exc).startswith("550"):
                return None
            raise
        if size is None:
            raise ValueError(f"no SIZE for {full}")
        return Remote(modified, size)

    def fetch(self, path: str, dest_dir: Path) -> Path:
        handle = tempfile.NamedTemporaryFile(
            dir=dest_dir, prefix=".download-", suffix=".csv", delete=False
        )
        try:
            ftp = self._connect()
            try:
                ftp.retrbinary(f"RETR {self.root}/{path}", handle.write, blocksize=1 << 20)
            finally:
                try:
                    ftp.quit()
                except (OSError, EOFError, ftplib.Error):
                    ftp.close()
        except BaseException:
            # The temp file exists before the transfer starts; a failed
            # download must not leave .download-*.csv debris behind.
            handle.close()
            Path(handle.name).unlink(missing_ok=True)
            raise
        handle.close()
        return Path(handle.name)

    def close(self) -> None:
        if self._ftp is not None:
            try:
                self._ftp.quit()
            except (OSError, EOFError, ftplib.Error):
                self._ftp.close()
            self._ftp = None


# --------------------------------------------------------------------------
# Reading the source layouts


# A DATE_PST stamp: date, a space or T, and a zero-padded 24-hour clock.
STAMP_SHAPE = re.compile(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}")


def hour_ending_day(stamp: str) -> str:
    """The day a DATE_PST stamp's hour belongs to.

    Stamps mark the END of the hour in PST (UTC-8). "2025-06-16 00:00" closes
    the hour from 23:00 to midnight on June 15, so it belongs to June 15,
    where the annual file's own DATE and TIME columns put it ("2025-06-15",
    "24:00"). Returns "" for anything that is not a full date-and-hour stamp,
    so a row in a layout this code has not seen is dropped, not misfiled: a
    bare date or a "0:00" clock would otherwise come back un-stepped and
    quietly restore the one-hour slip.
    """
    if not STAMP_SHAPE.match(stamp):
        return ""
    try:
        day = date.fromisoformat(stamp[:10])
    except ValueError:
        return ""
    if stamp[11:13] == "00":
        day -= timedelta(days=1)
    return day.isoformat()


def clock(stamp: str) -> str:
    """A DATE_PST stamp cut to "YYYY-MM-DD HH:MM" for comparison."""
    return stamp[:16].replace("T", " ")


class Hour(NamedTuple):
    day: str
    station: str
    value: float | None  # None when the source has the hour but no reading
    stamp: str  # DATE_PST as written; "" for rows read back from a kept file


def read_hours(source: Path) -> list[Hour]:
    """Every row for the two stations, readings or not.

    Rows without a reading ("NA" or empty) are kept as value None because
    they still show which hours the source holds. The day is the DATE column
    where the layout has one (annual and STATION_DATA files, whose TIME runs
    01:00 to 24:00), otherwise hour_ending_day(DATE_PST). Either way it is
    the PST calendar day the hour falls in.
    """
    with source.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or ())
        value_column = next((c for c in ("RAW_VALUE", "PM25_RAW") if c in fields), None)
        if value_column is None or not {"DATE_PST", "STATION_NAME"} <= fields:
            raise FetchAborted(
                f"{source.name}: not a PM2.5 layout this code knows "
                "(needs DATE_PST, STATION_NAME and RAW_VALUE or PM25_RAW)"
            )
        hours: list[Hour] = []
        for row in reader:
            station = row.get("STATION_NAME")
            if station not in STATIONS:
                continue
            stamp = row.get("DATE_PST") or ""
            day = (row.get("DATE") or hour_ending_day(stamp))[:10]
            if len(day) != 10:
                continue
            raw = row.get(value_column)
            value = None
            if raw and raw != "NA":
                try:
                    value = float(raw)
                except ValueError:
                    value = None
            hours.append(Hour(day, station, value, stamp))
    return hours


def normalize(source: Path) -> list[tuple[str, str, float]]:
    """Filter to the two stations; return (obs_date, station_name, raw_value)
    for the hours that have a reading."""
    return [(h.day, h.station, h.value) for h in read_hours(source) if h.value is not None]


def read_kept(path: Path) -> list[tuple[str, str, float]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return [
            (row["obs_date"], row["station_name"], float(row["raw_value"]))
            for row in csv.DictReader(handle)
        ]


def write_filtered(rows: list[tuple[str, str, float]], dest: Path, verified: bool) -> None:
    with dest.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(KEPT_HEADER)
        for obs_date, station, value in sorted(rows):
            writer.writerow([obs_date, station, value, str(verified).lower()])


# --------------------------------------------------------------------------
# Days, smoke flags and reports


def usable_days(rows: list[tuple[str, str, float]]) -> int:
    """Days where BOTH stations report at least MIN_HOURS_PER_DAY hours."""
    hours: dict[tuple[str, str], int] = defaultdict(int)
    for obs_date, station, _ in rows:
        hours[(obs_date, station)] += 1
    days = defaultdict(int)
    for (obs_date, station), n in hours.items():
        if n >= MIN_HOURS_PER_DAY:
            days[obs_date] += 1
    return sum(1 for count in days.values() if count == len(STATIONS))


def day_flags(rows: list[tuple[str, str, float]]) -> dict[str, str]:
    """"smoke" or "clear" for each usable day, by the v_smoke_days rule."""
    values: dict[tuple[str, str], list[float]] = defaultdict(list)
    for obs_date, station, value in rows:
        values[(obs_date, station)].append(value)
    flags: dict[str, str] = {}
    for day in sorted({d for d, _ in values}):
        series = [values.get((day, station), []) for station in STATIONS]
        if all(len(v) >= MIN_HOURS_PER_DAY for v in series):
            smoke = all(sum(v) / len(v) > SMOKE_UGM3 for v in series)
            flags[day] = "smoke" if smoke else "clear"
    return flags


def report_change(
    label: str,
    before: list[tuple[str, str, float]],
    after: list[tuple[str, str, float]],
    log: Callable[[str], None],
) -> None:
    """Usable days before and after, and every day whose smoke flag moved."""
    old, new = day_flags(before), day_flags(after)
    log(f"{label}: usable days {len(old)} -> {len(new)}")
    moved = [
        day
        for day in sorted(set(old) | set(new))
        if (old.get(day) == "smoke") != (new.get(day) == "smoke")
    ]
    for day in moved:
        log(f"  {day}: {old.get(day, 'not usable')} -> {new.get(day, 'not usable')}")
    if not moved:
        log("  no day changed its smoke flag")


def year_days(year: int) -> list[str]:
    day, days = date(year, 1, 1), []
    while day.year == year:
        days.append(day.isoformat())
        day += timedelta(days=1)
    return days


def day_ranges(days: list[str]) -> list[dict[str, str]]:
    """Consecutive days collapsed to {"from", "to"} ranges."""
    ranges: list[dict[str, str]] = []
    for day in sorted(days):
        if ranges and date.fromisoformat(ranges[-1]["to"]) + timedelta(days=1) == date.fromisoformat(day):
            ranges[-1]["to"] = day
        else:
            ranges.append({"from": day, "to": day})
    return ranges


# --------------------------------------------------------------------------
# One owner per day


@dataclass
class Source:
    """One source's hours for one year."""

    name: str
    values: dict[tuple[str, str], list[float]]  # (day, station) -> readings
    spans: dict[str, tuple[str, str]]  # station -> (first day, last day)

    def covers(self, day: str, station: str) -> bool:
        span = self.spans.get(station)
        return span is not None and span[0] <= day <= span[1]

    def count(self, day: str, station: str) -> int:
        return len(self.values.get((day, station), ()))


def source_for_year(name: str, hours: list[Hour], year: int) -> Source | None:
    prefix = f"{year:04d}-"
    values: dict[tuple[str, str], list[float]] = defaultdict(list)
    spans: dict[str, tuple[str, str]] = {}
    for hour in hours:
        if not hour.day.startswith(prefix):
            continue
        first, last = spans.get(hour.station, (hour.day, hour.day))
        spans[hour.station] = (min(first, hour.day), max(last, hour.day))
        if hour.value is not None:
            values[(hour.day, hour.station)].append(hour.value)
    return Source(name, dict(values), spans) if spans else None


def assemble(
    year: int, tiers: list[Source]
) -> tuple[list[tuple[str, str, float]], dict[tuple[str, str], str]]:
    """Each day at each station comes whole from one source: the first in
    `tiers` whose span includes it, except on that source's last day, when
    it has fewer than 24 readings, where the source with the most readings
    that day wins (ties go to the earlier tier)."""
    rows: list[tuple[str, str, float]] = []
    owners: dict[tuple[str, str], str] = {}
    for day in year_days(year):
        for station in STATIONS:
            covering = [s for s in tiers if s.covers(day, station)]
            if not covering:
                continue
            owner = covering[0]
            if day == owner.spans[station][1] and owner.count(day, station) < 24:
                owner = max(covering, key=lambda s: s.count(day, station))
            owners[(day, station)] = owner.name
            rows.extend((day, station, v) for v in owner.values.get((day, station), ()))
    return rows, owners


def uncovered_days(year: int, tiers: list[Source]) -> list[str]:
    """Days on which no source's span includes the day at one station or both."""
    return [
        day
        for day in year_days(year)
        if any(not any(s.covers(day, station) for s in tiers) for station in STATIONS)
    ]


def inherited_source(day: str, runs: list[dict]) -> str:
    """The source the previous run recorded for a day the kept file now
    supplies, so a kept day keeps naming where its readings came from."""
    for run in runs:
        if run["first_day"] <= day <= run["last_day"] and run["source"] != KEPT:
            return run["source"]
    return KEPT


def source_runs(days_by_source: dict[str, set[str]]) -> list[dict[str, str]]:
    runs = [
        {"source": name, "first_day": r["from"], "last_day": r["to"]}
        for name, days in days_by_source.items()
        for r in day_ranges(sorted(days))
    ]
    order = {name: i for i, name in enumerate(SOURCE_ORDER)}
    return sorted(runs, key=lambda r: (r["first_day"], order.get(r["source"], len(order))))


def full_year_problems(hours: list[Hour], year: int) -> list[str]:
    """Why a verified file cannot be adopted; empty when it holds both
    stations from the January 1 01:00 row to the December 31 24:00 row. A
    file still being uploaded stops short, so it fails here."""
    first, last = f"{year}-01-01 01:00", f"{year + 1}-01-01 00:00"
    problems = []
    for station in STATIONS:
        stamps = {clock(h.stamp) for h in hours if h.station == station and h.day.startswith(f"{year}-")}
        if first not in stamps:
            problems.append(f"{station} has no January 1 01:00 row")
        if last not in stamps:
            problems.append(f"{station} has no December 31 24:00 row")
    return problems


def stamp_span(hours: list[Hour]) -> tuple[str | None, str | None]:
    stamps = [clock(h.stamp) for h in hours if h.stamp]
    return (min(stamps), max(stamps)) if stamps else (None, None)


# --------------------------------------------------------------------------
# The run


@dataclass
class Staged:
    """A year's new rows and record, held until every download succeeded."""

    rows: list[tuple[str, str, float]]
    verified: bool
    sources: list[dict[str, str]]
    fetched_at: str
    uncovered: list[dict[str, str]]
    upstream: Remote | None
    before: list[tuple[str, str, float]] | None
    label: str


def download_hours(archive: Archive, path: str, remote: Remote, dest_dir: Path) -> list[Hour]:
    try:
        temp = archive.fetch(path, dest_dir)
    except Exception as exc:  # noqa: BLE001 - any transfer failure stops the run
        raise FetchAborted(f"could not download {path}: {exc}") from exc
    try:
        got = temp.stat().st_size
        if got != remote.size:
            raise FetchAborted(
                f"{path}: downloaded {got} bytes where the archive listed {remote.size}; "
                "it may be mid-upload, so run again later"
            )
        return read_hours(temp)
    finally:
        temp.unlink(missing_ok=True)


def stat_or_abort(archive: Archive, path: str) -> Remote | None:
    try:
        return archive.stat(path)
    except Exception as exc:  # noqa: BLE001
        raise FetchAborted(f"could not check {path}: {exc}") from exc


def year_entry(path: Path, rows, staged_or_entry: dict) -> dict:
    """A year's manifest record, in a fixed key order."""
    entry = {
        "file": f"airquality/{path.name}",
        "verified": staged_or_entry["verified"],
        "sources": staged_or_entry["sources"],
        "first_day": min((r[0] for r in rows), default=None),
        "last_day": max((r[0] for r in rows), default=None),
        "usable_days": usable_days(rows),
        "sha256": common.sha256_file(path),
        "fetched_at": staged_or_entry["fetched_at"],
    }
    if staged_or_entry.get("upstream_modified") is not None:
        entry["upstream_modified"] = staged_or_entry["upstream_modified"]
        entry["upstream_size"] = staged_or_entry["upstream_size"]
    entry["uncovered"] = staged_or_entry["uncovered"]
    return entry


def write_year(rows, dest: Path, verified: bool) -> bool:
    """Write a year's file; True when its bytes changed."""
    temp = dest.with_name(f".{dest.name}.tmp")
    write_filtered(rows, temp, verified)
    if dest.exists() and dest.read_bytes() == temp.read_bytes():
        temp.unlink()
        return False
    os.replace(temp, dest)
    return True


def refresh(
    meta: dict,
    archive: Archive,
    out_dir: Path,
    *,
    today: date,
    now: str,
    start: int = 2017,
    force: bool = False,
    log: Callable[[str], None] = print,
    warn: Callable[[str], None] | None = None,
) -> None:
    """Bring the kept files and `meta` (reference.bc_env_airquality) up to
    date with the archive. `today` is the PST date. Raises FetchAborted, with
    nothing written, when the archive cannot be read."""
    if warn is None:
        def warn(message: str) -> None:
            print(f"WARNING: {message}", file=sys.stderr)

    years: dict = meta.setdefault("years", {})
    if "ytd" in years:
        raise FetchAborted("the manifest still has the 'ytd' entry; run with --migrate-only first")

    # 1. Which years are verified, read from the archive. Nothing is written
    #    until every listing, check and download below has succeeded.
    try:
        names = archive.list_names(ANNUAL_DIR)
    except Exception as exc:  # noqa: BLE001
        raise FetchAborted(f"could not list {ANNUAL_DIR}/: {exc}") from exc
    listed = sorted(int(n) for n in names if re.fullmatch(r"\d{4}", n))
    if not listed:
        raise FetchAborted(f"the {ANNUAL_DIR}/ listing holds no year folders")
    recorded = {int(k) for k, e in years.items() if e.get("verified")}
    candidates = [y for y in listed if y >= start]
    remotes = {y: stat_or_abort(archive, ANNUAL_PATH.format(year=y)) for y in candidates}

    verified = set(recorded)
    staged: dict[int, Staged] = {}
    seeded: dict[int, Remote] = {}
    for year in sorted(recorded - set(listed)):
        warn(
            f"{year} is verified here but {ANNUAL_DIR}/ does not list it now; keeping "
            f"pm25-{year}.csv (a verified year is never demoted)"
        )
    for year in candidates:
        remote = remotes[year]
        prev = years.get(str(year), {})
        path = out_dir / f"pm25-{year}.csv"
        kept_ok = path.exists() and prev.get("sha256") == common.sha256_file(path)
        if remote is None:
            if prev.get("verified"):
                warn(
                    f"{year} is verified here but {ANNUAL_DIR}/{year}/ has no PM25.csv now; "
                    f"keeping pm25-{year}.csv (a verified year is never demoted)"
                )
            else:
                log(f"{year}: {ANNUAL_DIR}/{year}/ has no PM25.csv, so {year} is not verified")
            continue
        if prev.get("verified"):
            upstream = (prev.get("upstream_modified"), prev.get("upstream_size"))
            if not force and kept_ok and upstream == (remote.modified, remote.size):
                log(f"{year}: verified, unchanged upstream")
                continue
            if (
                not force
                and kept_ok
                and upstream == (None, None)
                and datetime.fromisoformat(remote.modified) < SEED_BEFORE
            ):
                log(
                    f"{year}: verified; recorded the archive's {remote.modified}, "
                    f"{remote.size} bytes without downloading (kept file matches its checksum)"
                )
                seeded[year] = remote
                continue
            if force:
                reason = "--force"
            elif not kept_ok:
                reason = "the kept file is missing or does not match its checksum"
            elif upstream == (None, None):
                reason = f"no upstream record yet and the archive changed it on {remote.modified}"
            else:
                reason = (
                    f"the archive's copy changed ({upstream[0]}, {upstream[1]} bytes -> "
                    f"{remote.modified}, {remote.size} bytes)"
                )
            log(f"{year}: downloading the verified file again: {reason}")
            label = f"{year} verified file revised"
        else:
            log(f"{year}: the archive has a verified file ({remote.modified}, {remote.size} bytes)")
            label = f"{year} verified file adopted"
        hours = download_hours(archive, ANNUAL_PATH.format(year=year), remote, out_dir)
        problems = full_year_problems(hours, year)
        if problems:
            if prev.get("verified"):
                warn(
                    f"{year}: the archive's verified file fails the coverage check "
                    f"({'; '.join(problems)}); keeping pm25-{year}.csv and its record"
                )
            else:
                warn(
                    f"{year}: not adopted, the archive's verified file fails the coverage check "
                    f"({'; '.join(problems)}); {year} stays unverified"
                )
            continue
        prefix = f"{year}-"
        rows = [(h.day, h.station, h.value) for h in hours if h.value is not None and h.day.startswith(prefix)]
        stray = sum(1 for h in hours if not h.day.startswith(prefix))
        if stray:
            log(f"{year}: left out {stray} rows of other years from the verified file")
        before = read_kept(path) if path.exists() else None
        staged[year] = Staged(
            rows=rows,
            verified=True,
            sources=[{"source": ANNUAL, "first_day": f"{year}-01-01", "last_day": f"{year}-12-31"}],
            fetched_at=now,
            uncovered=[],
            upstream=remote,
            before=before,
            label=label,
        )
        verified.add(year)
    verified_through = max(verified) if verified else None

    # 2. The unverified sources. All three are read on every run, so the
    #    manifest shows what each held and when (spec 056: how long the
    #    STATION_DATA files keep a year is still being learned).
    ytd_remote = stat_or_abort(archive, YTD_PATH)
    if ytd_remote is None:
        raise FetchAborted(f"the archive has no {YTD_PATH}")
    ytd_hours = download_hours(archive, YTD_PATH, ytd_remote, out_dir)
    if not ytd_hours:
        raise FetchAborted(f"{YTD_PATH} has no rows for {', '.join(STATIONS)}")
    ytd_first, ytd_last = stamp_span(ytd_hours)
    ytd_first_day = min(h.day for h in ytd_hours)

    station_hours: list[Hour] = []
    station_record: dict[str, dict] = {}
    for station in STATIONS:
        ems_id = EMS_IDS[station]
        path = STATION_DATA_PATH.format(ems_id=ems_id)
        remote = stat_or_abort(archive, path)
        if remote is None:
            warn(f"the archive has no {path}")
            station_record[ems_id] = {"station": station, "missing": True}
            continue
        hours = [h for h in download_hours(archive, path, remote, out_dir) if h.station == station]
        first, last = stamp_span(hours)
        station_record[ems_id] = {
            "station": station,
            "upstream_modified": remote.modified,
            "upstream_size": remote.size,
            "first_stamp": first,
            "last_stamp": last,
        }
        station_hours += hours

    aq_remote = stat_or_abort(archive, AIR_QUALITY_PATH)
    aq_hours: list[Hour] = []
    if aq_remote is None:
        warn(f"the archive has no {AIR_QUALITY_PATH}")
        aq_record: dict = {"missing": True}
    else:
        aq_hours = download_hours(archive, AIR_QUALITY_PATH, aq_remote, out_dir)
        first, last = stamp_span(aq_hours)
        aq_record = {
            "upstream_modified": aq_remote.modified,
            "upstream_size": aq_remote.size,
            "first_stamp": first,
            "last_stamp": last,
            "fetched_at": now,
        }

    # Year-to-date rows in a verified year belong to its annual file. That
    # includes a row stamped January 1 00:00, whose hour is December 31's.
    for year in sorted({int(h.day[:4]) for h in ytd_hours} & verified):
        in_year = [h for h in ytd_hours if h.day.startswith(f"{year}-")]
        midnight = sum(1 for h in in_year if clock(h.stamp) == f"{year + 1}-01-01 00:00")
        log(
            f"year-to-date: ignored {len(in_year)} rows in verified year {year} "
            f"({midnight} of them stamped {year + 1}-01-01 00:00)"
        )

    # 3. Each unverified year, one owner per day and station.
    from_sources = {int(h.day[:4]) for h in ytd_hours + station_hours + aq_hours}
    kept_unverified = {int(k) for k, e in years.items() if not e.get("verified")}
    floor = verified_through + 1 if verified_through is not None else start
    unverified = sorted(
        y
        for y in from_sources | kept_unverified | set(range(floor, today.year + 1))
        if start <= y <= today.year and y not in verified
    )
    for year in unverified:
        prev = years.get(str(year), {})
        path = out_dir / f"pm25-{year}.csv"
        kept_rows: list[tuple[str, str, float]] | None = None
        if prev and path.exists():
            if prev.get("sha256") == common.sha256_file(path):
                kept_rows = read_kept(path)
            else:
                warn(f"pm25-{year}.csv does not match its manifest checksum; not using it")
        elif prev:
            warn(f"pm25-{year}.csv is in the manifest but not on disk")
        kept = source_for_year(KEPT, [Hour(d, s, v, "") for d, s, v in kept_rows or []], year)
        ytd = source_for_year(YEAR_TO_DATE, ytd_hours, year)
        station_src = source_for_year(STATION_DATA, station_hours, year)
        aq = source_for_year(AIR_QUALITY, aq_hours, year)
        kept_last = max(d for d, _, _ in kept_rows) if kept_rows else None
        dropped = kept is not None and ytd_first_day > kept_last
        if dropped:
            warn(
                f"{year} HAS DROPPED OUT OF THE YEAR-TO-DATE FILE before its verified file "
                f"exists: the year-to-date file starts {ytd_first_day} and pm25-{year}.csv ends "
                f"{kept_last}. Keeping the kept rows; later days come from STATION_DATA or the "
                "30-day file only where they still hold them."
            )
            tiers = [s for s in (kept, station_src, aq) if s]
        else:
            tiers = [s for s in (ytd, station_src, aq, kept) if s]
        finished = year < today.year
        if not tiers and not finished:
            continue
        rows, owners = assemble(year, tiers)
        gaps = day_ranges(uncovered_days(year, tiers)) if finished else []
        if gaps:
            spans = ", ".join(g["from"] if g["from"] == g["to"] else f"{g['from']} to {g['to']}" for g in gaps)
            warn(f"{year}: no source holds {spans}; recorded as uncovered")
        days_by_source: dict[str, set[str]] = defaultdict(set)
        for (day, _), name in owners.items():
            if name == KEPT:
                name = inherited_source(day, prev.get("sources", []))
            days_by_source[name].add(day)
        fresh = any(name != KEPT for name in owners.values())
        staged[year] = Staged(
            rows=rows,
            verified=False,
            sources=source_runs(days_by_source),
            fetched_at=now if fresh or not prev else prev.get("fetched_at", now),
            uncovered=gaps,
            upstream=None,
            before=kept_rows,
            label=str(year),
        )

    # 4. Everything is in hand: write the files, then the record.
    entries: dict[int, dict] = {int(k): v for k, v in years.items()}
    for year in sorted(staged):
        item = staged[year]
        path = out_dir / f"pm25-{year}.csv"
        changed = write_year(item.rows, path, item.verified)
        record = {
            "verified": item.verified,
            "sources": item.sources,
            "fetched_at": item.fetched_at,
            "uncovered": item.uncovered,
            "upstream_modified": item.upstream.modified if item.upstream else None,
            "upstream_size": item.upstream.size if item.upstream else None,
        }
        entries[year] = year_entry(path, item.rows, record)
        runs = ", ".join(f"{r['source']} {r['first_day']}..{r['last_day']}" for r in item.sources)
        log(f"{year}: {'rewritten' if changed else 'unchanged'} ({runs})")
        if changed or item.verified:
            report_change(item.label, item.before or [], item.rows, log)
    for year in sorted(verified - set(staged)):
        # Unchanged or seeded verified years: refresh the derived fields from
        # the kept file, which this run has not touched.
        prev = entries[year]
        path = out_dir / f"pm25-{year}.csv"
        if not path.exists():
            continue
        rows = read_kept(path)
        remote = seeded.get(year)
        record = {
            "verified": True,
            "sources": [{"source": ANNUAL, "first_day": f"{year}-01-01", "last_day": f"{year}-12-31"}],
            "fetched_at": prev.get("fetched_at"),
            "uncovered": [],
            "upstream_modified": remote.modified if remote else prev.get("upstream_modified"),
            "upstream_size": remote.size if remote else prev.get("upstream_size"),
        }
        entries[year] = year_entry(path, rows, record)
        if entries[year]["usable_days"] != prev.get("usable_days"):
            warn(f"{year}: usable days recorded as {prev.get('usable_days')}, the file holds {entries[year]['usable_days']}")

    for key in ("verified_through", "year_to_date", "station_data", "air_quality", "years"):
        meta.pop(key, None)
    meta["verified_through"] = verified_through
    meta["year_to_date"] = {
        "upstream_modified": ytd_remote.modified,
        "upstream_size": ytd_remote.size,
        "first_stamp": ytd_first,
        "last_stamp": ytd_last,
        "fetched_at": now,
    }
    meta["station_data"] = {"fetched_at": now, "files": station_record}
    meta["air_quality"] = aq_record
    meta["years"] = {str(y): entries[y] for y in sorted(entries)}


# --------------------------------------------------------------------------
# The one-time spec 056 migration


def migrate_ytd(meta: dict, out_dir: Path, log: Callable[[str], None] = print) -> bool:
    """Turn the pre-056 'ytd' entry into one file per year. Offline.

    Before spec 056 the unverified readings lived in pm25-ytd.csv. Its rows
    move to pm25-{year}.csv for the year of their day; rows in a year that is
    already verified are dropped (its annual file owns them). A single year
    is a rename, so the bytes and checksum do not change.
    """
    years = meta.get("years", {})
    entry = years.get("ytd")
    if entry is None:
        return False
    source = out_dir / Path(entry["file"]).name
    if not source.exists() or common.sha256_file(source) != entry["sha256"]:
        raise FetchAborted(f"{source.name} is missing or does not match its checksum; cannot migrate")
    rows = read_kept(source)
    by_year: dict[int, list[tuple[str, str, float]]] = defaultdict(list)
    for row in rows:
        by_year[int(row[0][:4])].append(row)
    keep: dict[int, list] = {}
    for year, year_rows in sorted(by_year.items()):
        other = years.get(str(year))
        if other and other.get("verified"):
            log(f"migrate: dropped {len(year_rows)} rows of verified year {year} from {source.name}")
        elif other:
            raise FetchAborted(f"migrate: {year} has its own entry already; {source.name} would overlap it")
        else:
            keep[year] = year_rows
    if len(keep) == 1 and len(rows) == sum(len(r) for r in keep.values()):
        (year,) = keep
        os.replace(source, out_dir / f"pm25-{year}.csv")
    else:
        for year, year_rows in keep.items():
            write_filtered(year_rows, out_dir / f"pm25-{year}.csv", verified=False)
        source.unlink()
    del years["ytd"]
    for year, year_rows in keep.items():
        path = out_dir / f"pm25-{year}.csv"
        first, last = min(r[0] for r in year_rows), max(r[0] for r in year_rows)
        years[str(year)] = year_entry(
            path,
            year_rows,
            {
                "verified": False,
                "sources": [{"source": YEAR_TO_DATE, "first_day": first, "last_day": last}],
                "fetched_at": entry["fetched_at"],
                "uncovered": [],
            },
        )
        log(f"migrate: {source.name} -> {path.name} ({len(year_rows)} rows, sha256 {years[str(year)]['sha256'][:12]})")
    meta["years"] = dict(sorted(years.items()))
    return True


def main(argv: list[str] | None = None, archive: Archive | None = None, today: date | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--start", type=int, default=2017)
    parser.add_argument(
        "--force", action="store_true", help="download every verified year again and report any change"
    )
    parser.add_argument(
        "--migrate-only",
        action="store_true",
        help="only split the pre-056 pm25-ytd.csv into one file per year (no network)",
    )
    args = parser.parse_args(argv)

    out_dir = AIRQUALITY_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest = common.load_manifest()
    meta = manifest.setdefault("reference", {}).setdefault("bc_env_airquality", {})
    # Descriptive fields refresh on every run so a constant edited here (the
    # licence block, a station rename) reaches the manifest without --force.
    meta.update(
        {
            "source": SOURCE_URL,
            "licence": LICENCE,
            "primary_station": PRIMARY_STATION,
            "corroborating_station": CORROBORATING_STATION,
        }
    )
    meta.setdefault("years", {})
    try:
        if migrate_ytd(meta, out_dir):
            common.save_manifest(manifest)
    except FetchAborted as exc:
        print(f"ABORTED, nothing changed: {exc}", file=sys.stderr)
        return 1
    if args.migrate_only:
        return 0

    stamp = datetime.now(timezone.utc)
    archive = archive if archive is not None else FtpArchive()
    try:
        refresh(
            meta,
            archive,
            out_dir,
            today=today or stamp.astimezone(PST).date(),
            now=stamp.isoformat(timespec="seconds"),
            start=args.start,
            force=args.force,
        )
    except FetchAborted as exc:
        print(f"ABORTED, nothing changed: {exc}", file=sys.stderr)
        return 1
    finally:
        close = getattr(archive, "close", None)
        if close:
            close()
    common.save_manifest(manifest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
