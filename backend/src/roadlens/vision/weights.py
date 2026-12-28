"""Weight integrity. A .pt file is a pickle, so loading an untrusted one can run code."""

import hashlib
from pathlib import Path


class WeightsMissingError(RuntimeError):
    pass


class WeightsIntegrityError(RuntimeError):
    pass


def sha256_file(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def verify_weights(path: Path, expected_sha256: str) -> None:
    if not path.is_file():
        raise WeightsMissingError(f"Model weights not found: {path.name}")
    if sha256_file(path) != expected_sha256:
        raise WeightsIntegrityError(f"Checksum mismatch for {path.name}; refusing to load it")
