# Annotation rules

For anyone drawing boxes for RoadLens. The mapping from other datasets' classes is in
`ml/datasets/taxonomy.py`. Labels are for vehicles only: never record a face, a number plate or a person.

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
- **Too small:** under 12 pixels high in the original picture, use `ignore`.
- **Blurred, dark or rainy:** label what a person can recognise in that one picture, without looking at the next one.
- Pictures without vehicles are kept, with no boxes. They teach the model what is not a vehicle.

## Facts to record for each recording

Place (a code, not an address), camera, date, start time, light (day, dusk, night), weather (dry, rain), written permission.
Without the place, a fair split is impossible.

## Checking

1. A second person labels 10% of the pictures without seeing the first labels.
2. Compare at an overlap of 0.5: report the share of boxes both drew, and Cohen's kappa for the class.
3. Below 0.8 for either, discuss the rules, correct them here, and repeat.
4. Test labels are finished before any model is run on those pictures.

## How UVH-26 differs from these rules

It was labelled by others, under their own rules. Known differences: pickups and light lorries are one class (`LCV`, used as `truck`);
people carriers with three rows are `car`; hidden and cut vehicles are not marked; far vehicles are sometimes missing.
