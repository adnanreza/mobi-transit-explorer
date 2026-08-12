"""Fetch and ingest the spec 048 equity-analysis inputs.

Five sources, each recorded in the manifest with source and (where subset)
derived checksums, following the icbc_crashes pattern:

  - StatCan 2021 DA cartographic boundary file (lda_000b21a_e.zip). The
    cartographic variant is shoreline-clipped, which areal weighting needs;
    the digital variant extends into coastal water. Subset on ingest to
    CD 5915 (Metro Vancouver) via the DAUID prefix — the shapefile carries
    no CSD attribute — and written as JSON in native EPSG:3347.
  - StatCan 2021 Census Profile, DA level, BC file (98-401-X2021006). 3.6 GB
    CSV; the Geo_starting_row index seeks straight to the CD 5915 DA blocks
    and the CSD 5915022 baseline block. Only the characteristics spec 048
    uses are kept, written WIDE (one row per geography) to a tracked extract
    under docs/data/ so every downstream number is re-derivable without the
    3.6 GB download.
  - StatCan 2021 Geographic Attribute File (92-151-X): the DA -> CSD map the
    boundary file cannot provide (needed for the CoV baseline DA set and the
    reconstruction test).
  - TransLink TSPR station boardings CSV. TransLink rejects curl/urllib TLS
    fingerprints regardless of User-Agent; this fetch must use requests with
    a browser UA.
  - BC Reg 265/2023 (Vancouver Transit-Oriented Areas Regulation) from BC
    Laws: the Schedule's statutory station coordinates are the catchment
    centre points.

Adapted from Statistics Canada, Census Profile, 2021 Census of Population
(98-401-X2021006) and 2021 Census geography products. This does not
constitute an endorsement by Statistics Canada of this product.
Contains information licensed under the Open Government Licence – TransLink.

Usage: python pipeline/census_fetch.py [--force]
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import requests

import common

CENSUS_DIR = common.DATA_RAW / "census"
TRANSLINK_DIR = common.DATA_RAW / "translink"
EXTRACT_PATH = common.REPO_ROOT / "docs" / "data" / "census-extract-5915.csv"

BOUNDARY_URL = (
    "https://www12.statcan.gc.ca/census-recensement/2021/geo/sip-pis/"
    "boundary-limites/files-fichiers/lda_000b21a_e.zip"
)
PROFILE_URL = (
    "https://www12.statcan.gc.ca/census-recensement/2021/dp-pd/prof/details/"
    "download-telecharger/comp/GetFile.cfm?Lang=E&FILETYPE=CSV&GEONO=006_BC_CB"
)
GAF_URL = (
    "https://www12.statcan.gc.ca/census-recensement/2021/geo/aip-pia/"
    "attribute-attribs/files-fichiers/2021_92-151_X.zip"
)
TSPR_URL = (
    "https://www.translink.ca/-/media/translink/documents/plans-and-projects/"
    "managing-the-transit-network/tspr/csv-data/2025/tspr2025_skytrain_yearstation.csv"
)
BCREG_URL = "https://www.bclaws.gov.bc.ca/civix/document/id/complete/statreg/265_2023"

BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

STATCAN_LICENCE = {
    "name": "Statistics Canada Open Licence",
    "url": "https://www.statcan.gc.ca/en/reference/licence",
    "attribution": (
        "Adapted from Statistics Canada, Census Profile, 2021 Census of "
        "Population (98-401-X2021006) and 2021 Census geography products. "
        "This does not constitute an endorsement by Statistics Canada of "
        "this product."
    ),
}
TRANSLINK_LICENCE = {
    "name": "Open Government Licence – TransLink",
    "url": "https://www.translink.ca/open-government-licence-translink",
    # The dash is U+2013, matching the licence's own name.
    "attribution": "Contains information licensed under the Open Government Licence – TransLink.",
}
BCLAWS_TERMS = {
    "name": "© King's Printer, Victoria, British Columbia",
    "url": "https://www.bclaws.gov.bc.ca/standards/Licence.html",
    "citation": "Vancouver Transit-Oriented Areas Regulation, BC Reg 265/2023, Schedule",
}

CD_PREFIX = "5915"  # Metro Vancouver census division
COV_CSD = "5915022"  # City of Vancouver census subdivision

# Characteristics kept in the extract, in file order. Every rate downstream
# divides a numerator by ITS OWN universe row (spec 048: dividing everything
# by population is wrong on scale and wrong differentially with household
# size). IDs verified against the actual BC file, 2026-08-11.
CHARACTERISTICS = {
    1: "population",
    8: "age_universe",              # Total - Age groups - 100% data
    14: "age_15_19",
    15: "age_20_24",
    242: "income_households",       # Total - Income statistics for private households - 100%
    243: "median_hh_income",
    244: "median_hh_income_at",     # after-tax companion
    251: "avg_income_households",   # 25% sample universe for the average
    252: "avg_hh_income",
    335: "limat_universe",          # Total - LIM low-income status - 100% data
    340: "limat_count",
    345: "limat_pct",
    1414: "tenure_households",      # Total - Private households by tenure - 25% sample
    1416: "renter_households",
    1465: "shelter_households",     # owner+tenant households, income > 0, non-farm non-reserve
    1467: "shelter_30pct",
    1527: "immigration_universe",   # pop in private households - 25% sample
    1529: "immigrants",
    1536: "immigrants_2016_2021",
    1683: "vismin_universe",
    1684: "vismin",
    2603: "commute_universe",       # employed labour force 15+ with usual workplace or no fixed
    2607: "commute_transit",
}

BOUNDARY_ZIP = CENSUS_DIR / "lda_000b21a_e.zip"
PROFILE_ZIP = CENSUS_DIR / "98-401-X2021006_BC_CB_eng_CSV.zip"
GAF_ZIP = CENSUS_DIR / "2021_92-151_X.zip"
TSPR_CSV = TRANSLINK_DIR / "tspr2025_skytrain_yearstation.csv"
BCREG_HTML = common.GEO_DIR / "bcreg_265_2023.html"

DA_GEOMETRY = CENSUS_DIR / "da-5915.json"
BCREG_STATIONS = common.GEO_DIR / "bcreg-265-2023-stations.json"

PROFILE_CSV_NAME = "98-401-X2021006_English_CSV_data_BritishColumbia.csv"
PROFILE_GEO_INDEX = "98-401-X2021006_Geo_starting_row_BritishColumbia.CSV"
CHARS_PER_BLOCK = 2631  # characteristics per geography block, verified


def download_urllib(url: str, dest: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": BROWSER_UA})
    with urllib.request.urlopen(request, timeout=600) as response, dest.open("wb") as out:
        while chunk := response.read(1 << 20):
            out.write(chunk)


def download_requests(url: str, dest: Path) -> None:
    response = requests.get(url, headers={"User-Agent": BROWSER_UA}, timeout=120)
    response.raise_for_status()
    dest.write_bytes(response.content)


def ensure_file(dest: Path, url: str, entry: dict, force: bool, use_requests: bool = False) -> bool:
    """Download unless the file already matches its manifest checksum.

    A file that MISMATCHES its recorded checksum is re-downloaded, never
    re-pinned — otherwise this function would launder drift into the manifest
    and the downstream cross-check would go green on a corrupted file
    (airquality_fetch treats its immutable annual files the same way). A file
    with no manifest record yet (first run over pre-staged downloads) is
    recorded as-is; fetched_at then reflects the file's mtime, because this
    run did not fetch it. Returns True when the file changed or is newly
    recorded."""
    if not force and dest.exists() and entry.get("sha256") == common.sha256_file(dest):
        print(f"{dest.name}: unchanged, skipped")
        return False
    mismatched = dest.exists() and "sha256" in entry
    if force or mismatched or not dest.exists():
        print(f"{dest.name}: downloading …")
        (download_requests if use_requests else download_urllib)(url, dest)
        fetched_at = datetime.now(timezone.utc)
    else:
        fetched_at = datetime.fromtimestamp(dest.stat().st_mtime, tz=timezone.utc)
    entry.update(
        {
            "url": url,
            "file": str(dest.relative_to(common.DATA_RAW)),
            "bytes": dest.stat().st_size,
            "sha256": common.sha256_file(dest),
            "fetched_at": fetched_at.isoformat(timespec="seconds"),
        }
    )
    return True


# --------------------------------------------------------------------------- #
# Ingest: boundary shapefile -> CD 5915 DA polygons in native EPSG:3347
# --------------------------------------------------------------------------- #

def ingest_boundaries() -> dict[str, int]:
    import shapefile  # pyshp; imported here so fetch-only runs need no geo stack

    with zipfile.ZipFile(BOUNDARY_ZIP) as zf:
        names = {Path(n).suffix: n for n in zf.namelist()}
        reader = shapefile.Reader(
            shp=io.BytesIO(zf.read(names[".shp"])),
            dbf=io.BytesIO(zf.read(names[".dbf"])),
            shx=io.BytesIO(zf.read(names[".shx"])),
        )
        das = {}
        for rec in reader.iterShapeRecords(fields=["DAUID"]):
            dauid = rec.record["DAUID"]
            if dauid.startswith(CD_PREFIX):
                das[dauid] = rec.shape.__geo_interface__
    payload = {
        "crs": "EPSG:3347",
        "source": "Statistics Canada, 2021 DA cartographic boundary file (lda_000b21a_e)",
        "das": dict(sorted(das.items())),
    }
    DA_GEOMETRY.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    return {"das": len(das)}


# --------------------------------------------------------------------------- #
# Ingest: GAF -> DA -> CSD map for CD 5915
# --------------------------------------------------------------------------- #

def load_da_to_csd() -> dict[str, str]:
    with zipfile.ZipFile(GAF_ZIP) as zf:
        name = next(n for n in zf.namelist() if n.endswith(".csv"))
        da_csd: dict[str, str] = {}
        with zf.open(name) as raw:
            # StatCan ships these CSVs as cp1252/latin-1 (accented French
            # geography names), not UTF-8; latin-1 decodes every byte.
            reader = csv.reader(io.TextIOWrapper(raw, encoding="latin-1"))
            header = next(reader)
            i_da = next(i for i, c in enumerate(header) if c.upper().startswith("DAUID"))
            i_csd = next(i for i, c in enumerate(header) if c.upper().startswith("CSDUID"))
            for row in reader:
                if row[i_da].startswith(CD_PREFIX):
                    da_csd[row[i_da]] = row[i_csd]
    return da_csd


# --------------------------------------------------------------------------- #
# Ingest: profile -> tracked wide extract (CD 5915 DAs + CSD 5915022 baseline)
# --------------------------------------------------------------------------- #

def ingest_profile(da_csd: dict[str, str]) -> dict[str, int]:
    with zipfile.ZipFile(PROFILE_ZIP) as zf:
        with zf.open(PROFILE_GEO_INDEX) as raw:
            index = list(csv.DictReader(io.TextIOWrapper(raw, encoding="latin-1")))
        # Geography blocks to keep: every CD 5915 DA plus the CoV CSD row.
        wanted: list[tuple[int, str, str]] = []  # (start line, level, geoid)
        for entry in index:
            code = entry["Geo Code"]
            if code.startswith("2021S0512" + CD_PREFIX):
                wanted.append((int(entry["Line Number"]), "DA", code[-8:]))
            elif code == "2021A0005" + COV_CSD:
                wanted.append((int(entry["Line Number"]), "CSD", COV_CSD))
        wanted.sort()

        columns = list(CHARACTERISTICS.values())
        rows_out: list[list[str]] = []
        with zf.open(PROFILE_CSV_NAME) as raw:
            text = io.TextIOWrapper(raw, encoding="latin-1", newline="")
            header = next(csv.reader([text.readline()]))
            i_id = header.index("CHARACTERISTIC_ID")
            i_val = header.index("C1_COUNT_TOTAL")
            i_tnr_sf, i_tnr_lf = header.index("TNR_SF"), header.index("TNR_LF")
            line_no = 2  # header consumed; data starts at line 2 (index is 1-based)
            for start, level, geoid in wanted:
                for _ in range(start - line_no):
                    text.readline()
                line_no = start
                values: dict[int, str] = {}
                tnr_sf = tnr_lf = ""
                reader = csv.reader(text)
                for _ in range(CHARS_PER_BLOCK):
                    row = next(reader)
                    cid = int(row[i_id])
                    if cid in CHARACTERISTICS:
                        values[cid] = row[i_val]
                        tnr_sf, tnr_lf = row[i_tnr_sf], row[i_tnr_lf]
                line_no += CHARS_PER_BLOCK
                rows_out.append(
                    [level, geoid, da_csd.get(geoid, COV_CSD if level == "CSD" else ""),
                     tnr_sf, tnr_lf]
                    + [values.get(cid, "") for cid in CHARACTERISTICS]
                )

    EXTRACT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with EXTRACT_PATH.open("w", encoding="utf-8", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["level", "geoid", "csduid", "tnr_sf", "tnr_lf"] + columns)
        writer.writerows(sorted(rows_out, key=lambda r: (r[0], r[1])))
    das = sum(1 for r in rows_out if r[0] == "DA")
    return {"das": das, "rows": len(rows_out)}


# --------------------------------------------------------------------------- #
# Ingest: BC Reg 265/2023 Schedule -> station coordinates
# --------------------------------------------------------------------------- #

def parse_bcreg_schedule() -> list[dict]:
    html = BCREG_HTML.read_text(encoding="utf-8", errors="replace")
    cells = [re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", html, re.S)]
    stations, i = [], 0
    while i < len(cells) - 3:
        if re.match(r"^-1[23]\d\.\d+$", cells[i + 1] or "") and re.match(r"^49\.\d+$", cells[i + 2] or ""):
            stations.append(
                {
                    "name": re.sub(r"\s+", " ", cells[i]).strip(),
                    "lon": float(cells[i + 1]),
                    "lat": float(cells[i + 2]),
                    "type": cells[i + 3],
                }
            )
            i += 4
        else:
            i += 1
    if len(stations) != 29:
        raise SystemExit(f"BC Reg Schedule parse found {len(stations)} entries, expected 29")
    return stations


def ingest_bcreg() -> dict[str, int]:
    stations = parse_bcreg_schedule()
    payload = {
        "source": BCLAWS_TERMS["citation"],
        "url": BCREG_URL,
        "stations": stations,
    }
    BCREG_STATIONS.write_text(
        json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    return {"stations": len(stations)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="re-download all sources")
    args = parser.parse_args()

    CENSUS_DIR.mkdir(parents=True, exist_ok=True)
    TRANSLINK_DIR.mkdir(parents=True, exist_ok=True)

    manifest = common.load_manifest()
    reference = manifest.setdefault("reference", {})

    jobs = [
        ("statcan_da_boundaries", BOUNDARY_ZIP, BOUNDARY_URL, False, STATCAN_LICENCE),
        ("statcan_census_profile_2021_bc", PROFILE_ZIP, PROFILE_URL, False, STATCAN_LICENCE),
        ("statcan_gaf_2021", GAF_ZIP, GAF_URL, False, STATCAN_LICENCE),
        ("translink_tspr_2025", TSPR_CSV, TSPR_URL, True, TRANSLINK_LICENCE),
        ("bc_reg_265_2023", BCREG_HTML, BCREG_URL, True, BCLAWS_TERMS),
    ]
    changed: set[str] = set()
    for key, dest, url, use_requests, licence in jobs:
        entry = reference.setdefault(key, {})
        entry["licence"] = licence
        if ensure_file(dest, url, entry, args.force, use_requests):
            changed.add(key)

    # Derived files are regenerated whenever their source changed or they are
    # missing, and their checksums ride the same manifest entry (icbc pattern).
    boundary_entry = reference["statcan_da_boundaries"]
    if "statcan_da_boundaries" in changed or not DA_GEOMETRY.exists():
        stats = ingest_boundaries()
        print(f"da-5915.json: {stats['das']} DA polygons")
    boundary_entry["derived_file"] = str(DA_GEOMETRY.relative_to(common.REPO_ROOT))
    boundary_entry["derived_sha256"] = common.sha256_file(DA_GEOMETRY)

    profile_entry = reference["statcan_census_profile_2021_bc"]
    if (
        {"statcan_census_profile_2021_bc", "statcan_gaf_2021"} & changed
        or not EXTRACT_PATH.exists()
    ):
        da_csd = load_da_to_csd()
        stats = ingest_profile(da_csd)
        print(f"census-extract-5915.csv: {stats['das']} DAs + CSD baseline")
    profile_entry["derived_file"] = str(EXTRACT_PATH.relative_to(common.REPO_ROOT))
    profile_entry["derived_sha256"] = common.sha256_file(EXTRACT_PATH)
    profile_entry["characteristic_ids"] = {
        str(cid): name for cid, name in CHARACTERISTICS.items()
    }

    bcreg_entry = reference["bc_reg_265_2023"]
    if "bc_reg_265_2023" in changed or not BCREG_STATIONS.exists():
        stats = ingest_bcreg()
        print(f"bcreg-265-2023-stations.json: {stats['stations']} schedule entries")
    bcreg_entry["derived_file"] = str(BCREG_STATIONS.relative_to(common.REPO_ROOT))
    bcreg_entry["derived_sha256"] = common.sha256_file(BCREG_STATIONS)

    common.save_manifest(manifest)
    print("manifest updated")
    return 0


if __name__ == "__main__":
    sys.exit(main())
