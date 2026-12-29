# Tracking evaluation

**UNVALIDATED: no clip with labelled vehicle numbers exists, from any country.** RoadLens has never claimed a tracking accuracy.

## How it will be measured

```powershell
python ml/evaluation/evaluate_recordings.py tracking lk-pilot-v1 yolo26n-v8.4.0 --split test --final "first measurement" --output docs/evidence/lk-pilot-tracking.json
```

| Score | Question |
|---|---|
| HOTA | How well are vehicles found and followed together? Given with its two parts, so that poor detection is not mistaken for poor tracking |
| IDF1 | For how long does a vehicle keep the right number? |
| Identity switches, broken tracks | How often does it get a new number, or disappear for a while? |
| Precision, recall, MOTA | How many boxes are right? |

- The scores are given for each clip, without an average. Types are ignored: naming a vehicle is part of detection.
- Clips are chosen for crossing paths, hidden vehicles, dense traffic and several types ([rules](../ANNOTATION.md#tracks)).

**Checked:** on 200 random sequences, all eleven scores were the same as those of the metric authors' own program,
[TrackEval](https://github.com/JonathonLuiten/TrackEval). That shows the calculation is right. It says nothing about RoadLens' tracker.
