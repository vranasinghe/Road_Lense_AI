# Approval decision

State after Phase 12, 2026-12-30.

**No trained model is approved. `yolo26n-v8.4.0` stays the default**, and both trained models stay experimental until they meet every rule. No limit in [promotion.json](../../ml/evaluation/promotion.json) has changed since Phase 08, and a test fails if one does.

| Rule | Measured on | `roadlens7n` | `roadlens7s` |
|---|---|---|---|
| Better on shared types | **Sri Lankan test set, 10 places** | **BLOCKED**: no footage | **BLOCKED**: no footage |
| No shared type much worse | **Sri Lankan test set, 10 places** | **BLOCKED**: no footage | **BLOCKED**: no footage |
| Every type usable | **Sri Lankan test set** | **BLOCKED**: no footage | **BLOCKED**: no footage |
| Fast enough | Reference computer | PASS | PASS |
| Shown in Sri Lanka | Sri Lankan test set | **BLOCKED**: no footage | **BLOCKED**: no footage |

**Decision for both: BLOCKED.** Nothing that could be measured has failed since the amendments below, but the evidence from Sri Lanka is missing. The failures in India in Phase 08 stay on record in the [model card](../MODEL_CARD.md#approval).

| Status | When |
|---|---|
| APPROVED | Every rule passes **and** the owner has agreed: `--owner "name, date, where"` |
| NOT APPROVED | A rule was measured and failed |
| BLOCKED | Evidence is missing or too small, or only the owner's agreement is missing |

Until Phase 12 the script approved a model as soon as every rule passed, without asking anyone. It now also keeps earlier decisions instead of replacing them, and a test fails if a model is marked as approved by hand.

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
- **Not changed then:** the first two rules, which the next amendment moved to Sri Lanka.
- From now on, no rule changes after a Sri Lankan result has been seen.

## Protocol amendment of 2026-12-30

**Both comparisons with the baseline are now made on the Sri Lankan test set, and decide only with at least 10 test places.** Approved by the project owner on 2026-12-30.

| | Before | After |
|---|---|---|
| Better on shared types | Lower end of the 95% interval of the gain in mAP50 above 0, on the Indian test set | **The same limit**, on the frozen Sri Lankan test set |
| No shared type much worse | AP50 falls by at most 0.03, on the Indian test set | **The same limit**, on the frozen Sri Lankan test set |
| Test places for these two | No minimum | **10.** With fewer they are reported as "pilot only", and the model is BLOCKED |
| The Indian comparison | Decided | Is recorded next to the decision, and decides nothing |

- **Why Sri Lanka:** both trained models learned from Bengaluru, and the pretrained one did not. The Indian comparison therefore favours them, and says little about the roads RoadLens is made for.
- **What was known:** both trained models **passed** these two rules in India (gains of +0.318 and +0.360). No Sri Lankan recording, label or result existed.
- **Effect:** it can only make approval harder. Two passes are given up and must be earned again.
- **Not changed:** every limit, and the other three rules. The pilot still needs 3 places.

**Why 10 places.** The interval comes from drawing places again, which is too narrow when there are few. In a [simulation](../evidence/phase-12-gate.json) a model that is **not better at all** was called better this often. The intended share is 2.5%:

| Test places | 3 | 4 | 5 | 6 | 8 | 10 | 20 | 30 |
|---|---|---|---|---|---|---|---|---|
| Wrongly "better" | 12.3% | 9.8% | 7.7% | 7.0% | 5.6% | 4.8% | 3.5% | 3.2% |

The differences between places are invented, so the exact figures depend on that choice; the direction does not.

### How places are shared out

**The first 10 places go to the test set**, instead of the first 3. Approved by the project owner on 2026-12-30, when no place was registered.

- **Why:** with the earlier split, 10 test places needed 32 filmed places. Now they need 10.
- **The cost:** there are no Sri Lankan places for training or tuning before the 11th. After that, places go where most is missing: half training, 20% validation, 30% test.
- **Not changed:** the order is still decided by a fixed calculation and not by a person, a place never changes its split, and the pilot needs 3 places.
