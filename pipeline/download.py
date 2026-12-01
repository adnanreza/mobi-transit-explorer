"""Download every dataset in the manifest into data-raw/.

Idempotent: files whose checksum matches the manifest are skipped. Trip files
come from Google Drive; the two Sheets-hosted months are fetched through the
Sheets CSV export when Drive returns an HTML document instead of data.

Usage: python pipeline/download.py [--force] [--only PERIOD] [--skip-reference]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

import common
import station_locations

HEAD_BYTES = 8192
ATTEMPTS = 3
CHUNK = 1 << 20


def needs_download(entry: dict, force: bool) -> bool:
    """A trip file is current when its recorded checksum matches the file on disk."""
    if force:
        return True
    fmt, sha = entry.get("format"), entry.get("sha256")
    if not fmt or not sha:
        return True
    path = common.trip_file_path(entry["period"], fmt)
    return not (path.exists() and common.sha256_file(path) == sha)


def fetch_to_file(url: str, dest: Path) -> str:
    """Stream url to dest; return the detected format of the content."""
    with requests.get(
        url, stream=True, timeout=300, headers={"User-Agent": "mobi-transit-explorer-pipeline"}
    ) as response:
        response.raise_for_status()
        head = b""
        with dest.open("wb") as out:
            for chunk in response.iter_content(CHUNK):
                if len(head) < HEAD_BYTES:
                    head += chunk[: HEAD_BYTES - len(head)]
                out.write(chunk)
    return common.detect_format(head)


def download_trip(period: str, entry: dict) -> dict:
    """Download one trip file. Native Google Sheets months (e.g. Oct 2022)
    make Drive's download endpoint fail outright, so the Sheets CSV export is
    always the second URL tried. Returns the updated manifest entry; raises
    when no URL yields usable content."""
    tmp = common.TRIPS_DIR / f".{period}.tmp"
    urls = (
        common.drive_download_url(entry["drive_id"]),
        common.sheets_export_url(entry["drive_id"]),
    )
    last_error = "no url attempted"
    for url in urls:
        for attempt in range(1, ATTEMPTS + 1):
            try:
                fmt = fetch_to_file(url, tmp)
            except requests.RequestException as exc:
                last_error = str(exc)
                time.sleep(2**attempt)
                continue
            if fmt in ("csv", "xlsx"):
                sha = common.sha256_file(tmp)
                expected = entry.get("sha256")
                if expected and sha != expected and not entry.get("accept_changes"):
                    tmp.unlink(missing_ok=True)
                    raise RuntimeError(
                        f"{period}: source content changed (checksum {sha[:12]} != "
                        f"manifest {expected[:12]}); the manifest is the reproducibility "
                        "contract — rerun with --accept-changes to accept the new content"
                    )
                final = common.trip_file_path(period, fmt)
                tmp.replace(final)
                return {
                    **entry,
                    "format": fmt,
                    "sha256": sha,
                    "bytes": final.stat().st_size,
                    "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                }
            last_error = f"unusable content (detected {fmt})"
            break  # wrong content will not improve on retry; try the next url
    tmp.unlink(missing_ok=True)
    raise RuntimeError(f"{period}: {last_error}")


def download_reference(manifest: dict, *, min_share: float = station_locations.MIN_SHARE) -> list[str]:
    """Snapshot GBFS and CoV reference datasets; returns failure messages.

    Each file lands in a temporary path first and replaces the old copy only
    once it has passed its checks, so a dropped connection or an error page
    leaves the previous copy, its manifest entry and the station record as
    they were. A new GBFS copy is merged into
    pipeline/mappings/station_locations.csv right here, so `--only` and
    `--skip-reference` leave the feed and the record alone together.

    The GBFS copy, the record and the manifest must move together: the
    freshness check and station_locations.py refuse a raw feed whose checksum
    is not the manifest's. So the record is written before the new copy
    replaces the old one (a failed write leaves both old), and the manifest is
    saved as soon as the GBFS step succeeds, not at the end of the run (an
    interrupt during a later fetch would otherwise leave the feed and record
    new and the manifest old)."""
    failures = []
    for key, source in common.REFERENCE_SOURCES.items():
        dest = common.DATA_RAW / source["dir"] / source["filename"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.parent / f".{dest.name}.tmp"
        try:
            fmt = fetch_to_file(source["url"], tmp)
            if fmt == "html":
                raise RuntimeError("got an HTML page, not data")
            merged = None
            if key == station_locations.FEED_KEY:
                feed = json.loads(tmp.read_text(encoding="utf-8"))
                merged, changes = station_locations.merge(
                    station_locations.read(), feed, min_share=min_share
                )
                station_locations.write(merged)
            tmp.replace(dest)
            manifest["reference"][key] = {
                "url": source["url"],
                "file": f"{source['dir']}/{source['filename']}",
                "sha256": common.sha256_file(dest),
                "bytes": dest.stat().st_size,
                "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            print(f"reference {key}: {dest.stat().st_size:,} bytes")
            if merged is not None:
                common.save_manifest(manifest)
                for line in station_locations.describe(changes):
                    print(line)
        except (requests.RequestException, RuntimeError, ValueError, OSError) as exc:
            # ValueError covers a copy that is not JSON and a refused merge
            # (station_locations.RefusedFeed); OSError a record that could not
            # be written, which leaves the old record and the old feed.
            failures.append(f"reference {key}: {exc}")
        finally:
            tmp.unlink(missing_ok=True)
    return failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--only", help="download a single period, e.g. 2019-07")
    parser.add_argument("--skip-reference", action="store_true")
    parser.add_argument(
        "--accept-changes",
        action="store_true",
        help="accept source content whose checksum differs from the manifest",
    )
    parser.add_argument(
        "--accept-shrink",
        action="store_true",
        help="merge a GBFS copy that lists under 80%% of the stations listed now "
        "(refused by default as a truncated download)",
    )
    args = parser.parse_args()

    manifest = common.load_manifest()
    if not manifest["trips"]:
        print("manifest has no trip entries; run scrape_manifest.py first", file=sys.stderr)
        return 1
    common.TRIPS_DIR.mkdir(parents=True, exist_ok=True)

    failures: list[str] = []
    skipped = fetched = 0
    for period, entry in sorted(manifest["trips"].items()):
        if args.only and period != args.only:
            continue
        entry = {**entry, "period": period, "accept_changes": args.accept_changes}
        if not needs_download(entry, args.force):
            skipped += 1
            continue
        try:
            updated = download_trip(period, entry)
            updated.pop("period", None)
            updated.pop("accept_changes", None)
            manifest["trips"][period] = updated
            fetched += 1
            print(f"{period}: {updated['format']} {updated['bytes']:,} bytes")
        except RuntimeError as exc:
            failures.append(str(exc))
            print(f"FAILED {exc}", file=sys.stderr)
        time.sleep(0.5)

    if not args.only and not args.skip_reference:
        failures += download_reference(
            manifest, min_share=0.0 if args.accept_shrink else station_locations.MIN_SHARE
        )

    common.save_manifest(manifest)
    print(f"done: {fetched} fetched, {skipped} up to date, {len(failures)} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
