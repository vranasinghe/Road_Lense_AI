# Approval decision, Phase 11

**No trained model is approved. `yolo26n-v8.4.0` stays the default**, and both trained models stay experimental until they meet every rule. No limit in [promotion.json](../../ml/evaluation/promotion.json) has changed since Phase 08, and a test fails if one does.

| Rule | Measured on | `roadlens7n` | `roadlens7s` |
|---|---|---|---|
| Better on shared types | Indian test set | PASS | PASS |
| No shared type much worse | Indian test set | PASS | PASS |
| Every type usable | **Sri Lankan test set** | **BLOCKED**: no footage | **BLOCKED**: no footage |
| Fast enough | Reference computer | PASS | PASS |
| Shown in Sri Lanka | Sri Lankan test set | **BLOCKED**: no footage | **BLOCKED**: no footage |

The script counts a missing measurement as failed. It takes a Sri Lankan report with `--sri-lanka`, and refuses one that is not from a frozen test set, not from places in Sri Lanka, or made with another model file.

## Protocol amendment of 2026-12-29

**The rule "every type usable" is now measured on the independent Sri Lankan test set.** Decided by the project owner.

| | Before | After |
|---|---|---|
| Limits | AP50 of at least 0.5 and at least 100 vehicles, for each of seven types | **The same** |
| Measured on | Indian test set | Frozen Sri Lankan test set |

- **Why:** RoadLens is meant for Sri Lanka. The Indian test set has 88 bicycles and cannot grow, so no model could ever have met the rule there.
- **What was known:** no Sri Lankan recording, label or result existed. The Indian results **were** known. There, both models failed this rule: `roadlens7n` for vans (AP50 0.475) and bicycles (0.444, 88 examples), `roadlens7s` for the number of bicycles only.
- **What it does not do:** it approves nothing, and the Indian failures stay in the [model card](../MODEL_CARD.md#approval). Each type now needs 100 vehicles filmed in Sri Lanka.
- **Not changed:** the first two rules still compare with the baseline on Indian pictures. The comparison in Sri Lanka will be reported next to them.
- From now on, no rule changes after a Sri Lankan result has been seen.
