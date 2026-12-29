"""The training configurations and what a run records. No model is trained here."""

import json
from pathlib import Path

import pytest

from app.vision.models import RECORDS
from ml.training import train

CONFIGS = sorted((Path(train.__file__).parent / "configs").glob("*.json"))


@pytest.mark.parametrize("path", CONFIGS, ids=lambda p: p.stem)
def test_every_committed_configuration_is_complete_and_repeatable(path):
    config = train.read_config(path)
    assert config["arguments"]["deterministic"] is True
    assert isinstance(config["arguments"]["seed"], int)
    assert len(config["base_sha256"]) == 64


def test_both_sizes_are_trained_the_same_way():
    """Otherwise a difference between them would not be caused by the size alone."""
    small, large = (train.read_config(p) for p in CONFIGS)
    assert small["arguments"] == large["arguments"]
    assert small["dataset"] == large["dataset"]
    assert small["base"] != large["base"]


def test_the_small_model_starts_from_the_baseline_itself():
    baseline = next(iter(RECORDS.values()))
    assert train.read_config(CONFIGS[0])["base_sha256"] == baseline.sha256


@pytest.mark.parametrize(
    ("change", "problem"),
    [({"base_sha256": None}, "base_sha256"), ({"name": "x"}, "name"), ({"arguments": {}}, "seed")],
)
def test_an_incomplete_configuration_is_refused(tmp_path, change, problem):
    config = json.loads(CONFIGS[0].read_text()) | change
    path = tmp_path / CONFIGS[0].name
    path.write_text(json.dumps({k: v for k, v in config.items() if v is not None}))
    with pytest.raises(SystemExit, match=problem):
        train.read_config(path)


def test_an_existing_experiment_is_never_overwritten(tmp_path, monkeypatch):
    config = train.read_config(CONFIGS[0])
    monkeypatch.setattr(train, "RUNS", tmp_path)
    monkeypatch.setattr(train, "MODELS", tmp_path)
    monkeypatch.setattr(train.prepare, "MANIFESTS", tmp_path)
    monkeypatch.setattr(train.prepare, "pictures_of", lambda *_: [])
    monkeypatch.setattr(train, "verify_weights", lambda *_: None)
    (tmp_path / f"{config['dataset']}.json").write_text("{}")
    (tmp_path / config["name"]).mkdir()
    with pytest.raises(SystemExit, match="already run"):
        train.train(config, "cpu", resume=False)


def test_run_records_hold_no_folder_names():
    kept = train.without_paths({"lr0": 0.1, "project": "C:/Users/someone", "save_dir": "C:/x"})
    assert kept == {"lr0": 0.1}
