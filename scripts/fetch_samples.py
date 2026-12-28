"""Download the test photos listed in backend/tests/samples.json and verify their SHA-256.

They go to data/samples, which Git ignores. All are CC0 or public domain; the list has each
source, author and licence. Wikimedia limits request rates, so this pauses between files.
"""

import hashlib
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "backend" / "tests" / "samples.json"
TARGET = ROOT / "data" / "samples"
ATTEMPTS = 6


def download(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "test-sample-fetcher/1.0"})  # noqa: S310
    for attempt in range(ATTEMPTS):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
                return bytes(response.read())
        except urllib.error.HTTPError as error:
            if error.code != 429 or attempt == ATTEMPTS - 1:
                raise
            wait = error.headers.get("Retry-After", "")
            time.sleep(min(int(wait) if wait.isdigit() else 30 * (attempt + 1), 300))
    raise AssertionError("unreachable")


def main() -> None:
    TARGET.mkdir(parents=True, exist_ok=True)
    for sample in json.loads(MANIFEST.read_text(encoding="utf-8"))["samples"]:
        path = TARGET / f"{sample['name']}.jpg"
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == sample["sha256"]:
            print(f"Already verified: {path.name}")
            continue
        if not sample["url"].startswith("https://upload.wikimedia.org/"):
            raise SystemExit(f"Unexpected source for {path.name}")
        data = download(sample["url"])
        if hashlib.sha256(data).hexdigest() != sample["sha256"]:
            raise SystemExit(f"Checksum mismatch for {path.name}; not saved")
        path.write_bytes(data)
        print(f"Downloaded and verified: {path.name}", flush=True)
        time.sleep(5)


if __name__ == "__main__":
    main()
