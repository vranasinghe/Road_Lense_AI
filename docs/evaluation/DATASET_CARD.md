# Dataset card: Sri Lankan road recordings

**Empty. 0 recordings, 0 places, 0 labelled vehicles, 0 marked crossings.** This card is completed when a version is frozen.

| | Planned |
|---|---|
| Purpose | Measure RoadLens on Sri Lankan roads. Not for recognising people or vehicles, and not for enforcement |
| Contents | Videos from fixed roadside cameras, blurred still pictures, and labels made by two people |
| Types | Car, motorcycle, three-wheeler, bus, truck, van, bicycle, and `ignore` |
| Collected by | The project owner, with written permission ([guide](../COLLECTION_GUIDE.md)) |
| Public record | [`recordings.json`](../../ml/datasets/recordings.json): codes, conditions, size, checksum, split. No exact place, no names |
| Not public | Videos, pictures, labels, permissions, places |
| Versions | `recordings.py freeze` writes a manifest with the checksum of every file. A version is never changed |
| Splits | By place, decided by a fixed order before labelling. The first three places are the test set; after that about half are training, a fifth validation, and the rest test |

## What is still needed

| Target | Have | For |
|---|---|---|
| 3 test places | 0 | Pilot, and the approval rule |
| 300 labelled vehicles | 0 | Pilot, and the approval rule |
| 300 marked crossings, in 6 clips and 2 lighting conditions | 0 | Counting requirement |
| 100 of each of seven types | 0 | Judging each type |
| About 10 test places | 0 | A trustworthy interval |
| Separate training and validation places | 0 | Any improvement of a model |

## Looked for and not used

No openly licensed video of Sri Lankan traffic from a fixed camera was found on 2026-12-29: a search of Wikimedia Commons for videos of Colombo showed none of roads. A
[Roboflow collection](https://universe.roboflow.com/thamindu/sri-lanka-vehicle) with Sri Lankan types exists, but its licence, origin and camera could not be read, so it is not used. Nothing was downloaded.

## Known limits before it starts

- The owner chooses the places, so they are not a random sample of Sri Lankan roads.
- One season and few cameras. Night and rain come later and are reported apart.
- With three places, a result can reveal a problem but cannot prove a level of accuracy.
