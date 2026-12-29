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
| **08** | Custom vehicle detector: data, training, evaluation, model choice and rollback | FR-EVL, FR-MDL | [Report](phases/PHASE-08-REPORT.md). Results published, whether or not the model is approved |
| **09** | Security, containers, checks on GitHub, readiness for a public demo | FR-DEM, NFR-SEC, NFR-PRI, NFR-ACC | [Report](phases/PHASE-09-REPORT.md). Ready to deploy; not deployed |
| **10** | Release preparation: server setup, backups elsewhere, monitoring, recovery, one-hour run | NFR-PRI, NFR-OBS, NFR-REL | [Report](phases/PHASE-10-REPORT.md). A project that runs locally in Docker; public hosting is deferred by the owner |
| Deferred | Public deployment on an approved host, real phones, speed on that host | FR-DEM-01, FR-CAM; NFR-PER-04 | A new visitor completes the demo over HTTPS on a phone |
| 11, prepared | Collection guide, register, labelling rules, agreement, detection, counting and tracking evaluation, van and colour analysis ([report](phases/PHASE-11-REPORT.md)) | | Tools reproduce known results. **Data: blocked** |
| 12, prepared | Stricter checks, real CVAT files, speed of three models, approval only with the owner ([report](phases/PHASE-12-REPORT.md)) | | **Pilot: blocked, no footage.** Two rules amended by the owner |
| 13, proposed | Filming, labelling and the first measurement of the default model | | Three places by day and at dusk, 300 vehicles, 300 crossings, two labellers |
| Later | Sri Lankan evaluation set ([plan](EVALUATION_PLAN.md)), checked counting, congestion and speed labels, trained congestion model, forecasting, GPU | | Required data exists |

Checked in every phase from 01: NFR-CMP, NFR-MNT, NFR-OBS and NFR-RSP.

**Start early:** collecting and labelling permitted footage takes the longest and can begin during
Phase 01. Measuring a candidate host is also worth doing before Phase 09, since it could change
[decision 0004](adr/0004-websocket-frames.md).

## Blockers

| Blocker | Blocks | Who |
|---|---|---|
| No labelled Sri Lankan footage, and no person has checked our own labels | Approving a trained model, and all accuracy claims | Owner |
| No congestion labels from two people, and no reference speeds | Validating congestion and speed | Owner |
| Hosting deferred by the owner on 2026-12-29. [HOSTING.md](HOSTING.md) recommends one | Public demo | Owner |
| No Android phone or iPhone tried. [DEVICES.md](DEVICES.md) has the test sheet | Saying that phones work | Owner |

## Candidate versions

Latest stable releases seen on 2026-12-28. **Compatibility has not been tested**; each is locked when
its phase installs it.

The Phase 01 frontend versions are now locked in `frontend/package-lock.json`. The backend versions are locked in `backend/uv.lock`.
scikit-learn and MLflow were candidates and turned out not to be needed.
