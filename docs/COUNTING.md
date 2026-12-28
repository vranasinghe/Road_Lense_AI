# How counting works

Code: `backend/app/analytics/`, mainly its `counting/` folder. The decision is recorded in
[0007](adr/0007-count-once-per-line.md).

> **Accuracy on real traffic is unvalidated.** No labelled footage exists yet. The figures below come
> from simulation and show how the logic behaves, not how accurate it is on a road.

## Where a vehicle is

The vehicle's position is its **ground point**: the bottom centre of its box, kept inside the picture. It
is close to where the vehicle touches the road, so tall vehicles do not cross early.

Coordinates run from 0 to 1, from the top left. Before measuring distance, x is multiplied by the
picture's aspect ratio *r* (width / height). One unit is then one picture height in every direction.

## Which side of the line

For a line from *a* to *b* and a ground point *p*:

```text
dx = (b.x - a.x) * r        dy = b.y - a.y
d  = (dx * (p.y - a.y) - dy * (p.x - a.x) * r) / sqrt(dx² + dy²)
```

*d* is the distance from the infinite line. It is positive on the right of *a* to *b* as seen on screen.
**Direction A (forward)** goes from left to right of the line, so from negative to positive. **Direction B
(reverse)** is the other way. Swapping the ends swaps the directions.

## When a crossing counts

Two things must be true:

1. **It was clearly on one side, and is now clearly on the other.** "Clearly" means |*d*| is more than the
   dead band, 0.01 of the picture height by default (`ROADLENS_COUNTING_DEAD_BAND`).
2. **It passed between the ends.** Between the two frames where *d* changed sign (from *d₀* to *d₁*), the
   path is taken as straight. It meets the line at the fraction *d₀ / (d₀ − d₁)* of the way. That point
   must lie between *a* and *b*.

Both checks remember earlier frames, so a vehicle may take many frames to pass through the dead band.

| Case | Result |
|---|---|
| Stops or shakes on the line, then goes on | Counts once, when clearly past it |
| Touches the line and goes back | No count |
| Moves along the line | No count |
| Passes beyond an end of the line | No count. Its new side is remembered |
| First seen on the line | No count, because nobody saw which side it came from |
| Moves far between two frames | Counts, using the straight path between them |
| Exactly on the line | Keeps the side it had |
| Hidden for up to 2 s with the same ID | Counts if it reappears on the other side |
| Not seen for more than 2 s | Its earlier side is forgotten, so no guess is made |
| Turns back and crosses again | No second count for that ID on that line |
| Leaves and returns with a new ID | Counts again |
| Crosses two lines | Counts once on each, so the overall total rises by two |
| Repeated or older frame | Ignored |
| Picture changes shape, such as a turned phone | Earlier sides are forgotten |

The crossing gets the time of the frame that confirmed it, so past minutes never change.

## Vehicle type

Each sighting of a track adds its confidence to that type's score. At the crossing, the highest score
wins; a tie goes to a fixed order (bicycle, car, motorcycle, bus, truck). Every crossing therefore has
exactly one of the five types, and there is no "unknown".

The winner's share of the score is the **class share**. Below 0.6 the crossing is added to
`uncertain_types`. That says the *type* is unclear. It says nothing about whether the crossing happened.

## Totals and minutes

- A **counting period** starts when lines are saved or counts are reset. All totals belong to one period.
- Minute 0 starts at the period's first frame, in capture time.
- Time between two frames is observed if the gap is at most 2 s, and is split at minute boundaries.
  Minutes with no observation are missing, not zero.
- **Flow** is crossings divided by observed time over the latest five minutes. It appears after 60 s.
- Total = sum of directions = sum of types = sum of minutes plus `earlier_crossings`. A test checks this
  after each of 40,000 random frames.

## Changing lines during a session

A draft line stays in the browser and counts nothing. The saved setup goes on counting until the new one
is saved. Saving, removing or resetting returns all totals to zero, because old and new totals would
describe different things. The tracker keeps its IDs. A vehicle already past the new line is not counted.

## Memory

A track is forgotten 10 s after it was last seen, with at most 2,000 kept. The tracker itself forgets a
hidden vehicle after about 1 s, so no known ID can return later. At most 1,440 minutes are kept. No list
of crossing events is stored anywhere.

## Simulated faults

**SYNTHETIC.** `ml/evaluation/simulate_counting.py` sends scripted boxes for 400 vehicles in four lanes through
the real tracker and counter. Boxes shake by 1% of their size unless stated. "Clean" is 15 FPS.

| Case | Precision | Recall | False counts | Missed | IDs per vehicle |
|---|---|---|---|---|---|
| Clean, no shake | 1.000 | 0.993 | 0 | 3 | 1.11 |
| Clean | 1.000 | 0.993 | 0 | 3 | 1.10 |
| Jitter 5% | 1.000 | 0.988 | 0 | 5 | 1.12 |
| Jitter 5%, no dead band | 1.000 | 0.988 | 0 | 5 | 1.12 |
| 20% missed | 1.000 | 0.978 | 0 | 9 | 1.19 |
| 40% missed | 1.000 | 0.887 | 0 | 45 | 1.38 |
| 60% missed | 1.000 | 0.610 | 0 | 156 | 1.48 |
| Half hidden at the line | 0.997 | 0.785 | 1 | 86 | 1.23 |
| 30 FPS | 1.000 | 1.000 | 0 | 0 | 1.05 |
| 20 FPS | 1.000 | 1.000 | 0 | 0 | 1.04 |
| 12 FPS | 1.000 | 0.950 | 0 | 20 | 1.17 |
| 10 FPS | 1.000 | 0.880 | 0 | 48 | 1.14 |
| 8 FPS | 1.000 | 0.728 | 0 | 109 | 1.05 |
| 5 FPS | 1.000 | 0.310 | 0 | 276 | 0.58 |
| 2 FPS | 1.000 | 0.010 | 0 | 396 | 0.04 |
| 5 FPS, 20% missed | 1.000 | 0.205 | 0 | 318 | 0.63 |
| Dead band 0.03 | 1.000 | 0.993 | 0 | 3 | 1.10 |

What this shows:

- **Missed vehicles are the main risk, not double counts.** When detections are missed or the frame rate
  is low, the tracker loses the vehicle and gives it a new ID on the other side. A new ID has no known
  origin, so it is not counted.
- **Frame rate matters most.** Simulated vehicles crossed the picture in 1.6 to 6.3 s, with no camera
  perspective. The interface warns below 10 FPS while counting. The CPU reaches 15 FPS in Chrome with one
  session, but **two sessions at once get about 12 each**, and more get less.
- **ID changes are not solved.** They cause the misses above, and one false count in this simulation.

**Vehicles waiting just short of the line.** 100 vehicles shake for 30 s and never cross, so every count
is false:

| Shake | Band 0 | Band 0.01 (default) | Band 0.02 | Band 0.03 |
|---|---|---|---|---|
| 1% | 15 | 0 | 0 | 0 |
| 3% | 34 | 1 | 0 | 0 |
| 5% | 47 | 22 | 1 | 0 |

The default of 0.01 removes nearly all false counts at up to 3% shake, but not at 5%. A larger band
costs little in simulation. It should be set from real footage, not from this table.

## Known limitations

- A line is best placed where vehicles are large, separate and fully visible, away from the picture's
  edges. A vehicle that first appears on or past the line cannot be counted.
- When only part of a vehicle is in view, its box is smaller and its ground point is wrong.
- Boxes that merge when vehicles overlap give one count.
- The camera must stay still. This is not checked.
- Smaller analysis sizes affect type. At 320, the model called the test bus a truck in one direction,
  while counting it correctly.
- COCO classes have no three-wheeler, van or pickup.

## Evaluation on real footage

**Status: UNVALIDATED.** The method is ready; the data is not.

1. **Data:** at least 3 sites, 6 clips and 300 labelled crossings, with permission to use them. Rules are
   in section 6 of the [SRS](SRS.md).
2. **Label** each crossing with time, line, direction and type. The time is when the vehicle's ground
   point passes the line.
3. **Match** with `ml/evaluation/matching.py`: same line, same direction, times at most 1 s apart,
   and each event used once. Events are paired in time order, which gives the most matches possible.
4. **Report** per site and overall:

| Measure | Definition | Target |
|---|---|---|
| Precision | Matched / counted | At least 0.90 |
| Recall | Matched / labelled | At least 0.90 |
| F1 | 2 × matched / (counted + labelled) | Report |
| Count error | \|counted − labelled\| / labelled | At most 10% |
| Type accuracy | Same type / matched | Report, with a confusion matrix |
| Direction accuracy | Same direction / matched when direction is ignored | Report |
| False positives, false negatives | Unmatched counted, unmatched labelled | Report |

Synthetic results must never be used in this table. The command that runs clips through the pipeline and
produces it belongs to the evaluation phase.
