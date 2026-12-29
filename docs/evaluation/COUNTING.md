# Counting evaluation

**Sri Lanka: UNVALIDATED.** What is known comes from five European clips: 138 of 140 crossings matched as filmed, 132 of 140 at 15 pictures a second, with labels that no person has checked ([details](../COUNTING.md#real-clips)).

## How it will be measured

```powershell
python ml/evaluation/evaluate_recordings.py counting lk-pilot-v1 yolo26n-v8.4.0 --split test --final "first measurement" --output docs/evidence/lk-pilot-counting.json
```

| | Fixed before any result |
|---|---|
| A match | Same line, same direction, at most 1 s apart, each crossing used once, within one recording |
| **Requirement** | Precision and recall at least **0.90**, total wrong by at most **10%**, type at the crossing with macro F1 of at least **0.75** for types with 30 or more examples. On at least 300 crossings from 3 places, 6 clips and 2 lighting conditions. Unchanged since [Phase 00](../SRS.md#6-evaluation-methodology) |
| Pretrained model | It cannot name vans and three-wheelers, so with 30 or more of them it will probably miss the limit for type, even if every crossing is counted. That is a true weakness and is reported, not excused |
| Uncertainty | 95% intervals by resampling clips, with a warning below 10 clips |
| Also reported | F1, error of the total, direction, error for each type, vehicles counted twice, missed crossings; each place, light and recording alone |
| Speeds | As filmed, and at 15 pictures a second, which is what a visitor's session reaches. **The second one is what visitors get** |
| Unclear vehicles | A count on a crossing marked `ignore` is neither right nor wrong |

A count can be right while two mistakes cancel each other out, so precision and recall decide, not the total alone.

**The first weekend (three daytime videos) cannot meet the requirement**, whatever the scores are: it needs 6 clips and a second lighting condition. Its purpose is an early answer.
