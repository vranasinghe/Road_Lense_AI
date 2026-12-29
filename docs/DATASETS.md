# Datasets

What may be used, where it came from, and how it is prepared. The full record of every source is
`ml/datasets/sources.json`; `ml/datasets/fetch.py` refuses any source that is not approved there.

## Sources looked at

| Source | Licence | Decision |
|---|---|---|
| **UVH-26**, Indian Institute of Science | CC BY 4.0 | **Used.** Fixed traffic cameras in Bengaluru, all seven classes, faces and plates blurred by the publisher |
| Auto-RickshawImageBD, Dhaka University | CC BY 4.0 | Rejected after looking at it: its boxes mark pedal and battery rickshaws, and leave motor three-wheelers and cars unlabelled |
| SL-LPR, Sri Lanka | "Research use" | Rejected: number plates, and unclear terms |
| Sri Lankan traffic-violation images (2023) | Not found | Rejected: partly copied from websites |
| Indian Driving Dataset | Shown only after signing in | Rejected for now: the owner would have to register and accept the terms |
| BadODD, Bangladesh | Not stated for the data | Rejected: a paper's licence does not cover its data |
| Authorised Sri Lankan footage | | **Missing.** Nothing here shows how a model performs in Sri Lanka |

**Credit required by CC BY 4.0:** UVH-26 by A. Sharma et al., AIM group, Indian Institute of Science,
[arXiv:2511.02563](https://arxiv.org/abs/2511.02563), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
Changes: a part was selected, pictures were reduced to 1280 px and stored as JPEG, and 14 classes were merged into seven.

## Preparing it

From the top folder, with the Python environment of the [training guide](TRAINING.md):

```powershell
python ml/datasets/fetch.py --images 6000
```

```powershell
python ml/datasets/prepare.py --version uvh26-7c-v1
```

| Step | What it does |
|---|---|
| Choose | Takes pictures in the order of a hash of their names, so the choice is random but the same everywhere |
| Verify | Compares each original with the publisher's SHA-256 |
| Check labels | Counts and leaves out boxes that are empty, outside the picture, drawn twice, or without a known class |
| Check pictures | Finds missing, changed, unreadable, blank or wrongly sized files |
| Exact copies | Keeps one of each |
| Near copies | Found by a 256-bit fingerprint, and always kept in the same split |
| Group by place | See below |
| Split | 70% training, 15% validation, 15% test, by whole groups, decided by a fixed seed |
| Record | `ml/datasets/manifests/<version>.json` has counts, checks and checksums; the `.tsv` lists every picture, its split and its group |

Training and evaluation stop if pictures or labels no longer match the manifest.

## Why places are inferred

UVH-26 does not say which camera took a picture, and its own split into training and validation mixes places. In our 6,000 pictures,
**69% of its validation pictures (798 of 1,154) show a place that is also in its training part.** A model tested that way has already seen
most of the places, so its score would say little about a new camera.

`ml/datasets/scenes.py` compares pictures by about 700 fixed points each (building edges, signs, road markings). Two pictures are of
one place if at least 7 points agree on one small shift, turn and zoom. Links are followed, so if A matches B and B matches C, all
three stay together.

**This can miss a place**, for example when a camera was turned far between two pictures. The split is therefore by *inferred* place.

**How this was checked, by eye, before any training:**

- The first threshold, 10 points, was too strict: 11 of 12 borderline pairs between the test set and the others were the same camera. The
  dataset was made again with 7. Of 14 pairs with 7 points, about 11 were one place; of 14 with 6 points, 2 or 3.
- Only each picture's 25 most similar ones are compared in detail. To see what that misses, 40 test pictures were compared with every
  training and validation picture: of the 20 best matches, one was the same place. So a few places probably remain in two
  splits, and scores may be slightly too high.

## The prepared version, `uvh26-7c-v1`

6,000 pictures in 2,671 inferred places. No unusable picture, no exact copy, 6 near-identical pairs, and 2 unusable boxes in the whole source.

| | Pictures | Places | Car | Motorcycle | Three-wheeler | Bus | Truck | Van | Bicycle | Ignored |
|---|---|---|---|---|---|---|---|---|---|---|
| Training | 4,259 | 1,893 | 10,289 | 23,534 | 7,839 | 1,503 | 4,793 | 637 | 541 | 43 |
| Validation | 922 | 388 | 2,333 | 5,991 | 2,219 | 482 | 1,104 | 127 | 120 | 7 |
| Test | 819 | 390 | 2,085 | 4,191 | 1,567 | 279 | 918 | 127 | 88 | 13 |

Motorcycles are 48% of all vehicles; vans and bicycles are about 1% each, so their scores are the least certain.

**What it does not contain:** Sri Lanka, darkness, rain (the publisher does not state the weather), moving cameras, or a phone's view from the roadside.
A few pictures were taken in low light by cameras in infrared mode.

## The test set

- The trainer is given a file that names only training and validation pictures.
- `evaluate_detector.py` refuses the test set unless `--final` gives a reason, and writes every use to
  `ml/experiments/test_runs.json`.
- No setting may be chosen from test results. If one is, a new test set is needed.

## Adding Sri Lankan footage

This is what the project needs most. A useful first set:

- Written permission from whoever owns the camera or the place, and no filming into homes.
- At least 3 places, and better 10, with at least 300 labelled vehicles in total; at least 100 of each class to judge that class.
- Day, dusk, night and rain, each from more than one place. Include queues.
- One picture every few seconds, not every video frame: neighbouring frames are nearly the same picture.
- Labels by [these rules](ANNOTATION.md), 10% of them by a second person.
- Faces and number plates blurred before anyone else sees the pictures.
- Kept in `data/`, which Git ignores, and never published without permission.
