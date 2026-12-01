"""The committed record of where every Mobi station was last listed (spec 054).

Mobi's GBFS station_information feed lists only the stations Mobi runs today,
and download.py keeps only the latest copy, overwritten on every full run.
Mobi drops seasonal stations from the feed in winter, so a station with a
summer of trips used to lose its location, and its place on the map, on the
next run. pipeline/mappings/station_locations.csv remembers it: one row per
station any copy of the feed this project has seen has listed, holding the
latest location Mobi gave. Rows are never deleted; git holds the history.

The ETL reads this record and never the raw feed. Only this module and
download.py read data-raw/gbfs/station_information.json, which
check_freshness.py enforces with raw_feed_readers().

Columns: station_id, feed_name, lat, lon, capacity, is_valet, is_virtual,
first_listed, last_listed, missing_since, source. Timestamps are UTC and come
from the feed's own last_updated. first_listed is the earliest copy known to
list the station, not the day Mobi opened it. missing_since is the first copy
that did not list it, empty while it is listed. source is "gbfs" for a row the
current feed or a merge wrote, or where the location came from for a row
added by hand (spec 054 recovered three from git: "git:<sha>").

The feed is published under the Open Database License 1.0 and this record is
derived from it.

Usage:
  python pipeline/station_locations.py           # merge the on-disk feed into the record
  python pipeline/station_locations.py --check   # exit 1 if a merge would change the record
"""

from __future__ import annotations

import argparse
import ast
import csv
import io
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path

import common

RECORD = common.PIPELINE_DIR / "mappings" / "station_locations.csv"
FEED_KEY = "gbfs_station_information"
FEED_URL = common.REFERENCE_SOURCES[FEED_KEY]["url"]
RAW_FEED = (
    common.DATA_RAW
    / common.REFERENCE_SOURCES[FEED_KEY]["dir"]
    / common.REFERENCE_SOURCES[FEED_KEY]["filename"]
)

COLUMNS = [
    "station_id", "feed_name", "lat", "lon", "capacity", "is_valet", "is_virtual",
    "first_listed", "last_listed", "missing_since", "source",
]
# A copy listing fewer than this share of the stations listed now is treated
# as truncated, not as Mobi closing a fifth of its network overnight. The
# winter list has been within one station of the summer one (262 vs 261).
MIN_SHARE = 0.8
# Moves smaller than this are GPS-level edits; larger ones are printed.
MOVE_REPORT_M = 50


class RefusedFeed(ValueError):
    """A copy of the feed that must not touch the record."""


def utc_stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_stamp(stamp: str) -> datetime:
    return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def feed_stamp(feed: dict) -> str:
    if not isinstance(feed, dict):
        raise RefusedFeed(f"feed is a {type(feed).__name__}, not a GBFS document")
    updated = feed.get("last_updated")
    if isinstance(updated, bool) or not isinstance(updated, int) or updated <= 0:
        raise RefusedFeed(f"feed has no usable last_updated ({updated!r})")
    return utc_stamp(datetime.fromtimestamp(updated, tz=timezone.utc))


def feed_stations(feed: dict) -> list[dict]:
    """The feed's station list, validated: every row needs an ID and numeric
    coordinates, and no ID may appear twice."""
    data = feed.get("data")
    stations = data.get("stations") if isinstance(data, dict) else None
    if not isinstance(stations, list) or not stations:
        raise RefusedFeed("feed lists no stations")
    seen: set[str] = set()
    for s in stations:
        if not isinstance(s, dict):
            raise RefusedFeed(f"feed row is not an object: {s!r}")
        sid = s.get("station_id")
        if not isinstance(sid, str) or not sid.strip():
            raise RefusedFeed(f"feed row without a station_id: {s!r}")
        for key in ("lat", "lon"):
            if isinstance(s.get(key), bool) or not isinstance(s.get(key), (int, float)):
                raise RefusedFeed(f"station {sid} has no numeric {key}")
        if sid in seen:
            raise RefusedFeed(f"station {sid} is listed twice")
        seen.add(sid)
    return stations


def _number(value) -> str:
    # json.dumps writes a float as its shortest round-trip form, so the record
    # holds exactly the value the feed gave.
    return json.dumps(value)


def _flag(value) -> str:
    return "" if value is None else ("true" if value else "false")


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(a))


def merge(rows: list[dict], feed: dict, *, min_share: float = MIN_SHARE) -> tuple[list[dict], dict]:
    """Merge one copy of the feed into the record. Pure: returns the new rows,
    sorted by station_id, and what changed; the inputs are not modified.

    A listed station is upserted (name, coordinates, capacity, flags,
    last_listed; missing_since cleared; first_listed kept). A station the copy
    does not list keeps its row and gets missing_since if it has none.
    Refuses an empty copy, one listing fewer than min_share of the stations
    listed now, and one older than the newest last_listed."""
    stamp = feed_stamp(feed)
    stations = feed_stations(feed)
    current = {r["station_id"]: dict(r) for r in rows}

    newest = max((r["last_listed"] for r in rows if r["last_listed"]), default="")
    if newest and parse_stamp(stamp) < parse_stamp(newest):
        raise RefusedFeed(
            f"feed last_updated {stamp} is older than the newest copy in the record ({newest})"
        )
    listed_now = sum(1 for r in rows if not r["missing_since"])
    if listed_now and len(stations) < min_share * listed_now:
        raise RefusedFeed(
            f"feed lists {len(stations)} stations, under {min_share:.0%} of the "
            f"{listed_now} listed now; treating it as truncated"
        )

    changes: dict[str, list] = {
        "added": [], "returned": [], "moved": [], "capacity": [], "dropped": [],
    }
    listed_ids = set()
    for s in stations:
        sid = s["station_id"]
        listed_ids.add(sid)
        old = current.get(sid)
        new = {
            "station_id": sid,
            "feed_name": s.get("name") or "",
            "lat": _number(s["lat"]),
            "lon": _number(s["lon"]),
            "capacity": "" if s.get("capacity") is None else _number(s["capacity"]),
            "is_valet": _flag(s.get("is_valet_station")),
            "is_virtual": _flag(s.get("is_virtual_station")),
            "first_listed": (old or {}).get("first_listed") or stamp,
            "last_listed": stamp,
            "missing_since": "",
            "source": "gbfs",
        }
        if old is None:
            changes["added"].append(sid)
        else:
            if old["missing_since"]:
                changes["returned"].append(sid)
            moved = haversine_m(float(old["lat"]), float(old["lon"]),
                                float(new["lat"]), float(new["lon"]))
            if moved > MOVE_REPORT_M:
                changes["moved"].append((sid, round(moved)))
            if old["capacity"] != new["capacity"]:
                changes["capacity"].append((sid, old["capacity"], new["capacity"]))
        current[sid] = new
    for sid, row in current.items():
        if sid not in listed_ids and not row["missing_since"]:
            row["missing_since"] = stamp
            changes["dropped"].append(sid)
    return [current[sid] for sid in sorted(current)], changes


def describe(changes: dict) -> list[str]:
    """One line per change, for the person reviewing the record's diff."""
    lines = [
        f"station list: {len(changes[key])} {label} {sorted(changes[key])}"
        for key, label in (
            ("added", "new to the record"),
            ("returned", "back on the list"),
            ("dropped", "dropped off the list"),
        )
    ]
    for sid, metres in changes["moved"]:
        lines.append(f"station list: {sid} moved {metres} m")
    for sid, old, new in changes["capacity"]:
        lines.append(f"station list: {sid} capacity {old or '?'} -> {new or '?'}")
    return lines


def read(path: Path | None = None) -> list[dict]:
    path = RECORD if path is None else path
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != COLUMNS:
            raise SystemExit(f"{path}: columns {reader.fieldnames} are not {COLUMNS}")
        return [dict(row) for row in reader]


def render(rows: list[dict]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    for row in sorted(rows, key=lambda r: r["station_id"]):
        writer.writerow({k: row[k] for k in COLUMNS})
    return out.getvalue()


def write(rows: list[dict], path: Path | None = None) -> None:
    (RECORD if path is None else path).write_text(render(rows), encoding="utf-8")


def load_raw_feed(path: Path | None = None, manifest: dict | None = None) -> dict:
    """The on-disk copy of the feed, refused unless it is the file the
    manifest's reference entry describes."""
    path = RAW_FEED if path is None else path
    manifest = common.load_manifest() if manifest is None else manifest
    entry = manifest.get("reference", {}).get(FEED_KEY)
    if not entry:
        raise RefusedFeed(f"manifest has no reference.{FEED_KEY}; run pipeline/download.py")
    if not path.exists():
        raise RefusedFeed(f"missing {path}; run pipeline/download.py")
    if common.sha256_file(path) != entry["sha256"]:
        raise RefusedFeed(
            f"{path.name} does not match reference.{FEED_KEY}.sha256 in the manifest"
        )
    return json.loads(path.read_text(encoding="utf-8"))


def raw_feed_readers(pipeline_dir: Path = common.PIPELINE_DIR) -> list[str]:
    """Pipeline scripts and SQL, other than this module, download.py and
    common.py (which names the source), that point at the raw feed. The ETL
    must read the record instead, so the warehouse depends only on committed
    inputs for station locations."""
    allowed = {"station_locations.py", "download.py", "common.py"}
    filename = common.REFERENCE_SOURCES[FEED_KEY]["filename"]
    folder = common.REFERENCE_SOURCES[FEED_KEY]["dir"]
    found = []
    for sql in sorted((pipeline_dir / "sql").glob("*.sql")):
        text = sql.read_text(encoding="utf-8")
        if filename in text or f"/{folder}/" in text:
            found.append(f"sql/{sql.name}")
    for script in sorted(pipeline_dir.glob("*.py")):
        if script.name in allowed:
            continue
        tree = ast.parse(script.read_text(encoding="utf-8"))
        docstrings = {
            id(node.value) for node in ast.walk(tree)
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
        }
        strings = {
            n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings
        }
        idents = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {
            n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)
        }
        if (
            "GBFS_DIR" in idents
            or "RAW_FEED" in idents
            or FEED_KEY in strings
            or any(filename in s for s in strings)
        ):
            found.append(script.name)
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="exit 1 if a merge would change the record")
    parser.add_argument(
        "--min-share", type=float, default=MIN_SHARE,
        help="accept a copy listing at least this share of the stations listed now",
    )
    args = parser.parse_args()
    try:
        merged, changes = merge(read(), load_raw_feed(), min_share=args.min_share)
    except RefusedFeed as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    for line in describe(changes):
        print(line)
    if render(merged) == (RECORD.read_text(encoding="utf-8") if RECORD.exists() else ""):
        print(f"{RECORD.name}: unchanged ({len(merged)} stations)")
        return 0
    if args.check:
        print(f"{RECORD.name}: a merge of the on-disk feed would change it", file=sys.stderr)
        return 1
    write(merged)
    print(f"{RECORD.name}: wrote {len(merged)} stations")
    return 0


if __name__ == "__main__":
    sys.exit(main())
