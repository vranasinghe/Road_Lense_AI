"""Train a detector from pretrained weights, from one committed configuration file.

    python ml/training/train.py ml/training/configs/roadlens7n.json

The test pictures are never given to the trainer: the best epoch is chosen on the validation set.
ml/experiments/<name>.json records everything needed to repeat the run. Checkpoints go to
data/runs/ and the best one to backend/models/<name>.pt; Git ignores both.
"""

import argparse
import csv
import json
import os
import platform
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from importlib.metadata import distributions
from importlib.metadata import version as package_version
from pathlib import Path
from typing import Any

os.environ["YOLO_OFFLINE"] = "true"
os.environ["YOLO_AUTOINSTALL"] = "false"
os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")  # repeatable GPU arithmetic
ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend")]

from app.vision.weights import sha256_file, verify_weights  # noqa: E402
from ml.datasets import prepare  # noqa: E402
from ml.datasets.taxonomy import CLASSES  # noqa: E402

MODELS = ROOT / "backend" / "models"
RUNS = ROOT / "data" / "runs"
EXPERIMENTS = ROOT / "ml" / "experiments"
# The training computer may have either build of OpenCV.
OPENCV = {"opencv-python", "opencv-python-headless"}
PACKAGES = ("ultralytics", "torch", "torchvision", "numpy")
REQUIRED = {"name", "base", "base_sha256", "dataset", "arguments"}


def read_config(path: Path) -> dict[str, Any]:
    config: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    if missing := REQUIRED - config.keys():
        raise SystemExit(f"{path.name} lacks {', '.join(sorted(missing))}")
    if config["name"] != path.stem:
        raise SystemExit("The configuration's name must be its file name")
    for key in ("seed", "deterministic", "epochs", "imgsz", "batch"):
        if key not in config["arguments"]:
            raise SystemExit(f"{path.name} must set {key}")
    return config


def git_state() -> dict[str, Any]:
    def git(*command: str) -> str:
        return subprocess.run(  # noqa: S603
            ["git", *command],  # noqa: S607
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

    return {"commit": git("rev-parse", "HEAD"), "uncommitted_changes": bool(git("status", "-s"))}


def epochs_of(folder: Path) -> list[dict[str, float]]:
    with (folder / "results.csv").open(newline="") as file:
        return [{k.strip(): float(v) for k, v in row.items()} for row in csv.DictReader(file)]


def without_paths(arguments: dict[str, Any]) -> dict[str, Any]:
    """Folder names say nothing about the experiment, and may contain a person's name."""
    hidden = {"data", "project", "name", "model", "save_dir", "resume", "cfg"}
    return {k: v for k, v in sorted(arguments.items()) if k not in hidden}


def train(config: dict[str, Any], device: str, resume: bool) -> dict[str, Any]:
    name, base, folder = config["name"], MODELS / config["base"], RUNS / config["name"]
    verify_weights(base, config["base_sha256"])
    manifest = json.loads((prepare.MANIFESTS / f"{config['dataset']}.json").read_text())
    for split in ("train", "val"):
        prepare.pictures_of(config["dataset"], split)
    if folder.exists() and not resume:
        raise SystemExit(f"{name} was already run. Give a new experiment a new name")
    from ultralytics import YOLO

    started, clock = datetime.now(UTC), time.monotonic()
    if resume:
        model = YOLO(str(folder / "weights" / "last.pt"))
        model.train(resume=True)
    else:
        model = YOLO(str(base), task="detect")
        model.train(
            data=str(prepare.PREPARED / config["dataset"] / "dataset.yaml"),
            project=str(RUNS),
            name=name,
            device=device,
            plots=False,
            **config["arguments"],
        )
    best = folder / "weights" / "best.pt"
    kept = MODELS / f"{name}.pt"
    shutil.copyfile(best, kept)
    trained = YOLO(str(kept), task="detect")
    if tuple(trained.names[i] for i in range(len(trained.names))) != CLASSES:
        raise SystemExit("The trained classes are not the expected ones")
    epochs = epochs_of(folder)
    score = [e["metrics/mAP50-95(B)"] for e in epochs]
    import torch

    return {
        "name": name,
        "purpose": config.get("purpose"),
        "status": "completed",
        "started": started.isoformat(timespec="seconds"),
        "minutes": round((time.monotonic() - clock) / 60, 1),
        "resumed": resume,
        "base": {"file": config["base"], "sha256": config["base_sha256"]},
        "dataset": {"version": config["dataset"], "digest": manifest["digest"]},
        "arguments_given": config["arguments"],
        "arguments_used": without_paths(vars(model.trainer.args)),
        "environment": {
            "python": platform.python_version(),
            "device": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu",
            **{p: package_version(p) for p in PACKAGES},
            **{d.name: d.version for d in distributions() if d.name in OPENCV},
            **git_state(),
        },
        "epochs_run": len(epochs),
        "best_epoch": score.index(max(score)) + 1,
        "validation_by_epoch": [
            {
                "epoch": int(e["epoch"]),
                "map50": e["metrics/mAP50(B)"],
                "map50_95": e["metrics/mAP50-95(B)"],
                "train_box_loss": e["train/box_loss"],
                "val_box_loss": e["val/box_loss"],
            }
            for e in epochs
        ],
        "checkpoint": {
            "file": kept.name,
            "sha256": sha256_file(kept),
            "bytes": kept.stat().st_size,
            "parameters": sum(p.numel() for p in trained.model.parameters()),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--device", default="0")
    parser.add_argument("--resume", action="store_true", help="continue an interrupted run")
    args = parser.parse_args()
    config = read_config(args.config)
    record = train(config, args.device, args.resume)
    EXPERIMENTS.mkdir(exist_ok=True)
    target = EXPERIMENTS / f"{config['name']}.json"
    target.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Recorded in {target.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
