# Evaluation in Sri Lanka: state of the evidence

**There is no Sri Lankan footage yet, so nothing here is a result about Sri Lankan roads.** Each page says what is known, what is missing, and which command will fill it.

| Page | State |
|---|---|
| [Dataset card](DATASET_CARD.md) | BLOCKED: no recordings |
| [Files from CVAT](CVAT.md) | PASS with a real CVAT 2.87.0, for the formats only |
| [Annotation quality](ANNOTATION_QUALITY.md) | BLOCKED: no labels |
| [Detection](DETECTION.md) | UNVALIDATED in Sri Lanka |
| [Counting](COUNTING.md) | UNVALIDATED in Sri Lanka |
| [Tracking](TRACKING.md) | UNVALIDATED anywhere: no labelled tracks |
| [Model comparison](MODEL_COMPARISON.md) | India only |
| [Error analysis](ERROR_ANALYSIS.md) | Vans, colours and confidence, on Indian validation data |
| [Approval decision](PROMOTION_DECISION.md) | No trained model approved. Two rules [amended](PROMOTION_DECISION.md#protocol-amendment-of-2026-12-30) on 2026-12-30 |

**The tools were tried first on material with known results** ([rehearsal](../evidence/phase-11-rehearsal.json)): they repeat the earlier counts (138 and 132 of 140 crossings) and the earlier detection score exactly. [Phase 12](../evidence/phase-12-rehearsal.json) made the checks stricter and repeated it with the same result. That checks the tools, not RoadLens in Sri Lanka.
