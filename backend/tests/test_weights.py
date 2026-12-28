import hashlib

import pytest

from roadlens.vision.detector import VehicleDetector
from roadlens.vision.weights import WeightsIntegrityError, WeightsMissingError, verify_weights


def test_accepts_matching_checksum(tmp_path):
    path = tmp_path / "w.pt"
    path.write_bytes(b"weights")
    verify_weights(path, hashlib.sha256(b"weights").hexdigest())


def test_missing_file(tmp_path):
    with pytest.raises(WeightsMissingError):
        verify_weights(tmp_path / "w.pt", "0" * 64)


def test_detector_refuses_tampered_weights_before_loading(tmp_path):
    path = tmp_path / "w.pt"
    path.write_bytes(b"tampered")
    with pytest.raises(WeightsIntegrityError):
        VehicleDetector(path, "0" * 64, "cpu")
