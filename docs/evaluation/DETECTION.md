# Detection evaluation

**Sri Lanka: UNVALIDATED.** The only measured results are from Bengaluru, India: see the [model card](../MODEL_CARD.md#results-on-the-test-set).

## How it will be measured

```powershell
python ml/evaluation/evaluate_recordings.py detection lk-pilot-v1 yolo26n-v8.4.0 roadlens7n roadlens7s --split test --final "first measurement" --output docs/evidence/lk-pilot-detection.json
```

| | Fixed before any result |
|---|---|
| Input and confidence | 640 px and 0.25, as the server uses |
| Scores | Precision, recall, F1, AP50, AP50-95, wrong and missed detections for each type; confusion matrix; precision-recall curves |
| Pretrained model | Scored on the five types it knows. Vans and three-wheelers count neither for nor against it, and it gets **no score** for them |
| Divided by | Type, place, light, weather, density (up to 9, 10 to 19, 20 or more vehicles in a picture), hidden or not, cut by the edge, and size |
| Uncertainty | 95% interval by resampling places, never pictures; also each place alone, and the mean without each place. Below 10 places the report warns that **the true uncertainty is larger than the interval** |
| Too few | Types with fewer than 100 vehicles are listed as not judged |

The first measurement is of the pretrained model, which is the approved one. The pilot cannot show that seven types are usable.
