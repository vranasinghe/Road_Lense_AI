# Error analysis: vans, three-wheelers and confidence

On the **validation** part of the Indian data: 922 pictures, 388 places. The test set was not opened. Evidence: [phase-11-classes.json](../evidence/phase-11-classes.json), made by `ml/evaluation/analyse_classes.py`.
No model was changed.

## Why vans fail

**"Van" is two kinds of vehicle, and the models learned mainly one.** 127 vans, at confidence 0.25:

| | Vans | Found as van, 7n | Found as van, 7s | Mostly mistaken for |
|---|---|---|---|---|
| Large, high roof ("Tempo-traveller") | 62 | 0.677 | 0.726 | Bus, truck, car |
| **Small, flat front ("Van": Omni, Eeco)** | 65 | **0.215** | **0.385** | **Car: 42 and 36 of 65** |
| All | 127 | 0.441 | 0.551 | Car |

| Possible cause | What the data shows |
|---|---|
| Unclear definition | **Part of it.** The source keeps the two kinds apart; RoadLens joined them. The joined class has no common look |
| Wrong labels | **Not the main cause.** I (the AI assistant) looked at all 57 vans that 7s got wrong. Nearly all are plainly vans; two or three of those called "bus" look more like small buses. No second person has checked this |
| Too few examples | **Likely.** 637 vans among 49,136 training vehicles, 1.3%, of which only 362 are small |
| Small in the picture | **Yes.** 7s finds 0.357 under 32 px high, 0.750 over 96 px |
| Hidden | **Probably.** 7s finds 0.294 when 30% or more is hidden, otherwise 0.591, but only 17 vans are hidden |
| Dark pictures | No sign of it: slightly better in the darker half |
| Other country | European vans: 0 of 14 called vans. Not tested for Sri Lanka |

The groups are small, and vans of one place are not independent, so differences of 0.1 mean little. The gap between large and small vans is much bigger.

**Why this matters in Sri Lanka:** small flat-front vans are of the kind that fails most. If they are common on the filmed roads, they will probably be counted as cars. This is an expectation, not a measurement.

## Do the models know three-wheelers by their colour?

**Partly.** Many three-wheelers in Bengaluru are green and yellow. The painted parts of all 2,219 three-wheelers were given another colour by software. **SYNTHETIC**, so only the direction of the change counts:

| | Found, 7n | Found, 7s |
|---|---|---|
| As photographed | 0.826 | 0.879 |
| Painted yellow | 0.836 | 0.896 |
| Painted green | 0.779 | 0.824 |
| Painted blue | 0.643 | 0.773 |
| **Painted red** | **0.579** | **0.725** |
| Whole picture grey | 0.497 | 0.647 |

- Yellow loses nothing, so the painting itself does not explain the fall.
- Red ones are mostly not found at all, or called cars. The larger model depends on colour less.
- Real red three-wheelers may do better or worse. Their shape and equipment differ too.

**In Sri Lanka**, note the colour of each three-wheeler in the test set and compare. The Indian AP50 of 0.87 to 0.90 must not be expected there.

## Does blurring number plates change the result?

Little. A patch where a plate would be was made unreadable on **every** vehicle, which is more than real blurring does (**SYNTHETIC**):

| | mAP50 before | After | Largest change of one type |
|---|---|---|---|
| 7n | 0.725 | 0.717 | Bicycle, -0.031 |
| 7s | 0.764 | 0.748 | Bicycle, -0.061 |

Cars and three-wheelers did not change by more than 0.003. Bicycles lost most, because the patch covers part of the rider or frame, where a bicycle has no plate. So: mark tightly, and only what can be read.

## Does "70% sure" mean right in 70 of 100 cases?

**No. All three models are right more often than they say**, on the same Indian validation pictures ([record](../evidence/phase-12-confidence.json), Phase 12). "Right" means the correct type and an overlap of at least 0.5.

| The model says | YOLO26n is right | `roadlens7n` | `roadlens7s` |
|---|---|---|---|
| 0.25 to 0.4 | 0.630 | 0.364 | 0.326 |
| 0.5 to 0.6 | 0.821 | 0.653 | 0.588 |
| 0.7 to 0.8 | 0.960 | 0.884 | 0.838 |
| 0.9 and more | 0.984 | 0.986 | 0.978 |
| **Average gap between said and right** | **0.254** | **0.089** | **0.056** |

- **The same number means something different in each model**, so one confidence limit does not treat them alike. YOLO26n is the most cautious.
- YOLO26n is judged on the five types that it knows only, so its column is not a comparison of quality.
- Vans are the least reliable type of `roadlens7s`: gap 0.180, right in 0.551 of 147 detections.
- This counts only what was found. It says nothing about missed vehicles.
- **Sri Lanka: UNVALIDATED.** The confidence limit was not changed.

## If training data becomes available

Not done in this phase: there are no separate Sri Lankan training and validation places, and the Indian test set must not guide tuning. In this order:

1. Local pictures of small vans and of three-wheelers in many colours, from places outside the test set.
2. Stronger change of hue in training. It is 1.5% now, which hardly changes a colour.
3. More frequent use of pictures with vans and bicycles.
4. At least three training runs with different seeds, under new names. `roadlens7n` and `roadlens7s` stay as they are.

Choices are made on validation places only.
