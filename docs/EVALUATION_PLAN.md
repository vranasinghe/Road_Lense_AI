# Plan: evaluation on Sri Lankan roads

**Not started. No Sri Lankan footage has been collected or labelled.** This is separate from the engineering work and does not block it. It is the only way to approve one of the trained models, or to say anything about accuracy
in Sri Lanka. The approval rules in [promotion.json](../ml/evaluation/promotion.json) were fixed before training and **must not be changed after seeing results**.

## Permission first

- Written permission from the owner of the place where the camera stands, and a check of the local rules on filming roads. Ask the university whether its ethics process applies.
- A sign or notice where people are filmed for longer. No filming aimed at homes, schools, checkpoints or accidents.
- Raw footage stays on one encrypted disk outside Git and the public server. Faces and number plates are blurred before anyone else sees it. Set a date for deleting it.
- Each recording goes into `ml/datasets/sources.json` with place type, date, permission and checksum. The public record names no exact address.

## What to record

| | At least | Why |
|---|---|---|
| Independent places | 3 for the test, plus others for training | The rule asks for 3. One place says little about the next |
| Vehicles in the test set | 300 labelled | The rule |
| Examples of each class the model reports | 100 in the test set | The rule. Vans and buses are rare, so plan more hours for them, not only more frames |
| Conditions | Day, dusk or night, rain | Reported separately. The approved use is daylight only, so night and rain cannot be hidden in an average |
| Difficult scenes | Queues, vehicles that hide each other, mixed three-wheelers and vans | That is where counting fails |

Film 1280x720 or more, 25 frames a second, a fixed camera above head height at the side of the road, 15 minutes or more a place and condition. Frames next to each other are nearly the same picture, so take one every few
seconds for the detection test.

## Keep the test honest

1. **Split by place.** All footage from one place goes to training, validation **or** test. Decide it before labelling, and write it into a manifest with checksums.
2. **Label by [the rules](ANNOTATION.md).** Two people label the test set on their own. Report how often they agree, for each class; a third person decides the rest. Do not start from a model's boxes in the test set.
3. **Look at the test set once** for each model, after choosing everything on validation data. `ml/experiments/test_runs.json` records every look.
4. **Train at least three times** with different seeds, and report the spread. Each current model was trained once only.

## What to measure

Targets and rules are in the [requirements](SRS.md#6-evaluation-methodology), for example 300 labelled crossings, and precision and recall of at least 0.90 for counting. They stay as they are.

| Question | Measure | Needs |
|---|---|---|
| Detection | AP50 and AP50-95 for each class, with 95% intervals by place; the same for the baseline | Boxes |
| Counting | Matched, missed and extra crossings by direction and class; error of the total | Every crossing with its time, by two people |
| Tracking | HOTA, IDF1 and identity switches | Boxes with the same number on the same vehicle through whole clips. The most work: a few one-minute clips are enough to begin |
| Three-wheelers and vans | Confusion with cars, buses and each other | At least 100 of each |
| Congestion | Agreement with levels given by two people for each minute | Its own labels |
| Speed | Difference from a known speed | A reference, such as a vehicle with GPS driving by many times with permission |

## Decide

`ml/evaluation/promote.py` applies the rules. A model that passes everything can be approved for daylight in places like those tested, and the model card says so. One that fails stays experimental, and the failure is
published as well.

**First useful step, about one weekend:** three daytime places, 15 minutes each, with permission. Label 300 vehicles and every crossing. That already answers whether the default model is usable.
