# Vehicle detection

Code: `backend/app/vision/`. The endpoint is described in [API_CONTRACT.md](API_CONTRACT.md).

## Confidence is not accuracy

| | Confidence | Accuracy |
|---|---|---|
| What it is | The model's own score for one box, 0 to 1 | How often results are right, compared with human labels |
| Comes from | The model, on every image | An evaluation on labelled footage |
| Example | "bus 0.49" | "precision 0.91 on 2,000 labelled vehicles" |
| RoadLens has it | Yes, with every box | Only on Indian traffic cameras by day: [model card](MODEL_CARD.md). **Not for Sri Lanka** |

A confidence of 0.9 does **not** mean a 90% chance of being right. Nobody has checked how this model's
scores relate to real correctness on traffic footage. In one test photo it calls two taxis buses, at 0.49,
while giving real cars 0.25 to 0.33.

So:

- `GET /api/v1/model` returns `evaluation: null` for a model without a recorded evaluation, and the figures and test data of one that has it.
- Published COCO scores of YOLO26n are not repeated as ours. They describe other images and 80 classes.
- The threshold trades missed vehicles against false ones. The default, 0.25, is the usual starting value,
  not a tuned one.

The method for measuring accuracy is in section 6 of the [SRS](SRS.md).

## Model

| | |
|---|---|
| Model | YOLO26n, release v8.4.0 of `ultralytics/assets` on GitHub |
| Version in results | `yolo26n-v8.4.0` |
| Training data | COCO, 80 classes; the file's own metadata says the same |
| Licence | AGPL-3.0; also stated inside the file. See [LICENSING.md](LICENSING.md) |
| Integrity | SHA-256 checked before every load, because a `.pt` file can run code |

Every recorded version is in `vision/models.json`. How to train, compare, choose and go back is in [TRAINING.md](TRAINING.md). Weights with another checksum still work if configured, but their
source, dataset and licence are shown as `null`, and their version contains the start of the checksum.

**Loading.** Once, at startup, followed by a warm-up. If it fails, the server stays up, `/health/ready`
gives 503 and one of these reasons, and the log has the details: `weights_missing`,
`weights_checksum_mismatch`, `class_mapping_invalid`, `device_unavailable`, `load_failed`. If a version other than the baseline was
chosen and fails, the baseline is loaded instead, and `unavailable_model` names the version that is missing.

**Device.** `auto` uses a working NVIDIA GPU, otherwise the CPU; a GPU that fails its warm-up also falls
back. `cuda` never falls back, so a broken GPU is noticed.

## Classes

RoadLens has seven types: bicycle, car, motorcycle, bus, truck, three-wheeler and van. The baseline knows the first five.
`ROADLENS_VEHICLE_CLASSES` maps the model's class names to these:

- Every name must exist in the loaded model, or loading fails.
- A class cannot be renamed to another; a model's truck is never reported as a car.
- **The baseline cannot report vans or three-wheelers.** COCO has neither class, so no setting can produce them. They
  appear as a car, bus or truck, or are missed. The interface then shows no row for them, because "0 vans" would look like a count.

## From image to boxes

1. **Check** the type, bytes and dimensions from the header, before decoding. The rules differ for live
   frames (`services/frames.py`) and image files (`vision/preprocessing.py`).
2. **Decode** to BGR. Photos are turned upright from their stored rotation. If a phone JPEG has a second
   picture inside, the main one is used.
3. **Resize** so that the longer side equals the input size, keeping the aspect ratio, and pad to a
   multiple of 32. Ultralytics does this once, without intermediate copies in our code.
4. **Infer and filter** by confidence and class.
5. **Convert back** to pixels of the upright image, then to 0 to 1.

The detector interface is `vision/interface.py`. A replacement model must implement `infer` and `detect`.

## What was seen on real photos

Six openly licensed photos, listed in `backend/tests/samples.json`. **This is an illustration, not an
evaluation:** they are few, not chosen at random, and not fully labelled.

| Vehicles reported at 0.25 | 320 | 480 | 640 | 960 | 1280 |
|---|---|---|---|---|---|
| Arusha | 1 | 1 | 2 | 5 | 7 |
| Bangkok | 8 | 8 | 10 | 22 | 36 |
| Chiangmai | 6 | 8 | 10 | 12 | 18 |
| Cyclists | 2 | 2 | 2 | 2 | 3 |
| Motorway | 0 | 1 | 4 | 6 | 7 |
| Taipei | 5 | 8 | 10 | 21 | 24 |

- **Input size matters more than anything else.** At 640 most cars in a busy scene are missed, and many
  more are reported at 960 and 1280. These numbers are boxes reported, not boxes proven right.
- **Live mode uses 640 at most.** Distant or small vehicles will often be missed. A camera close to the
  road, or a larger live input on a GPU, would help. Measure on real footage before choosing.
- Types can be wrong: at 640, two Bangkok taxis are called buses.
- Our results were the same as running Ultralytics directly on the same files, so this is the model and
  the input size, not our preprocessing.

## Speed

Time per stage in milliseconds, median, for photos of 1280 px. The 95th percentiles are in
`docs/evidence/phase-03-images-*.json`. i9-13900HX and RTX 4060 Laptop.

| Device | Input | Decode | Preprocess | Inference | Postprocess | Total | Total p95 |
|---|---|---|---|---|---|---|---|
| CPU | 320 | 8.3 | 0.5 | 17.1 | 0.8 | 26.2 | 30.1 |
| CPU | 480 | 8.5 | 0.8 | 27.4 | 0.8 | 37.5 | 45.2 |
| CPU | 640 | 8.4 | 0.9 | 30.8 | 0.9 | 41.0 | 46.7 |
| CPU | 960 | 8.8 | 2.6 | 50.5 | 1.0 | 62.9 | 76.9 |
| CPU | 1280 | 8.9 | 1.8 | 73.9 | 1.1 | 87.0 | 101.5 |
| GPU | 320 | 11.4 | 1.0 | 19.0 | 2.4 | 33.1 | 39.9 |
| GPU | 480 | 11.2 | 1.2 | 17.7 | 2.6 | 33.1 | 37.9 |
| GPU | 640 | 11.1 | 1.1 | 17.7 | 2.6 | 31.7 | 38.1 |
| GPU | 960 | 11.2 | 2.5 | 17.2 | 2.6 | 33.3 | 38.9 |
| GPU | 1280 | 11.6 | 1.4 | 17.6 | 2.5 | 34.0 | 44.5 |

GPU times include waiting for the GPU at each stage boundary, so the stages are real, not just queued.
