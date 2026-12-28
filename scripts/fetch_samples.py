"""Download the listed test photos, or with --clips the road clips, and verify their SHA-256.

They go to data/, which Git ignores. backend/tests/samples.json and ml/evaluation/clips.json
record each source, author and licence. Wikimedia limits request rates, so this pauses in between.
"""

import argparse
import hashlib
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PHOTOS = ROOT / "backend" / "tests" / "samples.json", ROOT / "data" / "samples"
CLIPS = ROOT / "ml" / "evaluation" / "clips.json", ROOT / "data" / "clips"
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clips", action="store_true", help="road clips, 129 MB")
    manifest, target = CLIPS if parser.parse_args().clips else PHOTOS
    target.mkdir(parents=True, exist_ok=True)
    for sample in json.loads(manifest.read_text(encoding="utf-8"))["samples"]:
        path = target / sample.get("file", f"{sample.get('name')}.jpg")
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
