# 0012. Explainable congestion rules, line-pair speed, and showing unvalidated estimates

Status: accepted, implemented.

**Context.** The owner asked for congestion levels, optional calibrated speed, data quality and alerts. No labelled
congestion data or reference speeds exist. The SRS had said that both stay hidden until validated.

**Decision.**

- Congestion is a **weighted sum of three visible factors**, not a trained model. Each factor's points are shown.
  The number of vehicles alone can never raise the level.
- Estimates are **shown before validation**, because the owner's instructions require it. They are labelled as estimates
  in the page, and the API sends `validated: false`. The release targets in SRS section 6 still decide when that
  label may go.
- Speed uses **two counting lines and one measured distance**. Without them there is no speed in any unit.
- The covered share is a **union on a grid**, so overlapping boxes are not added together.
- A **missing answer is a result**: every level and speed can be withheld, with a reason.
- All of it is plain Python in `analytics/`, shared by live sessions, uploads and evaluation. Only the camera check
  needs the picture, so it lives in `vision/`.

**Alternatives.** A trained classifier has no training data. A road-plane homography would correct perspective and give
speed anywhere in the picture, but needs four or more surveyed points; it can be added behind the same interface.
Absolute pixel speed is simpler than motion relative to vehicle size, but depends on the camera's distance.

**Consequences.** The rules can be wrong in ways that only labels will show, and a first small check suggests that they
are too low for dense, moving traffic. Results depend on a sensible region. Moving the camera stops speed and, if it
moves far, congestion too.
