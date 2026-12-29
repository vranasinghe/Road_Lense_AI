# Phase 11 report: Sri Lankan dataset and independent validation

Date: 2026-12-29

> Everything that can be prepared without footage is ready and tried on material with known results. **There is no Sri Lankan footage, so nothing is known about accuracy there.**
> No trained model is approved. YOLO26n stays the default.

## The four decisions

| Gate | Decision | Why |
|---|---|---|
| **1. Research preparation** | **PASS** | Guide, register, labelling rules, agreement and all measurements exist, are tested, and reproduce known results |
| **2. Pilot data validation** | **BLOCKED** | 0 places, 0 labelled vehicles, 0 crossings. The owner must get permission, film, and find two labellers |
| **3. Complete model validation** | **BLOCKED** | Needs gate 2 and 100 examples of each type. Accuracy in Sri Lanka: **UNVALIDATED**. Promotion: none |
| **4. Engineering regression** | **PASS on this computer** | All local tests pass, and the application code did not change. The 11 GitHub jobs, with Firefox, WebKit and the container checks, run after the push: see [Actions](https://github.com/vranasinghe/Road_Lense_AI/actions) |

## Phase objective

Independent evidence of how well RoadLens works on Sri Lankan roads. Without authorised footage, the instructions ask for complete preparation and an honest report of what is blocked.

## Repository state before changes

`main` and `origin/main` at `9b97388`, version 0.10.0, all 11 GitHub jobs passed.
The three model files match their recorded checksums, and both trained ones are marked as not approved.

**Cloud backup of the trained models: BLOCKED.** The copies in the OneDrive folder match, but OneDrive's main program is not running, and Windows last showed them as "Sync pending". They exist on this computer only.

## Architecture decisions

[Decision 0018](../adr/0018-evaluation-on-own-recordings.md): public register with codes only, splits by place before labelling, frozen versions with checksums, people mark faces and plates, our own tracking scores checked against the reference program.

## Implemented functionality

| Part | Where |
|---|---|
| Filming guide: places, camera, conditions, permission, law, deletion | [COLLECTION_GUIDE.md](../COLLECTION_GUIDE.md) |
| Register, integrity checks, splits, freezing, leak search | `ml/datasets/recordings.py` |
| Taking still pictures, blurring | `ml/datasets/frames.py` |
| Strict readers for labels | `ml/datasets/annotations.py` |
| Page for marking crossings, works without internet | `ml/tools/crossings.html` |
| Rules for three separate labelling jobs, two people, a third to decide | [ANNOTATION.md](../ANNOTATION.md) |
| Agreement between two people | `ml/evaluation/agreement.py` |
| Detection, counting and tracking on a frozen version | `ml/evaluation/evaluate_recordings.py`, `tracking_metrics.py` |
| Analysis of vans, three-wheeler colours and hidden plates | `ml/evaluation/analyse_classes.py` |
| Approval script accepts a Sri Lankan report, and refuses a wrong one | `ml/evaluation/promote.py` |

The application, its interface and its default model did not change.

## Files

**New:** the files above, `rehearse.py`, `compare_trackeval.py`, `recordings.json` (empty), `backend/tests/test_recordings.py`, [nine evaluation pages](../evaluation/README.md), three evidence files `docs/evidence/phase-11-*.json`.
**Changed:** `detection_metrics.py` and `evaluate_clips.py` (a function split out of each, same results), `promote.py`, `backend/pyproject.toml` (type checking), and the README, changelog, model card, datasets, training, evaluation plan, roadmap and traceability documents.

## Commands executed

```text
ml/evaluation/analyse_classes.py       ml/evaluation/rehearse.py       ml/evaluation/compare_trackeval.py
ruff check, ruff format, mypy, pytest  tsc, eslint, vitest, playwright, scripts/check_docs.py, gitleaks
```

## Tests and results

| Check | Result |
|---|---|
| Backend, all tests | 887 passed, 6 skipped (they need Linux, and run on GitHub) |
| Of these, in the new `test_recordings.py` | 54 |
| Frontend unit tests, types, lint | 118 passed, no problems |
| Browser, Chromium | 66 passed |
| Python lint and strict types | No problems, 75 files |
| Page for marking crossings, in Chromium | Works; its file is read back correctly. The first try found that the drawn lines covered the video's own buttons; fixed |
| Documents | No broken links or requirements |

**Rehearsal on known material** (five European clips and Indian pictures as stand-ins, which says nothing about Sri Lanka):

| | Now | Known before |
|---|---|---|
| Crossings matched, as filmed | 138 of 140 | 138 of 140 |
| Crossings matched, 15 pictures a second | 132 of 140 | 132 of 140 |
| mAP50 | 0.6793 | 0.6793, from the older script's functions |
| Tracker against its own output | HOTA 1.0, no switches | Must be perfect |

The counting requirement was correctly reported as **not met**: too few crossings, too few clips, one lighting condition.

**Tracking scores:** no difference from TrackEval in any of 11 scores on 200 random sequences.

**Not tested:** the label readers follow CVAT's documentation; no file exported from a real CVAT was available. Try one small export before labelling much.

## Measurements

All on Indian **validation** pictures, not the test set. Details: [error analysis](../evaluation/ERROR_ANALYSIS.md).

| Finding | `roadlens7n` | `roadlens7s` |
|---|---|---|
| Vans found as vans | 0.441 | 0.551 |
| Small, flat-front vans | **0.215** | **0.385** |
| Three-wheelers found, as photographed | 0.826 | 0.879 |
| Painted red by software (**SYNTHETIC**) | **0.579** | **0.725** |
| Loss of mAP50 when plates are hidden (**SYNTHETIC**) | 0.008 | 0.015 |

Both weak points may matter in Sri Lanka. That is a reason to measure, not a result.

## Acceptance criteria

| Instruction | Result |
|---|---|
| Baseline verification | PASS, except cloud backup: **BLOCKED** |
| Collection guide, registry, preprocessing, annotation rules | PASS |
| Two independent annotators and agreement | Tools PASS; labels **BLOCKED** |
| Split by place, frozen | Tools PASS; no version exists |
| Pilot: 3 places, 300 vehicles, 300 crossings | **BLOCKED** |
| 100 examples of each type | **BLOCKED** |
| Fair comparison of three models in Sri Lanka | **BLOCKED** |
| Detection, counting, tracking results in Sri Lanka | **UNVALIDATED** |
| Van and three-wheeler analysis | PASS on Indian validation data; Sri Lankan domain shift **UNVALIDATED** |
| Controlled improvement | **DEFERRED**: no separate local data |
| Congestion, speed | **UNVALIDATED**: no labels, no reference |
| Promotion | None. Limits unchanged; one rule is now measured in Sri Lanka |

## Security and privacy

- No footage was collected or downloaded. Recordings, pictures, labels and permissions stay in a folder that Git ignores.
- The public register refuses coordinates, telephone numbers and e-mail addresses. It cannot recognise a place written in words, so the owner must check that.
- gitleaks found nothing in the new and changed files.
- A data protection impact assessment and an ethics question to the university come before filming ([law](../COLLECTION_GUIDE.md#1-before-filming)). The amending act of 2025 could not be read.

## Remaining limitations

- Everything in the box "Measurements" comes from Bengaluru, and the vans that failed were looked at by the AI assistant only.
- Three places can reveal a problem but not prove an accuracy.
- The first weekend cannot meet the counting requirement, which asks for 6 clips and 2 lighting conditions.
- The search for the same place under two codes can miss a place filmed from two sides.

## Owner's decisions

Phase 11 was approved on 2026-12-29, with these decisions:

| Question | Answer |
|---|---|
| Test set for "every type usable" | The Sri Lankan one, with the same limits: [protocol amendment](../evaluation/PROMOTION_DECISION.md#protocol-amendment-of-2026-12-29), made before any Sri Lankan result |
| Models | YOLO26n stays the default. Both trained models stay experimental until they meet every rule |
| Cloud backup | Stays **pending** until synchronisation and recovery are confirmed |
| Next phase | Training and evaluation wait for authorised Sri Lankan footage |
| GitHub | One new commit on `main`. No release and no public deployment |

**Still for the owner:** permission and ethics for filming, two people who label, and starting OneDrive.

## Completion status

**Approved as preparation. Validation is blocked by missing footage.** No model was promoted.

## Recommended next phase

**Deferred until authorised footage exists.** Then the pilot: three daytime places, two labellers, and one measurement of the approved YOLO26n ([order of work](../EVALUATION_PLAN.md#order-of-work)).
