# Training and choosing a model

How to train a detector, measure it, and decide whether RoadLens may use it. Data: [DATASETS.md](DATASETS.md).
Results and limits of the trained models: [MODEL_CARD.md](MODEL_CARD.md).

## Before you start

An NVIDIA GPU with 8 GB, about 5 GB of disk space, and the GPU environment from [DEVELOPMENT.md](DEVELOPMENT.md). Run everything from the top
folder with that environment's Python, and with the top folder on Python's path:

```powershell
$env:PYTHONPATH = (Get-Location).Path
```

## Steps

1. Download and prepare the data, as in [DATASETS.md](DATASETS.md#preparing-it).
2. Get the pretrained weights named in the configuration into `backend/models/`. Their SHA-256 is checked.
3. Train. An interrupted run continues with `--resume`:

   ```powershell
   python ml/training/train.py ml/training/configs/roadlens7n.json
   ```

4. Compare on the **validation** pictures, as often as you like:

   ```powershell
   python ml/evaluation/evaluate_detector.py yolo26n-v8.4.0 roadlens7n --split val --output my-validation.json
   ```

5. Measure **once** on the test pictures, after every choice has been made:

   ```powershell
   python ml/evaluation/evaluate_detector.py yolo26n-v8.4.0 roadlens7n --split test --final "first measurement" --output docs/evidence/my-test.json
   ```

6. Measure on frozen Sri Lankan recordings, once they exist: [detection](evaluation/DETECTION.md), [counting](evaluation/COUNTING.md), [tracking](evaluation/TRACKING.md).
7. Let the rules decide. Add `--sri-lanka` with the detection report of step 6; without it, the last rule fails:

   ```powershell
   python ml/evaluation/promote.py roadlens7n --evaluation docs/evidence/my-test.json
   ```

   It approves nothing without `--owner "name, date, where it was agreed"`, even when every rule passes.

## What is recorded

One file per run in `ml/experiments/`: configuration, every setting the trainer used, seed, dataset version and checksum, package
versions, Git commit, scores after each epoch, and the checkpoint's SHA-256 and size. This replaces MLflow, which would add a server
and many packages for a handful of runs ([decision 0014](adr/0014-custom-model.md)).

Checkpoints are in `data/runs/<name>/` and `backend/models/<name>.pt`. Git ignores both, so **keep your own backup**: the record alone
cannot recreate a file. `python scripts/backup_models.py --check <folder>` tries whether the copies can be restored. A new experiment needs a new name; an old one is never overwritten.

The seed and deterministic mode are fixed. Results can still differ slightly with another GPU, driver or package version.

## Settings used

| | Value | Why |
|---|---|---|
| Start | YOLO26 weights pretrained on COCO | Five of the seven classes are already known |
| Input | 640 px | What live use sends at most |
| Epochs | Up to 50, stopping after 12 without improvement on validation | |
| Optimiser | AdamW, learning rate 0.0005 falling along a cosine to 1% of it, 2 warm-up epochs | A small rate keeps what was learned from COCO |
| Batch | 16 | Fits 8 GB |
| Mosaic | On, off for the last 10 epochs | More small vehicles and varied surroundings |
| Mirroring | Left to right, half the time | Traffic may drive on either side |
| Upside down, rotation, shear | Off | Roadside cameras are upright |
| Size and position | Scale 0.5 to 1.5, shift up to 10% | Other distances and views |
| Colour | Hue 1.5%, saturation 70%, brightness 50% | Other light and cameras |

These are reasoned starting values, not the result of a search.

## How scores are computed

`ml/evaluation/detection_metrics.py`, with predictions from the server's own detector class:

- **AP** as in COCO: 101 recall points, overlap 0.5 for AP50, and the mean over 0.50 to 0.95 for AP50-95. A test checks it against
  Ultralytics' own calculation.
- **Precision and recall** at confidence 0.25, the server's default, which was fixed before any test.
- **Shared classes:** the baseline cannot name vans and three-wheelers. For a fair comparison, detections on them count neither for nor
  against either model.
- **Any vehicle:** all classes as one, which shows what is not found at all.
- **Intervals:** 95%, from resampling whole places, because pictures of one place are alike.
- **Hidden vehicles** are estimated: at least 30% of the box is covered by the box of a nearer vehicle. UVH-26 does not mark them.

## Before training again

No training was done in Phase 11: there are no separate Sri Lankan training and validation places. When there are:

- Choose every setting on validation places. Neither test set may guide a choice.
- Train each configuration with **at least three seeds**, under a new name for each. An existing experiment is never overwritten.
- What to try first, and why: [error analysis](evaluation/ERROR_ANALYSIS.md#if-training-data-becomes-available).

## Choosing the version that runs

Every version is recorded in `backend/app/vision/models.json` with its checksum, classes, result, and whether it is approved.

| Setting | Effect |
|---|---|
| `ROADLENS_MODEL=yolo26n-v8.4.0` | Default: the pretrained baseline |
| `ROADLENS_MODEL=<version>` | Another recorded version |
| `ROADLENS_ALLOW_UNAPPROVED_MODEL=true` | Needed to try a version that did not pass every rule |

- **Going back:** remove `ROADLENS_MODEL` and restart. File, checksum and classes change together, so they cannot be mixed up.
- **Automatic:** if the chosen version cannot be loaded, the server runs the baseline and says so: `/health/ready` gives the missing version as
  `unavailable_model`, and the log has the cause.
- A file of your own (`ROADLENS_WEIGHTS_PATH` with `ROADLENS_WEIGHTS_SHA256`) is never replaced in this way.
- Saved sessions keep the version that made them, so counts from two models can be told apart.

## The rules for approval

`ml/evaluation/promotion.json`, written before any model was trained, and amended twice since, before any Sri Lankan result. **All** must pass:

| Rule | Limit |
|---|---|
| Better than the baseline on shared classes | The whole 95% interval of the gain in mAP50 is above 0, **on the Sri Lankan test set with at least 10 places** ([amended](evaluation/PROMOTION_DECISION.md#protocol-amendment-of-2026-12-30) on 2026-12-30) |
| No shared class much worse | AP50 falls by at most 0.03, on the same test set and places |
| Every class usable | AP50 at least 0.5, with at least 100 labelled vehicles, **on the Sri Lankan test set** ([amended](evaluation/PROMOTION_DECISION.md#protocol-amendment-of-2026-12-29) on 2026-12-29) |
| Fast enough | At most 90 ms on the reference CPU, 95th percentile |
| Shown in Sri Lanka | At least 300 labelled vehicles from 3 places there, with mAP50 of at least 0.5 |
