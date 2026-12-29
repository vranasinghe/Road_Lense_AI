"""Download recorded model weights and verify their SHA-256 before keeping them.

Without a version, the baseline: python scripts/fetch_weights.py yolo26n-v8.4.0
"""

import sys
import urllib.request

from app.core.config import MODELS
from app.vision.models import BASELINE, RECORDS
from app.vision.weights import WeightsMissingError, verify_weights


def main() -> None:
    version = sys.argv[1] if len(sys.argv) > 1 else BASELINE.version
    if version not in RECORDS:
        raise SystemExit(f"Unknown version. Recorded: {', '.join(RECORDS)}")
    record = RECORDS[version]
    target = MODELS / record.file
    try:
        verify_weights(target, record.sha256)
        print(f"Already verified: {target}")
        return
    except WeightsMissingError:
        pass
    if record.url is None:
        raise SystemExit(f"{version} is not published. Train it as docs/TRAINING.md describes")
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    try:
        with urllib.request.urlopen(record.url, timeout=60) as response:  # noqa: S310
            partial.write_bytes(response.read())
        verify_weights(partial, record.sha256)
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    print(f"Downloaded and verified: {target}")


if __name__ == "__main__":
    main()
