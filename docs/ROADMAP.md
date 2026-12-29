# Roadmap

Phases 07 to 09 are a proposed order. The database moved from 03 to 07 as the owner set Phases 03 to 06. Phase 05 includes uploaded video, and Phase 06 took in congestion and speed, which had been planned last. Later phase instructions from the owner take priority, including over numbering.
Each phase ends with working software, tests and a report in `docs/phases/`.

| Phase | Result | Main requirements | Done when |
|---|---|---|---|
| **00** | Requirements, design, verified inference foundation | | [Report](phases/PHASE-00-REPORT.md) |
| **01** | Live camera with tracked boxes in the browser | FR-CAM, FR-DET, FR-TRK; NFR-PER-01 to 03 | [Report](phases/PHASE-01-REPORT.md). Verified with a synthetic camera; a physical camera is still to be tried |
| **02** | Lines, directional counts and live metrics | FR-CNT, FR-MET | [Report](phases/PHASE-02-REPORT.md). Scripted paths give exact counts; real-world accuracy is unvalidated |
| **03** | Verified model service, image detection and stage timings | FR-DET | [Report](phases/PHASE-03-REPORT.md). Boxes match marked vehicles in real photos; accuracy is unvalidated |
| **04** | Regions, numbered crossings, rolling rates and a first check on real clips | FR-TRK, FR-CNT, FR-ROI, FR-MET | [Report](phases/PHASE-04-REPORT.md). Five clips were tried; accuracy is unvalidated |
| **05** | Matched live overlays, protocol 2, camera and rate controls, uploaded video | FR-CAM, FR-VID; NFR-SEC, NFR-PRI | [Report](phases/PHASE-05-REPORT.md) |
| **06** | Traffic conditions: measurements, congestion, calibrated speed, data quality, alerts | FR-CON, FR-SPD, FR-QUA, FR-ALR | [Report](phases/PHASE-06-REPORT.md). Formulas are tested; levels and speeds are unvalidated |
| **07** | PostgreSQL, sessions, history and CSV | FR-SES, FR-HIS, FR-EXP, FR-LBL; NFR-REL, NFR-PER-05 | [Report](phases/PHASE-07-REPORT.md). Screen, database and CSV totals agree |
| **08** | Evaluation on labelled footage, including congestion and speed | FR-EVL | Results published, whether or not targets are met |
| **09** | Security, accessibility, containers and public demo | FR-DEM, NFR-SEC, NFR-PRI, NFR-ACC | A new visitor completes the demo over HTTPS |
| Later | Trained congestion model, forecasting, local vehicle classes, GPU | | Required data exists |

Checked in every phase from 01: NFR-CMP, NFR-MNT, NFR-OBS and NFR-RSP.

**Start early:** collecting and labelling permitted footage takes the longest and can begin during
Phase 01. Measuring a candidate host is also worth doing before Phase 09, since it could change
[decision 0004](adr/0004-websocket-frames.md).

## Blockers

| Blocker | Blocks | Who |
|---|---|---|
| Too little labelled footage, and no person has checked the labels | Phase 08 and all accuracy claims | Owner |
| No congestion labels from two people, and no reference speeds | Validating congestion and speed | Owner |
| Docker engine not running | Phase 09 | Owner |
| No host chosen | Phase 09 | Owner, after measurement |

## Candidate versions

Latest stable releases seen on 2026-12-28. **Compatibility has not been tested**; each is locked when
its phase installs it.

The Phase 01 frontend versions are now locked in `frontend/package-lock.json`. Still to be added:
SQLAlchemy 2.1.10, Alembic 1.20.1,
psycopg 3.3.11, scikit-learn 1.10.0, MLflow 3.19.0.
