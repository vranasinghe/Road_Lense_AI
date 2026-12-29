# Traffic conditions

How RoadLens turns tracked vehicles into measurements, a congestion level, a speed, data-quality notes and alerts.
Counting has its own guide: [COUNTING.md](COUNTING.md).

> **Nothing here has been validated on real traffic.** The formulas are tested; the settings are reasoned, not fitted.
> The interface says "estimate" and the API sends `"validated": false`.

## Picture or road

| Measured in the picture | Measured on the road |
|---|---|
| Vehicles in the region, share covered, relative motion, standing share, time in the region, queue | Average speed, only with a distance that somebody measured |
| Compare only with the same camera in the same position | Comparable, within the error of the calibration |

The left column is never converted into metres, density or km/h.

## Measurements

Taken twice a second, for vehicles whose ground point is inside the regions (or the whole picture without one).

| Name | Formula |
|---|---|
| Flow by direction | Crossings in that direction ÷ observed hours, over the latest 5 minutes, after 60 s |
| Type distribution, crossings in 60 s | Shares and sums of the counted crossings; see [COUNTING.md](COUNTING.md) |
| Vehicles now | Tracked vehicles in the region |
| **Share covered** (`occupancy`) | Cells of a 128 x 72 grid inside the regions that at least one box covers ÷ all cells inside. **A cell under two boxes counts once** |
| **Relative motion** | Distance the ground point moved over about 1 s ÷ the vehicle's own size on screen, per second. The size is the average of the box's width and height |
| **Standing** | Relative motion under 0.12 for 2 s. It ends above 0.25, so a shaking box does not switch back and forth |
| Standing share | Standing vehicles ÷ vehicles whose motion is known |
| Time in the region | From first to last sighting inside. Median and longest now, and the median of the last 200 that left |
| **Queue** | The largest group of standing vehicles in which each is within 2.5 vehicle sizes of another, and its extent in picture heights |

A vehicle has no known motion for its first half second, or while the left, right or bottom edge cuts its box, because
the box then changes size without the vehicle moving. It is left out rather than guessed.

### Known biases

- **Perspective.** Near vehicles cover far more of the picture. One lorry near the camera can cover more than ten cars
  far away. Dividing motion by vehicle size reduces this for speed, but not fully: a car seen from the front moves
  less across the picture than one seen from the side at the same speed.
- **Height.** A box includes the vehicle's height, so it covers road *behind* the vehicle. The share covered is
  therefore too high at low camera angles, and is not road density.
- **Hidden vehicles.** In a dense queue, vehicles hide each other. They are missing from the counts, and the covered
  share stops rising. **This lowers the estimate exactly when congestion is worst.**
- **Box shape.** A box around a vehicle standing at an angle also covers empty road.
- **Region.** A region that includes pavement or sky lowers the covered share. Results depend on how it is drawn.
- **Time in the region** depends on the region's size, and restarts if a vehicle gets a new ID.

## Congestion

Three factors are averaged over the last 30 s and each is scaled to between 0 and 1:

| Factor | 0 at | 1 at | Weight |
|---|---|---|---|
| Share covered | 5% or less | 50% or more | 30 |
| Standing share | 0% | 80% or more | 40 |
| Slowness, from relative motion | 1.0 sizes per second or more | 0.1 or less | 30 |

```text
support = min(share covered ÷ 10%, average vehicles ÷ 3, 1)
score   = 30 × covered + support × (40 × standing + 30 × slowness)
```

**Support** stops one parked car on an empty road from looking like a jam. The number of vehicles is used only
there: it can weaken a result but never raise the level by itself.

| Score | under 20 | 20 | 40 | 60 | 80 |
|---|---|---|---|---|---|
| Level | Free flow | Light | Moderate | Heavy | Severe |

**Smoothing.** A new level must be 3 points past the threshold and last 5 s.

**Insufficient data** is shown, with the reason, until 15 s of the last 30 were observed, and when no region is drawn,
no vehicle has been seen since the start, fewer than 30% of sightings have a known motion, or a
blocking data problem exists. Observations from before the latest blocking problem are not used.

**Settings** are read at start from `ROADLENS_CONGESTION`, a JSON object. Unknown names and impossible values stop the
server with a message. For example, `{"thresholds": [15, 35, 55, 75], "window_ms": 60000}`. All names are in
`CongestionSettings` in `backend/app/analytics/congestion.py`.

## Average speed

Off until someone enters a distance. The camera must stand still.

1. Draw two counting lines across the same road, one after the other.
2. Enter the distance between them, measured **along the road surface where vehicles drive**: 5 to 500 m.
3. For each vehicle that crosses both, speed = distance ÷ time between the crossings.

Crossing times come from the frames' own capture or file times, and are interpolated between the two frames around the
crossing. Processing time plays no part. Two lines were chosen over a homography because a visitor can measure one
distance, while four surveyed road points are hard to get and easy to get wrong
([decision 0012](adr/0012-explainable-traffic-conditions.md)).

**A calibration is refused** if the distance is outside 5 to 500 m, the lines are the same or missing, they are closer
than 0.05 picture heights, or they would cross even when made longer. The interface removes it when either line is moved.
**The software cannot tell whether the distance is true.**

**A vehicle is left out** if:

| Limit | Reason |
|---|---|
| The gaps between frames could change the travel time by more than 10% | Too little time between the lines for this frame rate |
| The result is under 3 or over 200 km/h | A stopped or wrongly matched vehicle |
| It takes over 5 minutes | It stopped on the way |

**The average is withheld**, with the reason, unless 5 vehicles were measured in the last 5 minutes. It is also withheld if:

- more than 30% were left out for timing. The fastest would be missing, and the average would be too low;
- more than 30% were impossible, which suggests a wrong distance;
- the camera has moved, is moving or cannot be checked, or any blocking data problem exists.

**Likely errors.** The error in the distance carries over in full. Lines that are not at right angles to the road add
error that differs by lane. Tall vehicles, or a box that changes shape between the lines, shift the crossing.
Only average speed is shown, never that of one vehicle. It is not suitable for enforcement.

## Data quality

Judged over the last 10 s.

| Code | When | Effect |
|---|---|---|
| `detection_failing` | At least half of the frames failed, and at least 3 | No level, no speed |
| `insufficient_frames` | Under 2 s or 10 frames | No level, no speed |
| `very_low_fps` | Under 4 frames per second | No level, no speed |
| `camera_moving` | The picture shifted over 2% of its height in a second; lasts 5 s | No level, no speed |
| `camera_moved` | Over 15% away from where the setup was saved, or another view | No level, no speed until it is saved again |
| `camera_drifted` | Over 3% away | No speed; a warning otherwise |
| `camera_unchecked` | Too little still background to tell | No speed; a warning otherwise |
| `low_fps` | Under 10 (the limit is 9.5, so that 10 does not flicker) | Warning |
| `some_detections_failed` | At least 10% of frames failed, and at least 3 | Warning |
| `unstable_detections` | Over 25% of sightings were bridged by the tracker | Warning |
| `not_calibrated`, `no_region` | An optional step has not been done | No speed; no level |

**Stale.** The page marks figures as out of date after 2 s without results. The metrics endpoint sends `age_ms`, and
`stale` after 5 s.

**Camera movement** is found once a second by following background points in a small grey copy of the picture, with
vehicles left out. The copy stays in memory for at most a minute or so and is dropped with the session.

## Alerts

Shown in the page only. The visitor chooses the lowest level (Heavy by default, or off) and how long it must last
(30 s by default; 5 to 600 s).

- One alert per episode, however long it lasts. Its highest level is updated.
- It ends after 15 s below the level, after 60 s without a known level, or when the settings change.
- Congestion that returns within 60 s reopens the same alert.
- A gap in the video restarts the wait. The last 20 alerts are kept, in memory.

## Evaluation

```powershell
uv run python ../ml/evaluation/evaluate_congestion.py --output ../docs/evidence/my-congestion.json
```

Run it from `backend/`, with the road clips downloaded ([development guide](DEVELOPMENT.md)).

**Labels.** Definitions of the five levels and six windows from four real places are in
`ml/evaluation/congestion_labels.json`. They were labelled from still pictures before the estimator ran on those windows, by
the AI assistant that wrote it. One labeller, not checked by a person, all in daylight, none heavy or severe.

**Result** ([evidence](evidence/phase-06-congestion-gpu.json)):

| Clip, seconds | Label | Estimate | Score |
|---|---|---|---|
| lysaker, 0 to 30 | Moderate | Free flow | 10.6 |
| berlin-1, 0 to 18 | Light | Free flow | 9.5 |
| bischofsheim, 0 to 30 | Free flow | Insufficient data | |
| bischofsheim, 30 to 60 | Light | Free flow | 1.7 |
| vestfold, 0 to 30 | Free flow | Free flow | 0.0 |
| vestfold, 30 to 48 | Free flow | Free flow | 0.0 |

**It agreed with 2 of 6 labels.** All three wrong levels were too low, and one window had no level. Six windows
cannot give an accuracy, but the result is not encouraging: dense traffic that keeps moving scores as free flow, because its
relative motion is above 1.0 and boxes cover only a fifth of the region. The settings were **not** changed afterwards.
Fitting them to these six windows would hide the problem instead of solving it.

**Supervised models were not trained.** Logistic Regression, Random Forest and XGBoost are to be compared only once
there are at least 100 windows, 5 places, 15 windows of every level at two or more places, and two independent
labellers. The script checks this and lists what is missing. When there is enough:

- the split is by **place**, so neighbouring windows of one clip can never be in both training and test data;
- scaling and settings are fitted inside each training fold only;
- the rule-based estimate is scored on the same windows, and a simple "always the commonest level" baseline too;
- a model is used only if it beats the rules on places it has never seen.
