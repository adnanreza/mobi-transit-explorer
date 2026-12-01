import hashlib
import sys
from pathlib import Path

import pytest

PIPELINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PIPELINE))

# Files a test could overwrite by forgetting to point a writer at a scratch
# copy: download_reference saves the manifest and writes the station record.
COMMITTED = [PIPELINE / "manifest.json", PIPELINE / "mappings" / "station_locations.csv"]


def _digests() -> dict[str, str | None]:
    return {
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None
        for p in COMMITTED
    }


@pytest.fixture(scope="session", autouse=True)
def committed_files_untouched():
    """Fail the run if any test changed the committed manifest or record."""
    before = _digests()
    yield
    after = _digests()
    changed = [path for path in before if before[path] != after[path]]
    assert not changed, f"a test wrote to committed files: {changed}"
