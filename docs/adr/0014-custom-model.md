# 0014. Custom model: open data, places kept apart, and approval by rule

Status: accepted, 2026-12-29

**Decision.**

- **Data:** part of UVH-26 (CC BY 4.0), because it has fixed cameras and all seven classes. No Sri Lankan data with a usable licence was found.
- **Split by inferred place**, not by the publisher's random split, which has the same street corners in both parts.
- **Seven classes** in the product: `three_wheeler` and `van` were added to the five. Interface rows appear only for types that the running
  model can recognise.
- **Approval by rules written first** (`ml/evaluation/promotion.json`). They include evidence from Sri Lanka, so results from India alone cannot make
  a model the default.
- **A model catalogue** (`backend/app/vision/models.json`) chosen by one setting, with an automatic return to the baseline when a version cannot be loaded.
- **Our own scoring code**, because Ultralytics' has no ignored vehicles, no intervals by place and no subgroups. A test compares the two.
- **Run records as JSON files in Git instead of MLflow.** A few runs by one person need no tracking server. MLflow can read them in later.

**Alternatives.** Cloud datasets with unclear licences, or scraped photos: refused. Training on RoadLens users' video: refused by
[PRIVACY.md](../PRIVACY.md). Choosing the default by the better score alone: refused, because the score is from another country.

**Consequences.** Database migration 0002 adds two columns. Going back to 0001 is refused once a three-wheeler or van has been
counted, so no count is lost. The checkpoint is not in Git and not published; whoever trains it must back it up. A published model must credit UVH-26.
