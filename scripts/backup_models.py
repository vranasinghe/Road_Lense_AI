"""Record the trained models, and copy them to a place that the owner chose.

    python scripts/backup_models.py                 write docs/evidence/model-backup.json
    python scripts/backup_models.py "E:/RoadLens"   also copy both there, and check the copies

The .pt files are in no repository, so a lost disk would lose them. Copying them to a private place
is not publishing. Before giving them to anyone, read "publishing" in the record. Needs only Python.
"""

import hashlib
import json
import shutil
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "backend/models"
RECORD = ROOT / "docs/evidence/model-backup.json"


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def read(path: str) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((ROOT / path).read_text(encoding="utf-8"))
    return found


def describe(model: dict[str, Any]) -> dict[str, Any]:
    path = MODELS / model["file"]
    if sha256(path) != model["sha256"]:
        raise SystemExit(f"{path} is not the model that was evaluated")
    run = read(f"ml/experiments/{model['name']}.json")
    return {
        "version": model["version"],
        "file": model["file"],
        "bytes": path.stat().st_size,
        "sha256": model["sha256"],
        "approved": model["approved"],
        "experiment": {
            "record": f"ml/experiments/{model['name']}.json",
            "started": run["started"],
            "commit": run["environment"]["commit"],
            "configuration": f"ml/training/configs/{model['name']}.json",
            "base": run["base"],
            "seed": run["arguments_given"]["seed"],
            "epochs_run": run["epochs_run"],
            "best_epoch": run["best_epoch"],
        },
        "dataset": run["dataset"],
        "evaluation": model["evaluation"],
    }


def main() -> None:
    models = [m for m in read("backend/app/vision/models.json")["models"] if m["url"] is None]
    record = {
        "made_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "purpose": "Experimental models that exist in no repository. Neither is approved.",
        "publishing": "Not published. The weights are AGPL-3.0 (they start from Ultralytics "
        "weights). Whoever shares them must add the licence, the model card, and credit with a "
        "note of changes for UVH-26 (CC BY 4.0, Indian Institute of Science). The owner decides.",
        "models": [describe(m) for m in models],
        "copies": [],
    }
    if len(sys.argv) > 1:
        target = Path(sys.argv[1])
        target.mkdir(parents=True, exist_ok=True)
        for model in record["models"]:
            copy = target / model["file"]
            if copy.exists() and sha256(copy) != model["sha256"]:
                raise SystemExit(f"{copy} exists and is another file. Nothing was replaced")
            shutil.copyfile(MODELS / model["file"], copy)
            if sha256(copy) != model["sha256"]:
                raise SystemExit(f"{copy} differs from the original")
        (target / RECORD.name).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        print(f"Copied and checked {len(models)} models in {target}")
        return  # the place is the owner's business, so it is not written into the repository
    RECORD.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {RECORD.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
