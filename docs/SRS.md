# Software Requirements Specification

RoadLens AI, version 1.0 of this document, 2026-12-28.

## 1. Purpose and boundaries

RoadLens turns road video from a phone, laptop camera or uploaded file into vehicle counts by type
and direction, with metrics that state how reliable they are.

**Users:** a visitor trying the public demo; a student or analyst surveying a road; a portfolio
reviewer judging the engineering.

**In scope:** a fixed, steady camera; one camera per session; daylight; five classes (bicycle, car,
motorcycle, bus, truck), and three-wheeler and van with a model that knows them.

**Out of scope:** number plates, faces, driver or pedestrian identification, following a vehicle
between cameras, law enforcement, traffic-signal control, and any safety-critical use.

**Assumptions:** the camera does not move during a session. The user is allowed to film the location.

## 2. MVP scope

| Tier | Features | Rule for release |
|---|---|---|
| **Essential MVP** | Camera, live detection, uploaded video, classification, tracking IDs, line counts, region of interest, live metrics, history, sessions, CSV export, model evaluation, public demo | Acceptance criteria below pass |
| **Shown as an estimate** | Congestion level; average speed in km/h; congestion alerts | Labelled as unvalidated everywhere until the targets in section 6 pass. Changed in Phase 06 on the owner's instructions; before, they were to stay hidden |
| **Validated advanced** | Fine-tuned model; trained congestion model; GPU deployment | Hidden from users until its validation in section 6 passes |
| **Future research** | Traffic forecasting; proof of accuracy in Sri Lanka; night and rain; anomaly detection; multiple cameras | Needs data that does not exist yet |

- **Forecasting** needs real history: at least 8 weeks of regular counts at one site, and it must
  beat a "same time last week" baseline on held-out weeks. Synthetic data cannot satisfy this.
- **Speed in km/h** needs a distance measured on the road for each camera position. Without it the
  product shows no speed, in any unit. Its accuracy needs reference speeds.
- **Unavailable metrics** are shown as unavailable with a reason, never as zero or a guess.

## 3. Functional requirements

Priority: **M** = Essential MVP, **A** = advanced. Status: every requirement is *planned*
unless the last column says otherwise.

### Camera and input

| ID | Pri | Requirement | Acceptance criterion | Status |
|---|---|---|---|---|
| FR-CAM-01 | M | Start the browser camera after a user action | Preview appears within 3 s of permission on current Chrome (desktop and Android) and iOS Safari | See [matrix](TRACEABILITY.md) |
| FR-CAM-02 | M | Choose the front or rear camera | On a phone with both, switching shows the other camera within 3 s. With one camera, the control is hidden | See [matrix](TRACEABILITY.md) |
| FR-CAM-03 | M | Explain camera failures | Denied, missing, in use and insecure-page cases each show a distinct message and a next step | See [matrix](TRACEABILITY.md) |
| FR-CAM-04 | M | Release the camera | All tracks are stopped within 1 s of Stop, navigation or page close | See [matrix](TRACEABILITY.md) |
| FR-VID-01 | M | Analyse an uploaded video | An MP4, MOV or WebM (H.264, H.265, VP8, VP9 or AV1) up to 100 MB, 5 minutes and 1920x1080 completes; other files are rejected with a specific reason before analysis | See [matrix](TRACEABILITY.md) |
| FR-VID-02 | M | Show progress and allow cancelling | Progress updates at least every 2 s; cancel stops work within 5 s and deletes the file | See [matrix](TRACEABILITY.md) |
| FR-VID-03 | M | Give repeatable results | The same file, settings and software on the same machine give identical counts in 3 runs | See [matrix](TRACEABILITY.md) |

### Detection, classification and tracking

| ID | Pri | Requirement | Acceptance criterion | Status |
|---|---|---|---|---|
| FR-DET-01 | M | Detect vehicles in live frames | Boxes come from real inference; each result carries the ID of its frame | See [matrix](TRACEABILITY.md) |
| FR-DET-02 | M | Classify vehicles into the classes the running model knows, five by default | No other class is ever returned; the class counted is the confidence-weighted majority over the track | See [matrix](TRACEABILITY.md) |
| FR-DET-03 | M | Adjustable display confidence | Changing it (0.1 to 0.9) affects drawn boxes only; counts do not change | See [matrix](TRACEABILITY.md) |
| FR-TRK-01 | M | Give each vehicle a temporary ID | ID stays the same through a 5-frame gap in the unit test | Done |
| FR-TRK-02 | M | Isolate sessions | Two interleaved sessions never share IDs, counts or state | See [matrix](TRACEABILITY.md) |
| FR-TRK-03 | M | Keep IDs temporary | IDs restart each session, are erased from the database when it ends, and are never in the CSV or a history answer | See [matrix](TRACEABILITY.md) |

### Counting and region of interest

| ID | Pri | Requirement | Acceptance criterion | Status |
|---|---|---|---|---|
| FR-CNT-01 | M | Draw 1 to 4 counting lines on the live video. Nothing is counted until a line is saved | Works with mouse, touch and keyboard; lines are stored as normalised coordinates | See [matrix](TRACEABILITY.md) |
| FR-CNT-02 | M | Count crossings by direction | Scripted paths in both directions give exact counts, with user-visible direction names | See [matrix](TRACEABILITY.md) |
| FR-CNT-03 | M | Prevent double counting | A track is counted at most once per line, including when it jitters on or reverses over the line | See [matrix](TRACEABILITY.md) |
| FR-CNT-04 | M | Ignore paths that miss the line | A path crossing the line's extension but not the drawn segment gives no count | See [matrix](TRACEABILITY.md) |
| FR-ROI-01 | M | Optionally limit measurement to 1 to 4 polygons of 3 to 12 points | Vehicles whose ground point is outside are not counted or measured; a self-crossing polygon is rejected | See [matrix](TRACEABILITY.md) |

### Metrics, history and export

| ID | Pri | Requirement | Acceptance criterion | Status |
|---|---|---|---|---|
| FR-MET-01 | M | Show live metrics | Visible vehicles, counts by class and direction, and processed FPS update at least once a second | See [matrix](TRACEABILITY.md) |
| FR-MET-02 | M | Show flow honestly | Vehicles per hour appears only after 60 s of observation and states the window used | See [matrix](TRACEABILITY.md) |
| FR-MET-03 | M | Show data quality | Dropped frames, processed FPS and observed time are visible. Below 10 FPS a "counts may be unreliable" warning shows (raised from 5 after the Phase 02 simulation) | See [matrix](TRACEABILITY.md) |
| FR-HIS-01 | M | Show historical charts | Totals per session, class, direction and minute equal the stored rows exactly | See [matrix](TRACEABILITY.md) |
| FR-HIS-02 | M | Separate zero from missing | A minute with no observation is a gap in the chart, not zero | See [matrix](TRACEABILITY.md) |
| FR-EXP-01 | M | Export a session as CSV | Export totals equal the on-screen totals; opens as UTF-8; text starting with `=`, `+`, `-` or `@` is neutralised | See [matrix](TRACEABILITY.md) |
| FR-LBL-01 | M | Label synthetic data | Synthetic sessions carry a visible label on every screen and a value in every CSV row | See [matrix](TRACEABILITY.md) |

### Traffic conditions

Definitions, formulas and limits are in [ANALYTICS.md](ANALYTICS.md).

| ID | Pri | Requirement | Acceptance criterion | Status |
|---|---|---|---|---|
| FR-CON-01 | A | Estimate congestion as free flow, light, moderate, heavy or severe | Uses share covered, standing share and relative motion, never the vehicle count alone. Shows "insufficient data" with a reason until 15 s were observed. Labelled as unvalidated until section 6 passes | See [matrix](TRACEABILITY.md) |
| FR-CON-02 | A | Explain the congestion level | The page and API give each factor's value, weight and points, which add up to the score | See [matrix](TRACEABILITY.md) |
| FR-CON-03 | A | Tell picture measurements from road measurements | Everything measured in the picture is labelled so, with no unit of road length | See [matrix](TRACEABILITY.md) |
| FR-SPD-01 | A | Estimate average speed from two lines and a measured distance | A scripted vehicle of known speed is measured within 1%. Without a valid calibration no speed appears | See [matrix](TRACEABILITY.md) |
| FR-SPD-02 | A | Refuse bad calibrations and implausible speeds | Each documented limit is tested | See [matrix](TRACEABILITY.md) |
| FR-QUA-01 | A | Report data problems | Too few frames, low rate, camera movement, missing calibration, failed detections and old figures each show a message, and withhold what they make unreliable | See [matrix](TRACEABILITY.md) |
| FR-ALR-01 | A | Raise configurable congestion alerts in the page | One alert per episode, after the level has lasted the chosen time | See [matrix](TRACEABILITY.md) |

### Sessions, evaluation and demo

| ID | Pri | Requirement | Acceptance criterion | Status |
|---|---|---|---|---|
| FR-SES-01 | M | Create, start, stop, view and delete sessions | Each works from the interface; delete removes all of the session's rows | See [matrix](TRACEABILITY.md) |
| FR-SES-02 | M | Survive a short disconnection | Reconnecting within 30 s continues the same counts; after that, the session is closed and marked | See [matrix](TRACEABILITY.md) |
| FR-SES-03 | M | Keep visitors' data separate | A request using another workspace's token gets 404 for every session endpoint | See [matrix](TRACEABILITY.md) |
| FR-EVL-01 | M | Evaluate the model reproducibly | One command produces the section 6 metrics with dataset version, model hash and sample sizes | |
| FR-MDL-01 | S | Choose a recorded model version, and go back | One setting changes file, checksum and classes together; a version that cannot be loaded is replaced by the baseline, and this is reported | See [matrix](TRACEABILITY.md) |
| FR-MDL-02 | S | Approve a trained model by evidence only | A version that fails any rule in `ml/evaluation/promotion.json` does not start without an explicit override | See [matrix](TRACEABILITY.md) |
| FR-EVL-02 | M | Publish only measured accuracy | The model page shows "Not evaluated" until an evaluation record exists | See [matrix](TRACEABILITY.md) |
| FR-DEM-01 | M | Offer a public demo over HTTPS | A new visitor can complete a live session, and a sample-video session without a camera | See [matrix](TRACEABILITY.md) |
| FR-DEM-02 | M | Handle a full server | Beyond the session limit, visitors get a "busy" message; running sessions keep working | See [matrix](TRACEABILITY.md) |
| FR-DEM-03 | M | Offer the source code | Every page links to the public source of the exact version running, as AGPL-3.0 section 13 requires | See [matrix](TRACEABILITY.md) |

## 4. Non-functional requirements

"Reference machine" is the development laptop: i9-13900HX, CPU inference. These are **targets**, not
results, except where a measurement is quoted.

| ID | Requirement | Target and check |
|---|---|---|
| NFR-PER-01 | Live rate | At least 10 processed FPS for one session at 640 on the reference machine, over 5 minutes. *Measured on synthetic input: 20.5 FPS over 10 minutes with a simulated visitor, 15.3 in Chrome over 12 s* |
| NFR-PER-02 | Live delay | 95th percentile from capture to drawn result at most 300 ms on localhost. *Measured: 103 ms* |
| NFR-PER-03 | No growing backlog | At most 1 frame in flight and 1 waiting; delay in the last minute of a 10-minute run is within 20% of the first |
| NFR-PER-04 | Public demo rate | At least 5 processed FPS for one session on the chosen host. *Not measured* |
| NFR-PER-05 | API speed | 95th percentile under 300 ms for history of 100 sessions |
| NFR-REL-01 | Cleanup | After 20 connect and disconnect cycles, no trackers remain and memory grows less than 10% |
| NFR-REL-02 | Crash loss | At most 10 s of counts lost if the server stops; unfinished work is marked interrupted at restart |
| NFR-SEC-01 | Input limits | Oversized, malformed or wrong-type input is rejected without a crash, tested per limit in the API contract |
| NFR-SEC-02 | Dependencies | CI fails on a known vulnerability unless it has a documented exception |
| NFR-PRI-01 | No footage kept | No live frame is written to disk or logs; an uploaded file is deleted within 1 minute of finishing and never lives longer than 1 hour |
| NFR-PRI-02 | Retention | Demo sessions are deleted after 30 days |
| NFR-ACC-01 | Accessibility | WCAG 2.2 AA: no serious automated findings, plus a manual keyboard pass; charts have a table alternative |
| NFR-RSP-01 | Responsive | All core tasks work from 360 px wide |
| NFR-CMP-01 | Portability | Runs without a GPU; CI passes on Linux |
| NFR-MNT-01 | Maintainability | Strict typing and lint pass; counting and analytics have no web, database or model imports |
| NFR-OBS-01 | Observability | JSON logs with session ID; metrics for inference time, FPS, dropped frames and active sessions |

## 5. Definitions

- **Ground point:** the bottom centre of a vehicle's box. Used for lines and regions.
- **Crossing:** a ground point moves from clearly one side of a line to clearly the other, and its
  path meets the drawn segment.
- **Observed time:** time covered by processed frames. A gap over 2 s is not observed.
- **Flow (vehicles per hour):** crossings divided by observed hours in the stated window.
- **Average visible:** average number of vehicles visible in the region.
- **Share covered (occupancy):** part of the region's picture area under at least one vehicle box. It is
  not road density, which would need calibration.
- **Relative motion:** movement across the picture compared with the vehicle's own size on screen.

## 6. Evaluation methodology

**Data.** Permitted footage from at least 3 sites and 6 clips, in at least 2 lighting conditions, with
at least 300 hand-labelled crossings in the test set. Split by **site**, so the test site is never
seen during tuning. Record source, licence and labelling rules. Test labels are checked by a second
pass on 10% of clips, with the disagreement rate reported.

**Rules.** Tune on development data only. Freeze settings, then run the test set once per release.
Report sample sizes, per-site and per-class results, and 95% bootstrap intervals resampled by clip.
With so few clips, intervals will be wide and must be shown. Never describe COCO scores or
synthetic runs as RoadLens accuracy.

| Area | Measures | Release target |
|---|---|---|
| Detection | Precision, recall and AP50 per class; mAP50-95 | Report only; establishes the baseline |
| Tracking | HOTA, IDF1, ID switches | Report only |
| **Counting** | Event precision and recall: same line and direction, matched one-to-one within 1 s. Also total absolute count error divided by true count | Precision and recall at least 0.90; error at most 10% |
| Class at crossing | Confusion matrix, macro F1 | Macro F1 at least 0.75 for classes with 30 or more examples |
| Congestion (CON) | Two people label 30 s windows from written definitions; Cohen's kappa between them, then macro F1 for the system | Kappa at least 0.6 and macro F1 at least 0.75, on at least 100 windows |
| Speed | Mean absolute error against reference speeds | At most 10% on at least 50 vehicles |

The targets are starting judgements, not industry standards. A missed target is reported as a miss.

## 7. External dependencies

| Type | Dependency | State |
|---|---|---|
| Data | Permitted, labelled traffic footage | **Missing; blocks all accuracy claims** |
| Data | Weeks of real counts at one site | Missing; blocks forecasting |
| Deployment | HTTPS, which browsers require for camera access outside localhost | Not set up |
| Deployment | Container host with WebSockets, no request-time limit, and at least 2 GB memory. *Loaded server measured 373 MB resident and 1.2 GB committed on Windows* | Not chosen |
| Deployment | PostgreSQL | Local v18 available; hosted not chosen |
| Licensing | Ultralytics AGPL-3.0; see [LICENSING.md](LICENSING.md) | Decided: RoadLens is `AGPL-3.0-only`. The public site must link to its source |
