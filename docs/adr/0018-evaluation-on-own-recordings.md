# 0018: Evaluation on our own recordings

Date: 2026-12-29. Status: accepted.

**Question.** How are Sri Lankan recordings registered, labelled and measured, so that a result can be trusted and repeated without publishing the footage?

**Decision**

- **A public register with codes only.** Exact places, permissions, videos and labels stay on the owner's computer. The register refuses coordinates, telephone numbers and e-mail addresses.
- **Splits by place, in a fixed order, before labelling.** The first ten places are the test set (three until 2026-12-30; [why](../evaluation/PROMOTION_DECISION.md#how-places-are-shared-out)). A later place never moves an earlier one.
- **Freezing.** A version is a list of checksums of every video, picture, label, line and split. The evaluation stops if anything differs.
- **CVAT for boxes and tracks, a small page of our own for crossings.** CVAT runs on the owner's computer and is not a dependency. No free tool was found that records only time, line, direction and type of a crossing, and one HTML file does that without sending anything.
- **People mark faces and plates; software blurs them.** A detector for faces or plates would add a model, a licence and missed cases, and RoadLens has promised to hold no such model.
- **Our own HOTA, IDF1 and identity switches**, about 200 lines, compared with TrackEval. TrackEval is no longer maintained for current NumPy versions and would be a dependency for one table.
- **Limits come from the [requirements](../SRS.md#6-evaluation-methodology) and [promotion.json](../../ml/evaluation/promotion.json)**, and tests fail if they change.

**Rejected:** splitting frames at random (neighbouring frames are nearly the same picture, so the score would be far too high); labels started from a model's boxes in the test set (they favour that model); a public dataset (needs permission from everyone involved).

**Cost:** two people must label the whole test set, which takes days for a few hundred vehicles and crossings.
