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
| Splits | By place, decided by a fixed order before labelling. The first ten places are the test set; later ones go to training and validation first, until about half are training, a fifth validation, and the rest test |

## What is still needed

| Target | Have | For |
|---|---|---|
| 3 test places | 0 | Pilot, and the approval rule |
| 300 labelled vehicles | 0 | Pilot, and the approval rule |
| 300 marked crossings, in 6 clips and 2 lighting conditions | 0 | Counting requirement |
| 100 of each of seven types | 0 | Judging each type |
| About 10 test places | 0 | A trustworthy interval |
| Separate training and validation places | 0 | Any improvement of a model |

## Before a version is frozen

`python ml/datasets/recordings.py report --output quality.json` lists every recording, every problem, and what the pilot still lacks. With an empty register it says only that there is nothing. Freezing stops when:

| Problem | Since |
|---|---|
| A video, picture or label changed; a place is in two splits; labels not agreed by two people | Phase 11 |
| **Two test places look like one road.** Before, only places in different splits were compared, so one road could have counted as the three that a result needs | Phase 12 |
| Labels do not fit the pictures: some missing, some unknown, or another size | Phase 12 |
| A crossing or track lies outside the video, or on a line that does not exist | Phase 12 |
| The permission document is not in `private/`, or faces and plates were not dealt with | Phase 12 |

## Looked for and not used

On 2026-12-30 the owner's video, download, desktop, document and OneDrive folders were searched by file name only: no traffic recording was found. A file with another name could have been missed.

No openly licensed video of Sri Lankan traffic from a fixed camera was found on 2026-12-29: a search of Wikimedia Commons for videos of Colombo showed none of roads. A
[Roboflow collection](https://universe.roboflow.com/thamindu/sri-lanka-vehicle) with Sri Lankan types exists, but its licence, origin and camera could not be read, so it is not used. Nothing was downloaded.

## Known limits before it starts

- The owner chooses the places, so they are not a random sample of Sri Lankan roads.
- One season and few cameras. Night and rain come later and are reported apart.
- With three places, a result can reveal a problem but cannot prove a level of accuracy.
