# Model comparison

**BLOCKED: no comparison on Sri Lankan roads exists**, because there is no footage. This is what is known, with its origin. Full tables: [model card](../MODEL_CARD.md).

| | Pretrained YOLO26n | `roadlens7n` | `roadlens7s` | Measured on |
|---|---|---|---|---|
| Types it can name | 5 | 7 | 7 | |
| mAP50, five shared types | 0.451 | 0.768 | 0.811 | India, test |
| mAP50, seven types | cannot do it | 0.734 | 0.773 | India, test |
| Van AP50 | cannot do it | 0.475 | 0.503 | India, test |
| Three-wheeler AP50 | cannot do it | 0.866 | 0.900 | India, test |
| Crossings matched of 140, as filmed | 138 | 139 | 140 | Europe, labels unchecked |
| Vans called vans | 0 of 14 | 0 of 14 | 0 of 14 | Europe, labels unchecked |
| Three-wheelers found when painted red | cannot do it | 0.579, from 0.826 | 0.725, from 0.879 | India, validation, **synthetic paint** |
| CPU time, 95th percentile, Phase 08 | 27.9 ms | 25.7 ms | 59.4 ms | Development laptop |
| The same, Phase 12, three rounds | 29.8 ms | 30.7 ms | 64.9 ms | [Development laptop](../BENCHMARKS.md#the-three-models-side-by-side-phase-12) |
| Clip from decoding to counting, frames a second | 20 to 21 | 20 to 21 | 12 | Development laptop, CPU |
| File | 5.5 MB | 5.4 MB | 20.3 MB | |
| Stability over training runs | does not apply | unknown: one run | unknown: one run | |
| **Sri Lanka, any score** | **none** | **none** | **none** | |

**Reading it:** the trained models are clearly better in the city they were trained for. Two weaknesses, small vans and unusual colours, concern exactly what may differ in Sri Lanka. A higher AP50 in India is no reason to use them there.
