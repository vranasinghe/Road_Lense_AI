# Annotation rules

For anyone drawing boxes for RoadLens. The mapping from other datasets' classes is in
`ml/datasets/taxonomy.py`. Labels are for vehicles only. Faces and number plates are marked for one purpose: to blur them.

## Classes

Choose by **what the vehicle was built as**, not by what it carries or how it is used.

| Class | Includes | Does not include |
|---|---|---|
| `car` | Hatchback, saloon, estate, SUV, jeep, people carrier with a bonnet, taxi of these shapes | Van with a flat front |
| `motorcycle` | Motorbike, scooter, moped, with its riders and load | Anything with three wheels |
| `three_wheeler` | Motor three-wheeler (tuk-tuk, auto-rickshaw), for people or goods | Pedal rickshaw: `ignore` |
| `bus` | Bus, coach, school bus, minibus with a passenger door beside the driver (such as a Coaster) | Passenger van |
| `truck` | Lorry, tipper, tanker, container lorry, light lorry, pickup, single cab or double cab | Closed van |
| `van` | One-box or nearly one-box vehicle with side windows or closed sides (such as HiAce, Caravan, Every, Omni) | Minibus, people carrier with a bonnet |
| `bicycle` | Pedal cycle or electric bicycle with pedals, with its rider | Cycle being carried on another vehicle |
| `ignore` | A vehicle that is none of these (tractor, two-wheel tractor, digger, pedal rickshaw, animal cart), or whose type cannot be told | |

`ignore` boxes are left out of training. In an evaluation, a detection on one counts neither for nor against the model.

## Difficult pairs

| Doubt | Rule |
|---|---|
| Van or bus | Seats for more than about 15, or a separate passenger door at the front: `bus` |
| Van or car | A bonnet clearly longer than the wheel: `car`. Otherwise `van` |
| Van or truck | Load space joined to the cab in one body: `van`. Separate box or open tray: `truck` |
| Passenger or goods van | Both `van`. Windows and use do not matter |
| Small van (Every, Omni, Eeco) | `van`, although it is no longer than a car: flat front, high straight roof, sliding door |
| Small three-wheeled goods carrier | `three_wheeler` |
| Motorbike or bicycle | Engine, footrests or a wide seat: `motorcycle`. If it cannot be told: `ignore` |
| Any other doubt after 10 seconds | `ignore`, never a guess |

## Drawing the box

- Tight around every **visible** part, including mirrors, riders and load; not shadows, reflections or aerials.
- **Partly hidden:** box only what can be seen, and do not guess the rest. Label it if at least a quarter is visible.
  Mark it `occluded` if more than 30% is hidden.
- **Cut by the picture's edge:** box the visible part and mark it `truncated`. Leave it out if under a quarter is inside.
- **One box for each vehicle**, even in a dense queue. Never one box for a group.
- **Trailer:** one box together with the vehicle that pulls it. A vehicle carried on a lorry is not labelled.
- **Parked vehicles** are labelled like moving ones.
- **Overlapping vehicles:** each gets its own box, and boxes may overlap. Mark the farther one `occluded` if more than 30% of it is hidden.
- **Too small:** under 12 pixels high in the original picture, use `ignore`.
- **Blurred, dark or rainy:** label what a person can recognise in that one picture, without looking at the next one.
- Pictures without vehicles are kept, with no boxes. They teach the model what is not a vehicle.

## Facts to record for each recording

Place (a code, not an address), camera, date, start time, light (day, dusk, night), weather (dry, rain), written permission.
Without the place, a fair split is impossible.

## Three separate jobs

They answer different questions, so they are done separately, and one is never derived from another.

| Job | Answers | Tool | Result |
|---|---|---|---|
| Boxes in still pictures | Is every vehicle found and named? | [CVAT](https://docs.cvat.ai/) on your own computer | `boxes-<person>.xml`, "CVAT for images 1.1" |
| Crossings in the video | Is every crossing counted? | [`ml/tools/crossings.html`](../ml/tools/crossings.html), opened in a browser | `crossings-<person>.tsv` |
| Tracks through short clips | Does a vehicle keep its number? | CVAT, in track mode | `tracks-<person>.xml`, "CVAT for video 1.1" |

**In CVAT**, create the seven classes, `ignore`, and `private`, spelled as above. Give every vehicle class a checkbox attribute `truncated`. CVAT has its own mark for `occluded`.
**Draw upright rectangles only.** Turned boxes, polygons and other shapes are refused. For tracks, make the task with **every** picture (no frame step), and mark a clip instead of leaving pictures out.
These files were tried with a real CVAT 2.87.0 ([what was checked](evaluation/CVAT.md)).
**Never use its automatic labelling.** For test pictures, no box may come from any model, not even as a first draft.

### Crossings

- Watch at half speed. Stop when the **bottom** of the vehicle meets the line, and step picture by picture if needed.
- **Direction A** (`forward`) goes from the left to the right side of the line, seen from its start to its end; **B** (`reverse`) is the other way. Try it with one vehicle first.
- Only real crossings between the ends of the line. A vehicle that touches the line and goes back is none.
- One that turns and crosses again is marked twice. RoadLens counts it once by design, so this shows the cost of that rule.
- If the type cannot be told, use `ignore`: a count there is neither right nor wrong.
- Enter the part of the video that was marked completely as `crossings_marked` in the register, in seconds. Outside it, nothing is compared.

### Tracks

- Three to six clips of about one minute, chosen by watching, before any model has run on them: dense traffic, vehicles that hide each other, several types.
- One number for one vehicle from the first to the last picture in which it is seen, **also after it was hidden**. While it is fully hidden, use `outside`.
- Every vehicle in the picture, also parked and distant ones; those that are too small are `ignore`.

## Order of work

1. **Extract** pictures: `python ml/datasets/frames.py extract lk-p01-a --every 4`. Pictures in which nothing moved are left out.
2. **Mark what is private.** The owner opens them in CVAT and draws `private` over each face and each number plate that can be read, tight around it. Export as `private.xml`.
3. **Blur:** `python ml/datasets/frames.py blur lk-p01-a --marks data/recordings/labels/lk-p01-a/private.xml`. Look at the result: a vehicle with more than 15% covered needs a tighter mark. Then set `privacy` in the register to `blurred`, or to `nothing to blur`.
4. **Two people label on their own.** They do not see each other's work or talk about pictures until both have finished.
5. **Compare them**, for each recording and each job:

   ```powershell
   python ml/evaluation/agreement.py boxes boxes-ab.xml boxes-cd.xml --output agreement-boxes.json
   ```

6. **Decide the differences.** The file lists every one. A third person looks at each picture and decides, or chooses `ignore`. Save as `boxes-final.xml`, `crossings-final.tsv` or `tracks-final.xml`.
7. **Freeze:** set the labels to `final` in the register and run `python ml/datasets/recordings.py freeze lk-pilot-v1`. From then on, any change to a video, picture, label, line or split stops the evaluation.

## How much agreement is needed

| Job | Measured | At least |
|---|---|---|
| Boxes | Share drawn by both, at an overlap of 0.5; Cohen's kappa for the class | 0.8 each |
| Crossings | Share seen by both within 1 s; same direction; kappa for the class | 0.8 each |
| Tracks | IDF1 of one person against the other | 0.8 |
| Congestion levels | Cohen's kappa, as in the [requirements](SRS.md#6-evaluation-methodology); also with squared weights, because the levels have an order | 0.6 |

- **Below the limit:** discuss the rules, correct this page, and label again. Do not repair single labels until the number fits.
- **Test set:** two people label everything. **Training and validation:** a second person labels 10%.
- Report the agreement before the third person's decisions, together with every class that was often confused. A model cannot be measured more finely than people agree.

## How UVH-26 differs from these rules

It was labelled by others, under their own rules. Known differences: pickups and light lorries are one class (`LCV`, used as `truck`);
people carriers with three rows are `car`; hidden and cut vehicles are not marked; far vehicles are sometimes missing.
