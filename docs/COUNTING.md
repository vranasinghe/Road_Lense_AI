# How counting works

Code: `backend/app/analytics/`, mainly its `counting/` folder. The decisions are recorded in
[0007](adr/0007-count-once-per-line.md) and [0009](adr/0009-regions-and-numbered-crossings.md).

> **Accuracy on real traffic is unvalidated.** Counts were compared with labels on five short road clips,
> which is too little to state an accuracy. See [Real clips](#real-clips).

## Where a vehicle is

The vehicle's position is its **ground point**: the bottom centre of the tracker's smoothed box, kept inside the
picture. The box shown on screen is the model's own, which can differ a little. The ground point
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

A third applies when regions are drawn: **the place where the path meets the line is inside a region.**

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
| Crosses the line outside every region | No count. Its new side is remembered |
| Repeated or older frame | Ignored |
| Picture changes shape, such as a turned phone | Earlier sides are forgotten |

The crossing gets the capture time of the frame that confirmed it, so past minutes never change.

### Turning back

**One ID counts once per line, for as long as it is remembered.** A vehicle that crosses, turns round and
crosses back adds one crossing, in its first direction. This keeps shaking boxes from becoming traffic, at
the cost of missing real U-turns over the line. Draw a second line to count vehicles that come back. A
vehicle that turns before it is clearly past the line adds nothing.

## Regions

Up to four polygons of 3 to 12 points limit what is measured. Without any, the whole picture is used; with
several, a vehicle may be in any of them.

- The ground point decides, not the box. A point on an edge is inside.
- Everything is still tracked, so an ID survives a short trip outside. Vehicles outside are shown faded.
- Outside vehicles are left out of crossings, *inside the region*, and the average and largest number of
  vehicles per minute.
- Points are stored from 0 to 1, so a region stays in place at any display size or resolution.
- A polygon is refused if its edges cross or touch, or if it covers less than 0.2% of the picture. A line
  outside every region is refused, because it could never count.

## Numbered crossings

Crossings are numbered 1, 2, 3 and so on within a counting period. `event_id` is
`session:revision:number`, so it is unique and holds no vehicle ID. The totals accept only a number higher
than the last one, so an event delivered twice changes nothing, and no list of past events is needed.

The browser never adds events up. It shows the totals the server sends, so a repeated, lost or late message
cannot change a count.

## Vehicle type

Each sighting of a track adds its confidence to that type's score. At the crossing, the highest score
wins; a tie goes to a fixed order (bicycle, car, motorcycle, bus, truck, three-wheeler, van). Every crossing therefore has
exactly one type that the running model knows, and there is no "unknown".

The winner's share of the score is the **class share**. Below 0.6 the crossing is added to
`uncertain_types`. That says the *type* is unclear. It says nothing about whether the crossing happened.

## Totals and minutes

- A **counting period** starts when lines are saved or counts are reset. All totals belong to one period.
- Minute 0 starts at the period's first frame, in capture time.
- Time between two frames is observed if the gap is at most 2 s, and is split at minute boundaries.
  Minutes with no observation are missing, not zero.
- **Last 60 s** is crossings per minute of observed time over the latest 60 s. **Flow** is the same per hour
  over the latest five minutes. Both appear after 60 s of observation. *Last 60 s* also needs 30 observed
  seconds inside its window, so it disappears after a long interruption.
- Both windows end at the newest frame and move in steps of one second. Time is always capture time, so slow
  processing or a late network does not change them.
- **Session time** runs from start to stop. **Time counted** is the observed time of the period.
- Total = sum of directions = sum of types = sum of minutes plus `earlier_crossings`. A test checks this
  after each of 40,000 random frames.

## Changing lines or regions during a session

A draft stays in the browser and counts nothing. The saved setup goes on counting until the new one
is saved. Saving, removing or resetting returns all totals to zero, because old and new totals would
describe different things. The tracker keeps its IDs. A vehicle already past the new line is not counted.

## Memory

A track is forgotten 10 s after it was last seen, with at most 2,000 kept. The tracker itself forgets a
hidden vehicle after about 1 s, so no known ID can return later. At most 1,440 minutes are kept. No list
of crossing events is stored anywhere.

## Real clips

Five openly licensed clips from four places, 169 s in all, listed in `ml/evaluation/clips.json`. They hold
140 labelled crossings. `ml/evaluation/evaluate_clips.py` sends them through the same detector, tracker and
counter as live video.

**Read these limits first:**

- The labels were made by the AI assistant that wrote this code, from still images, before the counter was
  run on any clip. They have not been changed since. **No person has checked them.**
- The [method below](#evaluation-on-real-footage) needs 3 sites, 6 clips and 300 crossings. This is less, all in daylight and
  dry weather, and mostly motorways seen from a bridge.
- No setting was tuned on these clips. Lines were placed where vehicles are clear, as a careful user would.

| Size | Frame rate | Counted | Matched of 140 | Missed | False | Precision | Recall |
|---|---|---|---|---|---|---|---|
| 640 | As filmed (25 to 30) | 140 | 138 | 2 | 2 | 0.986 | 0.986 |
| 640 | **15** | 134 | 132 | 8 | 2 | 0.985 | 0.943 |
| 640 | 10 | 123 | 122 | 18 | 1 | 0.992 | 0.871 |
| 640 | 5 | 61 | 59 | 81 | 2 | 0.967 | 0.421 |
| 960 | As filmed | 140 | 139 | 1 | 1 | 0.993 | 0.993 |
| 960 | 15 | 139 | 137 | 3 | 2 | 0.986 | 0.979 |
| 1280 | As filmed | 141 | 138 | 2 | 3 | 0.979 | 0.986 |
| 1280 | 15 | 137 | 136 | 4 | 1 | 0.993 | 0.971 |

**The rows at 15 are the closest to live use**, where a laptop CPU gives about 15 frames a second in Chrome.
Live mode has no size above 640. The table comes from a GPU. On the CPU, at 640, everything was the same except
one more match at 15.

Evidence: [`phase-04-clips-gpu.json`](evidence/phase-04-clips-gpu.json) and
[`phase-04-clips-cpu.json`](evidence/phase-04-clips-cpu.json).

| Clip at 640 | As filmed | At 15 | At 10 | At 5 |
|---|---|---|---|---|
| Lysaker, dense motorway | 44 of 46 | 44 | 40 | 19 |
| Berlin 1 | 28 of 28 | 28 | 27 | 21 |
| Berlin 2 | 14 of 14 | 14 | 14 | 11 |
| Bischofsheim, junction from the side | 16 of 16 | 16 | 16 | 3 |
| Vestfold, fast and close | 36 of 36 | 30 | 25 | 5 |

**With a region** around the nearer side of the Lysaker motorway, 20 of its 21 crossings matched, with 1 false. The
other carriageway added nothing.

**Type**, at 640 as filmed, without vans: 120 of 124 matched crossings had the right type. Two of six trucks
were called buses. The model has no van class: 13 of 14 vans were called cars and one a truck.

What went wrong at 640 as filmed, all in the Lysaker clip:

| Error | Cause |
|---|---|
| Car missed at 9 s | Hidden by a lamp post just before the line, then given a new ID beyond it |
| Motorcycle missed at 1.5 s | The model did not detect it at 640. It did at 960 |
| False car at 12.3 s | A trailer, counted as a second vehicle |
| False bus at 17.7 s | A bus on a side road behind a wall passed the line's end. The region above leaves it out |

At 960, one car was missed while another car passed in front of it at the Bischofsheim junction. At 15 frames a second, all six
Vestfold misses were vehicles driving away in the near lane, which move furthest between two frames.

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
- The real clips agree on the main point: errors grow quickly below about 15 frames a second.

**Vehicles waiting just short of the line.** 100 vehicles shake for 30 s and never cross, so every count
is false:

| Shake | Band 0 | Band 0.01 (default) | Band 0.02 | Band 0.03 |
|---|---|---|---|---|
| 1% | 15 | 0 | 0 | 0 |
| 3% | 34 | 1 | 0 | 0 |
| 5% | 47 | 22 | 1 | 0 |

The default of 0.01 removes nearly all false counts at up to 3% shake, but not at 5%. A larger band
costs little in simulation. It should be set from real footage, not from this table.

## ID changes and hidden vehicles

An ID is a guess that a box in one frame is the same vehicle as a box in the last one. It fails when:

| Situation | Effect on the count |
|---|---|
| Hidden for over about 1 s | New ID. **Missed** if the line was passed while hidden |
| Moves further than its own box between frames | New ID or none. **Missed**, mostly close to the camera and at low frame rates |
| New ID after crossing | Not counted again, because it starts on the far side |
| New ID while still in front of the line | Counted once, by the new ID |
| Two vehicles swap IDs near the line | Totals usually stay right; direction or type can be wrong |
| ID moves to another vehicle that is about to cross after the first one did | **Missed**, because that ID has already counted |
| Vehicle goes back and crosses again with a new ID | **Counted twice** |

The tracker compares positions only. It does not recognise a vehicle by its looks, which also means it stores
nothing that could identify one.

## Known limitations

- A line is best placed where vehicles are large, separate and fully visible, away from the picture's
  edges. A vehicle that first appears on or past the line cannot be counted.
- When only part of a vehicle is in view, its box is smaller and its ground point is wrong.
- Boxes that merge when vehicles overlap give one count.
- The camera must stay still. This is not checked.
- Smaller analysis sizes affect type. At 320, the model called the test bus a truck in one direction,
  while counting it correctly.
- The pretrained model has no three-wheeler, van or pickup class.

## Evaluation on real footage

**Status: UNVALIDATED.** The method and the command are ready. The [five clips](#real-clips) are fewer than it
requires, and a person has not checked their labels.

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

Synthetic results must never be used in this table. `ml/evaluation/evaluate_clips.py` runs the clips and lists
every missed and false crossing with its time, so each can be looked up in the video.
