# Phase 12 report: real-world pilot, dataset validation and independent evaluation

Date: 2026-12-30

## 1. Summary

> **The pilot did not take place, because there is no Sri Lankan footage.** Nothing is known about accuracy on Sri Lankan roads.
> Everything that does not need footage is done: stricter checks, files from a real CVAT, speeds of three models, a check of the copies, and fairer approval rules, which the owner approved.
> No trained model is approved. YOLO26n stays the default.

## 2. Verified baseline

`main` and `origin/main` at `6f8d022673765a3dea95752c7b7a8e6d6f6f7898`. All 11 jobs of [GitHub run 52555980345](https://github.com/vranasinghe/Road_Lense_AI/actions/runs/52555980345) succeeded; their logs show 893 backend tests, 118 frontend tests, and 66, 8 and 8 browser tests in Chromium, Firefox and WebKit.

## 3. Completed work

| Part | State |
|---|---|
| Baseline, models, footage and permissions looked for | PASS |
| Copies of the trained models | **PARTIAL**, see 6 |
| Protocol amendment | PASS: approved by the owner and applied on 2026-12-30, see 7 |
| Register, freezing and leak checks made stricter | PASS |
| Real CVAT files | PASS for the formats, see 8 |
| Results split by traffic density, light and recording | Tools PASS, no data |
| Approval needs the owner, and earlier decisions are kept | PASS |
| Speed and memory of three models | PASS on the laptop, see 12 |
| Weakness of the first approval rule simulated | PASS, see 7 |
| Pilot, labels, counting truth, tracking | **BLOCKED** |
| Android phone | **UNVALIDATED**: none was connected |
| Congestion, speed | **UNVALIDATED**: no labels, no reference |

**Mistakes in the tools that this phase found and fixed.** All would have spoilt a pilot without a message: one road under two test codes; labels that fit no picture; turned boxes, polygons and left-out pictures; impossible crossing times; a recording without permission or blurring could be frozen.

## 4. Dataset availability

**0 places, 0 recordings, 0 labelled vehicles, 0 crossings** ([register](../../ml/datasets/recordings.json)). The folder `data/recordings` does not exist. A search by file name in the project and the owner's usual folders found only the five known European clips. Nothing was downloaded or used as a substitute.

## 5. Permissions

**None exist.** `freeze` and `check` now stop unless the file named after the permission code is there. Whether the text of a permission is sufficient, a person must judge.

## 6. Model copies

**PARTIAL.** All three model files match their recorded checksums. The copies of both trained models were restored to an empty folder and match ([record](../evidence/phase-12-backup.json)).
**The cloud copy is BLOCKED:** OneDrive is not running, and Windows shows "Sync pending". Until that changes, the trained models exist on one computer only.

## 7. Protocol amendment

**Approved by the owner and applied on 2026-12-30, before any Sri Lankan result existed** ([amendment](../evaluation/PROMOTION_DECISION.md#protocol-amendment-of-2026-12-30)). No limit changed.

1. The two comparisons with the baseline are made on the frozen Sri Lankan test set instead of the Indian one.
2. They decide only with at least 10 test places. In a [simulation](../evidence/phase-12-gate.json) with 3 places, a model that is no better was called better in 12.3% of the trials, instead of 2.5%. With 10 places it is 4.8%.

3. The first 10 filmed places go to the test set, instead of the first 3 ([details](../evaluation/PROMOTION_DECISION.md#how-places-are-shared-out)). Otherwise 10 test places would need 32 filmed ones. Sri Lankan places for training come only after the 10th.

## 8. CVAT

**PASS for the formats, with CVAT 2.87.0** ([report](../evaluation/CVAT.md), [record](../evidence/phase-12-cvat.json)). Largest difference of a corner 0.0 pixels, picture numbers the same, five kinds of wrong files refused. A script placed the boxes. Drawing by hand on the website was not tried.

## 9 to 11. Detection, counting and tracking in Sri Lanka

| | Result | Missing |
|---|---|---|
| Detection | **UNVALIDATED** | Labelled pictures from a frozen test set |
| Counting | **UNVALIDATED** | Crossings marked by two people |
| Tracking | **UNVALIDATED** | Labelled tracks |

The tools were rehearsed on known material and repeat the known results: 138 and 132 of 140 crossings, mAP50 0.6793 ([record](../evidence/phase-12-rehearsal.json)). **That is a test of the tools, not a result.**

## 12. Speed

Development laptop, Indian validation pictures, 640 px, three rounds. **Not a measurement of any server.** All figures: [benchmarks](../BENCHMARKS.md#the-three-models-side-by-side-phase-12), [processor](../evidence/phase-12-models-cpu.json), [GPU](../evidence/phase-12-models-gpu.json).

| | YOLO26n | `roadlens7n` | `roadlens7s` |
|---|---|---|---|
| Processor, median / 95th percentile | 20.7 / 29.8 ms | 20.1 / 30.7 ms | 44.3 / 64.9 ms |
| Whole path on the processor, pictures a second | 20 to 21 | 20 to 21 | **12** |
| GPU, median / 95th percentile | 9.8 / 14.9 ms | 8.8 / 13.5 ms | 9.7 / 15.0 ms |

All three stay below the limit of 90 ms. `roadlens7s` leaves no reserve for fast vehicles on a processor.

## 13. Model comparison

**BLOCKED in Sri Lanka.** The [comparison on Indian pictures](../evaluation/MODEL_COMPARISON.md) did not change. It favours the trained models, which learned from the same city.

## 14. Failure analysis

**BLOCKED for Sri Lanka.** The [error analysis](../evaluation/ERROR_ANALYSIS.md) on Indian validation pictures stands.
New: a model's confidence cannot be taken at its word. All three are right more often than they say; the average gap is 0.254 for YOLO26n, 0.089 for `roadlens7n` and 0.056 for `roadlens7s` ([record](../evidence/phase-12-confidence.json)).

## 15. Automated tests

On this computer, on the final code:

| Check | Result |
|---|---|
| Backend, all tests | 942 passed, 6 skipped (they need Linux). 893 passed at the baseline |
| Frontend: unit tests, types, lint | 118 passed, no problems |
| Browser, Chromium | 66 passed, in two parts of 18 and 48 |
| Python lint, format, strict types | No problems. As before, the types of command-line scripts are not checked |
| Documents: links and requirements | No problems |
| Secrets (gitleaks), configuration (trivy) | Nothing found |
| Packages: npm audit, pip-audit, licences | No new finding |

- **The browser tests needed three tries.** The first run hung while stopping its servers, because the command line did not know Windows' `taskkill`; its result was lost. In the second, two tests ran out of time (`conditions`, dark at 360, and `counting`, each pass once) while other programs, and for a while our own confidence analysis, had used up the computer's memory. It was stopped after 22 tests. In the third, with more memory free and no change to the code, all 66 passed. It used port 3170, because another program held 3100.
- **Not run on this computer:** Firefox, WebKit, the container checks, and the six tests that need Linux. They are part of the 11 GitHub jobs, which run after the push: see [Actions](https://github.com/vranasinghe/Road_Lense_AI/actions).

## 16. Gates

| Gate | Status | Why |
|---|---|---|
| **A. Research preparation** | **PASS** | Tools, labelling guide and models are ready and checked, and the rules are approved. The cloud copy (6) is still not confirmed |
| **B. Data collection** | **BLOCKED** | No permission, no recordings |
| **C. Pilot validation** | **BLOCKED** | Needs B, two labellers and a third person who decides |
| **D. Complete validation and promotion** | **BLOCKED** | Needs C, and 100 vehicles of each type. Both trained models: BLOCKED |
| **E. Engineering regression** | **PASS on this computer** | All tests pass, new tools have tests, the application did not change, and no model can be approved without the owner. The 11 GitHub jobs run after the push: see [Actions](https://github.com/vranasinghe/Road_Lense_AI/actions) |

## 17. Remaining limitations

- Accuracy, counting and tracking in Sri Lanka are unknown. RoadLens is not suitable for traffic enforcement or decisions about safety.
- Speeds come from one laptop with other programs open.
- In the simulation, the differences between places are invented. Its direction is reliable, its exact figures are not.
- The check for permission sees that a file exists, not what it says. The search for one place under two codes can miss a place filmed from two sides.
- The new checks have not met real recordings yet.

## 18. Commands

In `backend/`, with `uv run` before each Python command:

```text
python ../scripts/backup_models.py --check <folder>     (its output is phase-12-backup.json)
docker compose -f ../ml/tools/cvat-check.yml up -d
python ../scripts/check_cvat.py --output ../docs/evidence/phase-12-cvat.json     (with cvat-sdk 2.87.0)
docker compose -f ../ml/tools/cvat-check.yml down --volumes
python ../ml/evaluation/rehearse.py --output ../docs/evidence/phase-12-rehearsal.json
python ../ml/evaluation/simulate_gate.py --output ../docs/evidence/phase-12-gate.json
python ../ml/evaluation/analyse_confidence.py --output ../docs/evidence/phase-12-confidence.json
python ../scripts/benchmark_models.py --device cpu  --output ../docs/evidence/phase-12-models-cpu.json
python ../scripts/benchmark_models.py --device cuda --output ../docs/evidence/phase-12-models-gpu.json
ruff check, ruff format --check, mypy, pytest, pip-audit, ../scripts/check_docs.py
in frontend/: npm test, npm run lint, npm run e2e -- --project chromium, npm audit
gitleaks, trivy config
```

## 19. Evidence

`docs/evidence/phase-12-backup.json`, `-cvat.json`, `-rehearsal.json`, `-gate.json`, `-confidence.json`, `-models-cpu.json`, `-models-gpu.json`. Dates inside are in UTC.

## 20. Changed files

**New:** `ml/tools/cvat-check.yml`, `scripts/check_cvat.py`, `scripts/benchmark_models.py`, `ml/evaluation/simulate_gate.py`, `ml/evaluation/analyse_confidence.py`, `docs/evaluation/CVAT.md`, this report, and the seven evidence files.

**Changed, tools:** `ml/datasets/annotations.py`, `ml/datasets/recordings.py`, `ml/evaluation/evaluate_recordings.py`, `ml/evaluation/promote.py`, `ml/evaluation/promotion.json` (the approved amendment), `ml/evaluation/rehearse.py`, `scripts/backup_models.py`.

**Changed, tests:** `backend/tests/test_recordings.py`, `backend/tests/test_detection_metrics.py`.

**Changed, documents:** `README.md`, `CHANGELOG.md`; in `docs/`: `adr/0018`, `ANNOTATION`, `BENCHMARKS`, `COLLECTION_GUIDE`, `DATASETS`, `EVALUATION_PLAN`, `MODEL_CARD`, `ROADMAP`, `TRACEABILITY`, `TRAINING`; in `docs/evaluation/`: `COUNTING`, `DATASET_CARD`, `DETECTION`, `ERROR_ANALYSIS`, `MODEL_COMPARISON`, `PROMOTION_DECISION`, `README`.

**Not changed:** the application, its interface, containers, workflows, model files, `models.json` and the recorded decisions in `ml/experiments`. Three documents with the owner's own private edits were left exactly as they were found and are not part of this work.

## 21. Recommended next phase

**Phase 13: the pilot itself**, as soon as footage may be made. The owner needs to:

1. Get permission to film, and the university's answer on ethics ([guide](../COLLECTION_GUIDE.md#1-before-filming)).
2. Film 3 places, each at least 15 minutes by day and 15 at dusk.
3. Find two people who label, and a third who decides.
4. Start OneDrive and confirm that both model copies have arrived.

Then the first measurement is of YOLO26n, the model that is in use.
