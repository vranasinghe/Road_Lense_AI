"""Download the pinned YOLO26n weights and verify their SHA-256 before keeping them."""

import urllib.request
from pathlib import Path

from app.core.config import get_settings
from app.vision.models import YOLO26N
from app.vision.weights import WeightsMissingError, verify_weights


def main() -> None:
    target: Path = get_settings().weights_path
    try:
        verify_weights(target, YOLO26N.sha256)
        print(f"Already verified: {target}")
        return
    except WeightsMissingError:
        pass
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    try:
        with urllib.request.urlopen(YOLO26N.url, timeout=60) as response:  # noqa: S310
            partial.write_bytes(response.read())
        verify_weights(partial, YOLO26N.sha256)
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)
    print(f"Downloaded and verified: {target}")


if __name__ == "__main__":
    main()
