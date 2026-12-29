# Plan: evaluation on Sri Lankan roads

**Prepared, not started.** The tools and rules are ready and tested; no Sri Lankan footage has been collected or labelled. State of each part: [evaluation pages](evaluation/README.md). This is separate from the engineering work and does not block it. It is the only way to approve one of the trained models, or to say anything about accuracy
in Sri Lanka. The approval rules in [promotion.json](../ml/evaluation/promotion.json) were fixed before training and **must not be changed after seeing results**.

## Order of work

| Step | Who | Guide |
|---|---|---|
| 1. Permission, ethics and data protection | Owner | [Collection guide](COLLECTION_GUIDE.md#1-before-filming) |
| 2. Film three daytime places, 15 minutes each | Owner | [Filming](COLLECTION_GUIDE.md#3-filming) |
| 3. Register, and assign splits **before labelling** | Owner | [Datasets](DATASETS.md#sri-lankan-recordings) |
| 4. Blur faces and plates | Owner | [Order of work](ANNOTATION.md#order-of-work) |
| 5. Label at least 300 vehicles and, separately, 300 crossings | Two people, on their own | [Annotation rules](ANNOTATION.md) |
| 6. Compare them, decide the differences, freeze | A third person | [Agreement](ANNOTATION.md#how-much-agreement-is-needed) |
| 7. Measure the approved pretrained model once | Owner | [Detection](evaluation/DETECTION.md), [counting](evaluation/COUNTING.md) |
| 8. Same places at dusk: 6 clips, 2 lighting conditions | Owner | The counting requirement needs it |
| 9. Extend to 100 of each type, **at least 10 test places**, night and rain | Owner | Needed to judge all seven types, and to compare models |
| 10. Compare all three models, then decide | Owner | [Approval](evaluation/PROMOTION_DECISION.md) |

## Keep the test honest

1. **By place.** All footage from one place is training, validation **or** test. The tool decides, in a fixed order.
2. **Two people** label the test set without seeing each other's work, and never start from a model's boxes.
3. **Look once** for each model, after choosing everything on validation data. `ml/experiments/test_runs.json` records every look.
4. **Limits stay as they are**, also after a bad result. Three rules were amended, [one](evaluation/PROMOTION_DECISION.md#protocol-amendment-of-2026-12-29) and [two](evaluation/PROMOTION_DECISION.md#protocol-amendment-of-2026-12-30), before any Sri Lankan result existed. A test in the code fails if one changes.
5. **Bad results are published** like good ones.
6. **New training** uses separate places, new names and at least three seeds. Each current model was trained once only.

## What to measure

Targets and rules are in the [requirements](SRS.md#6-evaluation-methodology), for example 300 labelled crossings, and precision and recall of at least 0.90 for counting. They stay as they are.

| Question | Measure | Needs |
|---|---|---|
| Detection | AP50 and AP50-95 for each class, with 95% intervals by place; the same for the baseline | Boxes |
| Counting | Matched, missed and extra crossings by direction and class; error of the total | Every crossing with its time, by two people |
| Tracking | HOTA, IDF1 and identity switches | Boxes with the same number on the same vehicle through whole clips. The most work: a few one-minute clips are enough to begin |
| Three-wheelers and vans | Confusion with cars, buses and each other | At least 100 of each |
| Congestion | Agreement with levels given by two people for 30 s windows, on at least 100 windows. **A separate question**: many vehicles are not the same as congestion. **UNVALIDATED** | Its own labels |
| Speed | Mean error and bias against a known speed, on at least 50 vehicles, with the error of the reference itself. **UNVALIDATED**, and never for enforcement | A reference, such as a vehicle with GPS driving by many times with permission, a measured distance on the road, and a camera that did not move |

## Decide

`ml/evaluation/promote.py` applies the rules. A model that passes everything can be approved for daylight in places like those tested, and the model card says so. One that fails stays experimental, and the failure is
published as well.
