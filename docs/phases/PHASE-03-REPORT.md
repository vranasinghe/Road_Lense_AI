# Phase 03 report: verified detection pipeline

Date: 2026-12-29

> **Detection accuracy is UNVALIDATED.** Real detections were made on real photos and their boxes land on
> real vehicles, but six photos without complete labels cannot measure accuracy.

## Phase objective

A reusable detection pipeline with a verified pretrained model, recorded origin, safe image handling,
separate stage timings, and an endpoint for single images.

## Repository state before changes

Three local commits, clean working tree, 206 backend, 46 frontend and 27 browser tests passing. Phase 01 had
already built the model loader, checksum, warm-up, GPU fallback, live frame checks and normalised boxes.
Those were kept and extended.

The roadmap had planned the database for Phase 03. The owner's instructions replaced it, so the database is
now Phase 04 and later phases moved by one.

## Architecture decisions

- **One interface** (`vision/interface.py`) for live frames and single images: `infer` returns detections
  with stage times, `detect` is the tracker's shortcut.
- **Classes are mapped by the model's names, not numbers**, and checked against the loaded model.
- **Origin is tied to the checksum.** Other weights work, but show no source, dataset or licence.
- **Ultralytics keeps doing the resizing and box conversion.** Tests check both, instead of a second copy.
- **The image is the request body**, so no upload library was needed. No dependency was added.
- **One image at a time**, sharing the live inference thread, so memory is bounded and live video goes on.

## Implemented functionality

| Task | Result |
|---|---|
| 1. Model service | Interface, single load, checksum, recorded version, classes, dataset and licence, CPU and CUDA, failure reasons in `/health/ready` |
| 2. Detection | Five classes; `ROADLENS_VEHICLE_CLASSES`; vans and three-wheelers cannot be claimed |
| 3. Preprocessing | JPEG, PNG and WebP; limits checked before decoding; aspect ratio kept; stored rotation applied; boxes 0 to 1 |
| 4. Output | Frame ID, class ID, class name, confidence, box, source time and model version on every detection |
| 5. Performance | Threshold by setting and by request; preprocess, inference and postprocess timed separately; warm-up; errors that do not stop the server |
| 6. API | `POST /api/v1/detections`, validated, with a workspace token |

The live stream's `ready` message now also has `model_version`. Nothing else in it changed.

## Files created or modified

**Created:** `backend/app/api/detections.py`, `backend/app/vision/interface.py`, `backend/app/vision/models.py`, `backend/app/vision/preprocessing.py`, `backend/tests/samples.json`, `backend/tests/test_detections_api.py`, `backend/tests/test_models.py`, `backend/tests/test_preprocessing.py`, `backend/tests/test_real_images.py`, `docs/DETECTION.md`, `docs/evidence/phase-03-images-cpu.json`, `docs/evidence/phase-03-images-gpu.json`, `docs/evidence/phase-03-live-cpu.json`, `docs/phases/PHASE-03-REPORT.md`, `scripts/benchmark_images.py`, `scripts/fetch_samples.py`

**Changed:** `.env.example`, `.github/workflows/backend.yml`, `README.md`, `backend/app/api/app.py`, `backend/app/api/errors.py`, `backend/app/api/http.py`, `backend/app/api/schemas.py`, `backend/app/api/stream.py`, `backend/app/core/config.py`, `backend/app/services/frames.py`, `backend/app/services/processor.py`, `backend/app/tracking/tracker.py`, `backend/app/vision/detector.py`, `backend/app/vision/types.py`, `backend/tests/conftest.py`, `backend/tests/test_api.py`, `docs/API_CONTRACT.md`, `docs/ARCHITECTURE.md`, `docs/DEVELOPMENT.md`, `docs/LICENSING.md`, `docs/PRIVACY.md`, `docs/ROADMAP.md`, `docs/THREAT_MODEL.md`, `docs/TRACEABILITY.md`, `docs/adr/0008-repository-layout.md`, `scripts/fetch_weights.py`

Six photos are in the Git-ignored `data/samples/`.

## Commands executed

`pytest`, `mypy`, `ruff`, `pip-audit`, `npm test`, `npm run typecheck`, `npm run lint`, `prettier`,
`npm audit`, `npm run e2e`, `fetch_samples.py`, `benchmark_images.py` (CPU and GPU), `benchmark_live.py`,
a comparison with plain Ultralytics, and requests to a running server. Seven photos were downloaded with the
owner's approval; one turned out to show only a door and was deleted.

## Tests and actual results

| Check | Result |
|---|---|
| Backend tests | 299 passed, 0 failed (206 before) |
| Frontend unit tests | 46 passed |
| Browser tests with the real server and model | 27 passed |
| mypy strict, ruff, TypeScript, ESLint, Prettier | Clean |
| pip-audit, npm audit | Pass, with the Pillow advisory accepted in Phase 00 |
| CI | **Not run**: there is no remote repository |

| Requested test | Evidence | Kind |
|---|---|---|
| Valid image inference | `test_boxes_land_on_vehicles_marked_by_hand`, `test_original_camera_files_are_accepted` | Real model, real photos |
| Empty road image | `test_empty_road` | Real model, vehicle-free part of a real photo |
| Multiple vehicle categories | Car, motorcycle, bus, bicycle and truck in the marked photos; two in one photo in `test_one_photo_with_several_classes` | Real model, real photos |
| Corrupted image | `test_truncated_file`, `test_bad_images_never_reach_the_model` | Synthetic files |
| Unsupported format | `test_unsupported_files`, `test_sixteen_bit_and_animated_images_are_refused` | Synthetic files |
| Class filtering | `test_several_classes_and_filters`; real photo in `test_one_photo_with_several_classes` | Mocked and real |
| Coordinate correctness | `test_coordinates_follow_the_picture_whatever_its_shape`, `test_rotated_phone_photo_gives_upright_boxes` | Real model |
| CPU fallback | `test_gpu_failure_falls_back_to_cpu`, `test_without_a_gpu_auto_uses_the_cpu_and_cuda_is_refused` | Real model, simulated GPU failure |
| Model loading failure | `test_a_file_that_is_not_a_model_fails_to_load`, `test_loading_failure_gives_a_safe_reason`, `test_missing_weights_is_live_but_not_ready` | Real and mocked |

Seven vehicles were marked by hand as reference boxes. Five are found at input size 640; the Bangkok car and
the motorway truck are tested at 1280, where the model finds them. They were marked after the model's boxes
had been seen, so they check alignment only.

**Problem found and fixed:** an ordinary phone photo was refused, because the phone had stored a second
picture in the JPEG and it was taken for an animation. The tests had missed it by re-encoding every photo.
They now also use original camera files.

## Performance measurements

i9-13900HX, RTX 4060 Laptop, Windows 11. Six real photos at 1280 px, 10 rounds. Milliseconds, median, then
the 95th percentile of the total. **Speed only.**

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

Loading and warm-up took 0.5 s on the CPU and 3.9 s on the GPU, without the time to import PyTorch.
The GPU helps most at large input: at 1280, inference takes about 18 ms against 74 ms.

**Live video, CPU, compared with Phase 02** (simulated visitor, 6 s a row, 8 s in Phase 02):

| Input | Sessions | Phase 02 FPS each | Phase 03 FPS each | Phase 02 round trip p95 | Phase 03 round trip p95 |
|---|---|---|---|---|---|
| 320 | 1 | 30.0 | 30.0 | 33.0 ms | 23.8 ms |
| 480 | 1 | 26.9 | 30.0 | 42.6 ms | 28.0 ms |
| 640 | 1 | 21.6 | 27.2 | 50.7 ms | 49.6 ms |
| 640 | 2 | 12.6 | 17.2 | 85.4 ms | 71.7 ms |
| 640 | 4 | 6.2 | 8.5 | 171.3 ms | 136.6 ms |

There is no slowdown. The faster numbers are not credited to this phase: this laptop's speed varies between
runs, as Phase 02 found.

Evidence: [`docs/evidence/`](../evidence/), files starting `phase-03-`.

## What the photos showed

**At input 640 the model misses most cars in a crowded scene.** In one photo it reported 10 vehicles at 640 and
36 at 1280. It also called two taxis buses. Plain Ultralytics gave the same results as our code on the
five photos compared, so this comes from the model and input size, not our preprocessing. Live mode uses 640
at most, so live counts on busy or distant roads will be too low. See [DETECTION.md](../DETECTION.md).

## Acceptance criteria results

| Criterion | Status | Evidence |
|---|---|---|
| Real detections from authorized sample images | PASS | `test_real_images.py`; sources in `samples.json` |
| Boxes align with the original image | PASS | Marked vehicles, shape and rotation tests |
| Real benchmark results, no invented accuracy | PASS | Section above; `evaluation` stays `null` |
| Confidence and accuracy distinguished | PASS | [DETECTION.md](../DETECTION.md) and the API description |
| Model source, checksum, version, classes, dataset, licence | PASS | `GET /api/v1/model`, `test_models.py` |
| CPU, and optional CUDA | PASS | Benchmarks on both |
| Detection accuracy | **UNVALIDATED** | No labelled footage |
| CI | UNVALIDATED | Never run |

## Security and privacy findings

- Images are held in memory only. A test checks that nothing is written and that frame IDs and tokens are
  not logged.
- Type, bytes and dimensions are checked before decoding, with 10 s for the upload. The byte limit also
  holds when the client does not declare a size.
- The endpoint needs a workspace token. **Turn it off on a public server** (`ROADLENS_IMAGE_ENDPOINT=false`):
  anyone can create a workspace, and one visitor could keep the single place busy.
- Failure reasons are fixed codes. Paths and exception text stay in the log.
- The test photos show people and number plates. They are not committed and must not be published.

## Remaining limitations and technical debt

- Accuracy is unvalidated, and the 0.25 threshold is not tuned.
- Live mode has no input above 640. On a GPU, 960 or 1280 looks affordable; it was not tried live.
- Vans and three-wheelers need another model.
- If a GPU fails after startup, requests fail; it falls back to the CPU only at startup.
- Tests of the real photos depend on Wikimedia Commons keeping the files.

## Phase completion status

**Complete. Approved by the owner on 2026-12-29, with the limitations above.** Accuracy remains a separate, open gate.

## Recommended next phase

Phase 04, PostgreSQL with history and CSV, unless the owner has another plan. Collecting permitted road
footage is still the most useful thing to do alongside it. Trying 960 live on a GPU would be a small,
worthwhile experiment.
