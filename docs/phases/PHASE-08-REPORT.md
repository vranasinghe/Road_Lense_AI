# Phase 08 report: custom vehicle detector

Date: 2026-12-29

> Two models were **really trained and measured**, on open data from **India**. No usable Sri Lankan data was found, so whether they suit Sri Lankan
> traffic is **UNVALIDATED**. Neither model is approved, and the pretrained model stays the default.

## Phase objective

Develop a reproducible custom vehicle detection experiment suitable for Sri Lankan mixed traffic.

## Repository state before changes

Phases 00 to 07 committed locally, clean working tree, 710 backend, 104 frontend unit and 58 browser tests. One pretrained model with five types, fixed in code.

## Architecture decisions

Reasons are in [decision 0014](../adr/0014-custom-model.md).

- **Data:** 6,000 pictures of UVH-26 (CC BY 4.0), approved by the owner before the download.
- **Split by inferred place**, because the publisher's own split shows 69% of its validation pictures' places in training too.
- **Approval by five rules written before training**, one of which asks for Sri Lankan evidence.
- **Run records as JSON files in Git instead of MLflow**: same content, no server and no new package.
- **A catalogue of model versions**, chosen by one setting, with an automatic return to the baseline.
- **Two new vehicle types** in the server, database and interface. A type the running model does not know gets no row, not a 0.

No dependency was added.

## Implemented functionality

| Task | Result |
|---|---|
| 1. Data sources | [`sources.json`](../../ml/datasets/sources.json): licence, conditions, class mapping, and why others were refused; [DATASETS.md](../DATASETS.md) |
| 2. Annotation rules | [ANNOTATION.md](../ANNOTATION.md): seven types, doubtful pairs, hidden, cut and small vehicles, checking by a second person |
| 3. Preparation | Download with checksums; label and picture checks; exact and near copies; grouping by place; split; manifest with checksums |
| 4. Training | YOLO26n and YOLO26s from COCO weights, on the owner's GPU; seed, settings, versions and scores recorded; resumable |
| 5. Evaluation | Every requested score, with 95% intervals by place, counts for each subgroup, and one logged use of the test set |
| 6. Model choice | `ROADLENS_MODEL`, refusal of unapproved versions, automatic fallback, and rollback by removing one setting |
| 7. Model card | [MODEL_CARD.md](../MODEL_CARD.md) |

## Files created or modified

**Created:** `backend/app/vision/models.json`, `backend/migrations/versions/0002_two_vehicle_classes.py`, `backend/tests/test_datasets.py`, `backend/tests/test_detection_metrics.py`, `backend/tests/test_model_selection.py`, `backend/tests/test_training.py`, `docs/ANNOTATION.md`, `docs/DATASETS.md`, `docs/MODEL_CARD.md`, `docs/TRAINING.md`, `docs/adr/0014-custom-model.md`, `docs/evidence/phase-08-clips-roadlens7n.json`, `docs/evidence/phase-08-clips-roadlens7s.json`, `docs/evidence/phase-08-clips-yolo26n.json`, `docs/evidence/phase-08-test.json`, `docs/evidence/phase-08-validation.json`, `docs/phases/PHASE-08-REPORT.md`, `frontend/tests/types.test.ts`, `ml/datasets/fetch.py`, `ml/datasets/manifests/uvh26-7c-v1.json`, `ml/datasets/manifests/uvh26-7c-v1.tsv`, `ml/datasets/prepare.py`, `ml/datasets/records.py`, `ml/datasets/scenes.py`, `ml/datasets/sources.json`, `ml/datasets/taxonomy.py`, `ml/evaluation/detection_metrics.py`, `ml/evaluation/evaluate_detector.py`, `ml/evaluation/promote.py`, `ml/evaluation/promotion.json`, `ml/experiments/roadlens7n.json`, `ml/experiments/roadlens7s.json`, `ml/experiments/test_runs.json`, `ml/training/configs/roadlens7n.json`, `ml/training/configs/roadlens7s.json`, `ml/training/train.py`

**Changed:** `.env.example`, `README.md`, `backend/app/api/app.py`, `backend/app/api/detections.py`, `backend/app/api/schemas.py`, `backend/app/core/config.py`, `backend/app/models/tables.py`, `backend/app/vision/models.py`, `backend/app/vision/types.py`, `backend/pyproject.toml`, `backend/tests/conftest.py`, `backend/tests/test_api.py`, `backend/tests/test_history_store.py`, `backend/tests/test_live_counting.py`, `backend/tests/test_models.py`, `backend/tests/test_real_images.py`, `docs/API_CONTRACT.md`, `docs/ARCHITECTURE.md`, `docs/COUNTING.md`, `docs/DATA_MODEL.md`, `docs/DETECTION.md`, `docs/LICENSING.md`, `docs/PRIVACY.md`, `docs/ROADMAP.md`, `docs/SRS.md`, `docs/THREAT_MODEL.md`, `docs/TRACEABILITY.md`, `docs/adr/0008-repository-layout.md`, `frontend/e2e/counting.spec.ts`, `frontend/src/app/globals.css`, `frontend/src/components/app-header.tsx`, `frontend/src/components/history/session-details.tsx`, `frontend/src/components/live/readings.tsx`, `frontend/src/components/live/traffic-counts.tsx`, `frontend/src/components/live/vehicle-overlay.tsx`, `frontend/src/lib/api.ts`, `frontend/src/lib/counting.ts`, `frontend/src/lib/protocol.ts`, `ml/evaluation/evaluate_clips.py`, `ml/evaluation/evaluate_congestion.py`, `scripts/check_uploads.py`, `scripts/fetch_weights.py`

## Commands executed

`fetch.py --images 6000`, `prepare.py`, `train.py` (twice), `evaluate_detector.py` (validation, then test once), `promote.py` (twice), `evaluate_clips.py` (three models),
`pytest`, `mypy`, `ruff`, `pip-audit`, `vitest`, `tsc`, `eslint`, `prettier`, `npm audit`, `next build`, `playwright test`. Nothing was pushed. The weights and
pictures are only on this computer, in folders that Git ignores.

One approved download, Auto-RickshawImageBD, was stopped at about 400 pictures and deleted. Its boxes mark pedal and battery rickshaws, not motor three-wheelers, and other vehicles
have no labels, so scores against them would mean nothing.

## Tests and actual results

| Check | Result |
|---|---|
| Backend tests | 773 passed, 0 failed (710 before) |
| Frontend unit tests | 108 passed (104 before) |
| Browser tests, default model | 58 passed, 0 failed |
| Browser counting tests with `roadlens7n` | 11 of 13 passed. The other two failed only at the check that no van row is shown, as expected: this model knows vans, so the row appears |
| Real server | Default, refusal without override, trained model with override, missing file replaced by the baseline, and rollback: all as intended |
| Strict types, lint, format, build | Clean |
| Dependency audits | npm: 0. Python: only the known Pillow advisory without a fix |

## Performance measurements

Test set: 819 pictures, 390 inferred places, 9,255 vehicles, none seen in training. Full tables with intervals: [model card](../MODEL_CARD.md#results-on-the-test-set).

| | Pretrained | `roadlens7n` | `roadlens7s` |
|---|---|---|---|
| mAP50, five shared types | 0.451 | 0.768 | 0.811 |
| mAP50, all seven types | cannot do it | 0.734 | 0.773 |
| mAP50-95, all seven types | cannot do it | 0.597 | 0.650 |
| Precision / recall, all seven types | cannot do it | 0.707 / 0.730 | 0.736 / 0.774 |
| Three-wheeler AP50 (1,567 vehicles) | none | 0.866 | 0.900 |
| Van AP50 (127) | none | 0.475 | 0.503 |
| Bicycle AP50 (88) | 0.180 | 0.444 | 0.558 |
| CPU, 95th percentile | 27.9 ms | 25.7 ms | 59.4 ms |
| Size | 5.5 MB | 5.4 MB | 20.3 MB |

Training took 30 and 46 minutes. On the five European clips, counting was about as good as with the pretrained model, but **none of 14 vans was called a van**.

## Acceptance criteria results

| Criterion | Status | Evidence |
|---|---|---|
| Usable sources with licence, conditions and class mapping | PASS | `sources.json`, DATASETS.md |
| Authorised local footage identified | **FAIL** | None found; how to collect it is described |
| Annotation rules for doubtful, hidden and cut vehicles | PASS | ANNOTATION.md. Not yet tried by a labeller |
| Checks for labels, damaged pictures, copies and near copies | PASS | `test_datasets.py`; manifest |
| Split without neighbouring frames or places in two sets | PARTIAL | Checked by eye; the publisher names no cameras, and a few places may remain in two sets |
| Untouched test set | PASS | `test_runs.json` shows one use |
| Transfer learning, small and larger model, fixed seeds | PASS | `ml/experiments/*.json` |
| Repeating a run gives the same result | UNVALIDATED | Seeds and settings are fixed, but no run was repeated |
| Pretrained baseline on shared types | PASS | `phase-08-test.json` |
| Experiments recorded and checkpoints versioned | PASS | Records in Git; files identified by SHA-256, kept only on this computer |
| All requested scores, sample counts, speed and size | PASS | Model card |
| Daytime and dense traffic | PASS | Model card, with counts |
| Partly hidden vehicles | PARTIAL | Estimated from overlapping boxes, not labelled |
| Different locations | PARTIAL | 390 places in one city; elsewhere only five clips |
| Night | UNVALIDATED | 8 low-light pictures |
| Rain | UNVALIDATED | No data |
| Promotion only with evidence | PASS | Both models refused by the rules |
| Version choice and rollback | PASS | `test_model_selection.py`; real server |
| Model card | PASS | MODEL_CARD.md |
| Suitable for Sri Lankan traffic | UNVALIDATED | No Sri Lankan test data |

## Security and privacy findings

- A model file can run code, so only recorded versions with the right SHA-256 are loaded. Downloads use HTTPS and one named host, and each picture was checked against the
  publisher's checksum.
- UVH-26's faces and number plates were blurred by its publisher, as far as possible: one plate was still partly readable in a sample. The pictures are not published.
- RoadLens still never keeps visitors' frames, and never trains on them.
- Run records leave out folder names, which could contain a person's name.

## Remaining limitations

- **No Sri Lankan evidence.** This blocks approval, and more training cannot replace it.
- Vans and bicycles are weak and have few examples.
- One city, one month, daylight; labels by students correcting a model.
- The first place-matching threshold let the same camera into two splits. It was found by eye and corrected before any training; a few cases may remain.
- One run for each size, and no search for better settings.
- **The two trained files exist only on this computer.** Copy `backend/models/roadlens7n.pt` and `roadlens7s.pt` somewhere safe.
- Still open from before: labels checked by a person; accuracy of counting, congestion and speed; use on a phone; CI, which has never run.

## Completion status

**Complete as an experiment.** The pipeline, two trained models, their measured results and the model choice work. **Not complete for the goal of Sri Lankan
use**, which needs local data. Approved by the owner on 2026-12-29.

## Recommended next phase

Phase 09, security, accessibility, containers and a public demo, with the pretrained model. At the same time, start collecting the
[Sri Lankan test set](../DATASETS.md#adding-sri-lankan-footage): 3 places and 300 vehicles are enough to apply the approval rule, but at least 100 of each type are needed.
