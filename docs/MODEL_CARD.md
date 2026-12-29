# Model card: `roadlens7n` and `roadlens7s`

Two detectors for seven vehicle types, trained by RoadLens on 2026-12-29. **Neither is approved for use, and neither has been tested in Sri Lanka.**
RoadLens runs the pretrained model unless the owner chooses otherwise.

## Summary

- On traffic cameras in Bengaluru, India, both find far more vehicles than the pretrained model, and they recognise three-wheelers well.
- **Vans and bicycles are weak.** On five European clips, neither model called any of the 14 vans a van.
- Nothing is known about Sri Lanka, night or rain.

## Details

| | `roadlens7n` | `roadlens7s` |
|---|---|---|
| Purpose | Live use on a CPU | More accuracy, with a faster computer |
| Architecture | YOLO26n | YOLO26s |
| Parameters | 2,536,802 | 9,953,282 |
| Started from | YOLO26n, pretrained on COCO | YOLO26s, pretrained on COCO |
| Epochs run, best epoch | 43, 31 | 47, 35 |
| Training time, RTX 4060 Laptop | 30.4 min | 45.8 min |
| SHA-256 | `4199e9f2f1accfab…` | `71a6f40ab3fd3c46…` |
| Full record | [`roadlens7n.json`](../ml/experiments/roadlens7n.json) | [`roadlens7s.json`](../ml/experiments/roadlens7s.json) |

Licence: AGPL-3.0. Credit: UVH-26, Indian Institute of Science, CC BY 4.0 ([details](DATASETS.md#sources-looked-at)). The files are not published.

## Training data

4,259 pictures from 1,893 inferred places, part of UVH-26: fixed cameras in one city, in February 2025, from 06:00 to 18:00. The labels were made by
students correcting a model's proposals. The publisher gives the hours and month, and says that night was left out. Checks, splits and class counts are in [DATASETS.md](DATASETS.md); settings are in
[TRAINING.md](TRAINING.md#settings-used). The best epoch was chosen on 922 validation pictures from 388 other places.

## Results on the test set

819 pictures, 390 inferred places, 9,255 labelled vehicles; none used for training or for any choice. Measured **once**, at 640 px, after all choices were fixed.
Evidence: [`phase-08-test.json`](evidence/phase-08-test.json). [How the scores are computed](TRAINING.md#how-scores-are-computed).

| | Pretrained YOLO26n | `roadlens7n` | `roadlens7s` |
|---|---|---|---|
| **Five shared types:** mAP50 (95% interval) | 0.451 (0.428 to 0.477) | 0.768 (0.746 to 0.796) | 0.811 (0.785 to 0.838) |
| mAP50-95 | 0.289 (0.274 to 0.308) | 0.618 (0.597 to 0.643) | 0.674 (0.649 to 0.701) |
| Precision / recall at 0.25 | 0.656 / 0.365 | 0.738 / 0.750 | 0.769 / 0.790 |
| **Any vehicle, type ignored:** AP50 | 0.566 (0.548 to 0.581) | 0.905 (0.892 to 0.914) | 0.924 (0.914 to 0.933) |
| Precision / recall at 0.25 | 0.837 / 0.363 | 0.808 / 0.869 | 0.827 / 0.900 |
| **All seven types:** mAP50 | cannot do it | 0.734 (0.707 to 0.758) | 0.773 (0.748 to 0.802) |
| mAP50-95 |  | 0.597 (0.570 to 0.622) | 0.650 (0.624 to 0.674) |
| Precision / recall at 0.25 |  | 0.707 / 0.730 | 0.736 / 0.774 |
| CPU time a picture, median / 95th percentile | 25.3 / 27.9 ms | 23.9 / 25.7 ms | 53.9 / 59.4 ms |
| GPU time a picture, median / 95th percentile | 8.8 / 18.2 ms | 8.2 / 15.0 ms | 8.6 / 15.8 ms |
| File size | 5.5 MB | 5.4 MB | 20.3 MB |

The pretrained model is at a disadvantage here: it never saw such cameras, and this dataset counts light goods vehicles as trucks, which COCO's authors may not
have. The gain is over **this use of the pretrained model**, not over what more general training could reach.

Times include resizing and reading the results, one picture at a time, on the development computer. They vary between runs: an earlier run gave a 95th percentile of
30 ms for 7n and 44 ms for 7s on the CPU.

### By type, all seven types together

| Type | Labelled | Pretrained AP50 | 7n AP50 | 7n AP50-95 | 7n precision / recall | 7s AP50 | 7s AP50-95 | 7s precision / recall |
|---|---|---|---|---|---|---|---|---|
| Car | 2,085 | 0.809 | 0.911 | 0.780 | 0.795 / 0.902 | 0.922 | 0.820 | 0.820 / 0.918 |
| Motorcycle | 4,191 | 0.303 | 0.876 | 0.635 | 0.777 / 0.840 | 0.904 | 0.697 | 0.804 / 0.875 |
| Three-wheeler | 1,567 | none | 0.866 | 0.706 | 0.834 / 0.831 | 0.900 | 0.768 | 0.829 / 0.884 |
| Bus | 279 | 0.461 | 0.758 | 0.640 | 0.737 / 0.753 | 0.798 | 0.692 | 0.733 / 0.789 |
| Truck | 918 | 0.499 | 0.810 | 0.643 | 0.721 / 0.789 | 0.829 | 0.677 | 0.756 / 0.825 |
| Van | 127 | none | 0.475 | 0.413 | 0.536 / 0.528 | 0.503 | 0.448 | 0.578 / 0.583 |
| Bicycle | 88 | 0.180 | 0.444 | 0.362 | 0.547 / 0.466 | 0.558 | 0.446 | 0.632 / 0.545 |

The pretrained column is from the comparison on shared types, where vans and three-wheelers are ignored, so it is slightly easier. Vans and bicycles have few examples.

### By condition: mAP50 on the five shared types

| Condition | Pictures | Places | Vehicles | Pretrained | 7n | 7s |
|---|---|---|---|---|---|---|
| Sparse: 1 to 9 vehicles | 383 | 238 | 1,779 | 0.482 (0.434 to 0.526) | 0.753 (0.707 to 0.789) | 0.807 (0.768 to 0.842) |
| Medium: 10 to 19 vehicles | 340 | 190 | 3,780 | 0.442 (0.409 to 0.480) | 0.760 (0.728 to 0.790) | 0.800 (0.763 to 0.840) |
| Dense: 20 or more vehicles | 96 | 56 | 2,002 | 0.409 (0.374 to 0.450) | 0.801 (0.738 to 0.863) | 0.815 (0.746 to 0.880) |
| Darkest quarter of the pictures | 205 | 139 | 1,948 | 0.444 (0.409 to 0.497) | 0.744 (0.699 to 0.789) | 0.795 (0.748 to 0.838) |
| Other three quarters | 614 | 296 | 5,613 | 0.450 (0.421 to 0.478) | 0.775 (0.743 to 0.801) | 0.817 (0.792 to 0.843) |
| Infrared mode, in low light | 8 | 8 | 30 | 0.436 (0.276 to 0.693) | 0.725 (0.520 to 0.956) | 0.753 (0.585 to 0.964) |
| Colour | 811 | 384 | 7,531 | 0.449 (0.429 to 0.475) | 0.767 (0.741 to 0.792) | 0.811 (0.786 to 0.835) |

| Recall of vehicles | Vehicles | Pretrained | 7n | 7s |
|---|---|---|---|---|
| At least 30% hidden by a nearer vehicle | 1,190 | 0.203 | 0.721 | 0.783 |
| Less hidden | 6,371 | 0.368 | 0.866 | 0.891 |
| Small: under 32 px high at 640 | 2,410 | 0.133 | 0.747 | 0.805 |
| 32 to 96 px high | 4,096 | 0.380 | 0.877 | 0.897 |
| Over 96 px high | 1,055 | 0.674 | 0.933 | 0.942 |

| Condition asked for | Status |
|---|---|
| Daytime | Measured: the whole test set |
| Night | **Unvalidated.** Only 8 infrared pictures in low light, 30 vehicles: too few to conclude anything |
| Rain | **Unvalidated.** No data known to show rain |
| Different locations | Measured across 390 places in one city; for other countries, see the clips below |
| Dense traffic | Measured |
| Partly hidden vehicles | Estimated from overlapping boxes |

### Which types are confused: `roadlens7s`

Rows are labels, columns are what the model said, at confidence 0.25.

| Labelled as | car | motorcycle | three-wheeler | bus | truck | van | bicycle | not found |
|---|---|---|---|---|---|---|---|---|
| car | **1,894** | 4 | 16 | 3 | 21 | 27 | 0 | 120 |
| motorcycle | 2 | **3,663** | 2 | 0 | 0 | 0 | 7 | 517 |
| three-wheeler | 27 | 4 | **1,381** | 2 | 28 | 1 | 0 | 124 |
| bus | 1 | 0 | 3 | **218** | 23 | 2 | 0 | 32 |
| truck | 10 | 0 | 30 | 21 | **746** | 5 | 0 | 106 |
| van | 39 | 0 | 5 | 7 | 4 | **66** | 0 | 6 |
| bicycle | 0 | 18 | 0 | 0 | 0 | 0 | **45** | 25 |
| no label | 361 | 871 | 234 | 49 | 179 | 27 | 24 |  |

- When a van is given the wrong type, it is mostly car; for a bicycle, it is motorcycle.
- "No label" counts detections without a matching label. Some are real vehicles that were not labelled, seen among distant vehicles in sample pictures. How many
  was not measured, so the true precision may be higher.

### Outside India: counting on five European clips

The clips from [COUNTING.md](COUNTING.md#real-clips), in Norway and Germany by day. Labels were made by the AI assistant and checked by no person.

| | Pretrained | 7n | 7s |
|---|---|---|---|
| Crossings found of 140, as filmed (25 to 30): precision / recall | 0.986 / 0.986 | 0.986 / 0.993 | 0.986 / 1.0 |
| Crossings found of 140, 10 frames a second: precision / recall | 0.992 / 0.871 | 0.984 / 0.893 | 0.992 / 0.914 |
| Right type, vans left out, as filmed | 120 of 124 | 122 of 125 | 125 of 126 |
| Vans called vans, as filmed | 0 of 14 | 0 of 14 | 0 of 14 |

The trained models kept working in another setting, but did not recognise European vans. `roadlens7n` also gave more temporary IDs (206 instead of 118 in one clip),
a sign of boxes that come and go. Sri Lankan vans differ from Indian ones too, so the same can happen there.

## Approval

Rules written before training ([promotion.json](../ml/evaluation/promotion.json)):

| Rule | `roadlens7n` | `roadlens7s` |
|---|---|---|
| Better than the baseline | Pass: gain +0.318, 95% interval +0.294 to +0.341 | Pass: gain +0.360, 95% interval +0.334 to +0.385 |
| No shared type much worse | Pass: least improved: car, +0.112 AP50 | Pass: least improved: car, +0.122 AP50 |
| Every type usable | **Fail:** too few examples or too low: van (AP50 0.475, 127 vehicles), bicycle (AP50 0.444, 88 vehicles) | **Fail:** too few examples or too low: bicycle (AP50 0.558, 88 vehicles) |
| Fast enough | Pass: 25.7 ms on the CPU, 95th percentile | Pass: 59.4 ms on the CPU, 95th percentile |
| Shown in Sri Lanka | **Fail:** no Sri Lankan pictures | **Fail:** no Sri Lankan pictures |

The table is the decision as recorded in Phase 08. Since an [amendment](evaluation/PROMOTION_DECISION.md#protocol-amendment-of-2026-12-29) on 2026-12-29, "every type usable" is measured on the Sri Lankan test set,
which does not exist yet, so both models still fail it. No limit changed.

**State since Phase 12: BLOCKED** for both, because the evidence from Sri Lanka is missing. Since the [amendment of 2026-12-30](evaluation/PROMOTION_DECISION.md#protocol-amendment-of-2026-12-30), the first two rules are measured there too, with at least 10 places, so the passes in the table no longer count.

**Decision: not approved.** `yolo26n-v8.4.0` stays the default. To try one of them, see [choosing the version that runs](TRAINING.md#choosing-the-version-that-runs).

## Intended use

- **Suitable:** research, comparison, and collecting evidence with fixed daylight road cameras, with people checking the counts.
- **Not suitable:** enforcement, safety, fines, or any decision about a person; official traffic figures; night or rain; counting vans or bicycles.
- It does not recognise people, faces or number plates, and must not be extended to do so.

## Limitations

- **One city, one month, daylight.** Vehicles, paint colours and road scenes differ in Sri Lanka. Many Bengaluru three-wheelers are green and yellow, and **both models rely on it in part**:
  painted red by software, recall fell from 0.826 to 0.579 (7n) and from 0.879 to 0.725 (7s), on validation pictures ([error analysis](evaluation/ERROR_ANALYSIS.md)).
- **Small vans are mostly called cars.** On validation pictures 7n found 0.215 and 7s 0.385 of them, against 0.677 and 0.726 of large ones.
- **Places were told apart by software,** and a few may be in both training and test data, which would make scores slightly too high.
- **Labels come from students correcting another model,** so its habits may be in them.
- **Only one training run for each size.** How much results change with another seed is unknown.
- Pictures were tested one by one. Counting, tracking and speed with these models were checked only on the clips above.
- Pictures from a hand-held phone at the roadside look different from those of high cameras, and were not tested.

## What would change the decision

1. A Sri Lankan test set, as described in the [plan](EVALUATION_PLAN.md).
2. More vans and bicycles, from Sri Lanka if possible, for training and testing. The Sri Lankan test set needs at least 100 of each type.
