# RoadLens AI: portfolio texts

For the project entry on venuja.online. Every number here comes from a file in [docs/evidence](../evidence/). Screenshots are in
`docs/images`, made from the running application. **Do not add** a live link before the site is deployed, or say that anyone uses RoadLens.

**Title:** RoadLens AI — Real-Time Traffic Intelligence and Computer Vision Platform

## Short description

> RoadLens turns a phone, laptop camera or road video into a traffic counter. It detects vehicles, follows each one, and counts them by type and direction as they cross a line you draw, live
> in the browser. I built the whole system: computer vision, model training and evaluation, API, interface, database, containers and automated checks. It is open source, stores no footage, and says
> plainly what has not been validated.

**One line:** Live vehicle detection, tracking and directional counting in the browser, with honest evaluation.

## Case study

**The problem.** Counting traffic by hand is slow, and fixed sensors are expensive, so many junctions are never measured. I wanted to know how far an ordinary camera, an open detector and
careful counting can go, and where they fail.

**What I built.** The browser sends camera frames over a WebSocket. A Python server finds vehicles with YOLO26n, follows them with ByteTrack, and counts a vehicle once when its path crosses a line. Results return
matched to exactly the frame they belong to. One frame is under way at a time, so a slow server means fewer frames, not a growing delay. Uploaded videos use the file's own timestamps, so counts do not depend on how fast the
server is. PostgreSQL keeps minute totals, which can be explored and exported as CSV.

**The model question.** I trained two detectors on Indian traffic pictures (UVH-26, Indian Institute of Science), because the standard model does not know three-wheelers or vans. Before training, I wrote down what a
model must show to be approved. Both scored far better on the test pictures:

| Detector | AP50 on five shared vehicle types | Approved for use |
|---|---|---|
| YOLO26n, pretrained | 0.451 | Yes, the baseline |
| RoadLens7n, trained | 0.768 | No |
| RoadLens7s, trained, larger | 0.811 | No |

*819 daytime pictures from 390 camera places in Bengaluru, India, none of them used in training.*

Neither was approved. One rule asks for evidence from Sri Lanka, where the tool is meant to be used, and that data does not exist yet. A better score in another country is not that evidence, so the public version runs the
baseline, and the server refuses to start with an unapproved model.

**Engineering.** The whole system starts with one command. Every change runs more than a thousand automated tests, in Chromium, Firefox and WebKit, and checks the running containers from outside: a killed server, a lost
database, a third visitor, a restored backup. A failed deployment returns to the earlier version by itself. Frames never touch the disk, and a session that a visitor deletes stays deleted even when an older backup is restored.

**What I learned.** The hard part was not detection but being right about it: matching boxes to the right frame, counting a vehicle once while it wavers on the line, and separating "no vehicles" from "nobody was
looking". Tests on GitHub's Linux computers also found a real defect that my own computer hid.

**What is not known.** Accuracy on Sri Lankan roads, at night and in rain is unmeasured. Congestion levels and speeds are untested estimates. It is a portfolio project, not a measuring instrument, and no authority or
customer uses it.

## Main features

- Live camera monitoring with tracked boxes, in the browser, without an account
- Up to four counting lines, each with two named directions
- Video upload, and a sample video for visitors without a camera
- Flow, estimated congestion with its reasons, data-quality warnings, alerts, and average speed after calibration
- History by minute, five minutes or hour, with CSV export
- No stored footage, no face or number-plate recognition

## Computer vision pipeline

1. **Capture:** the browser sends one JPEG frame and waits for its result.
2. **Detect:** YOLO26n at 640 pixels finds bicycles, cars, motorcycles, buses and trucks.
3. **Track:** ByteTrack gives each vehicle a temporary number, which is forgotten 10 seconds after it was last seen.
4. **Filter:** regions leave out parked vehicles and other parts of the scene.
5. **Count:** a crossing counts when the path passes the line far enough to be sure, once for each vehicle and line.
6. **Summarise:** minute totals, flow, estimated congestion and data-quality flags.

## Research method

- Data with a clear licence and recorded checksums, split by camera place so that no place is in both training and test
- Approval rules fixed before training, with 95% intervals for the gain over the baseline
- Detection, counting, tracking and speed reported as separate questions. Tracking accuracy was not measured, and the report says so
- Known gaps: labels made by students correcting a model, one training run for each model, daytime only

## Technology

**Vision:** Python 3.12, PyTorch, Ultralytics YOLO26, ByteTrack, OpenCV. **Server:** FastAPI, SQLAlchemy, PostgreSQL 18. **Interface:** Next.js 16, React 19, TypeScript, Tailwind 4. **Operation:** Docker Compose, Caddy, GitHub
Actions, Trivy, gitleaks.

## Links

- Source: <https://github.com/vranasinghe/Road_Lense_AI>
- Architecture diagram: in the [README](../../README.md#how-it-works)
- Demonstration video: *not recorded yet* ([script](DEMO_VIDEO.md))
- Live demo: *not deployed*

**Credit that must stay with the pictures and results:** sample video by LarsMueller (CC0); UVH-26 by A. Sharma et al., Indian Institute of Science (CC BY 4.0); YOLO26 by Ultralytics (AGPL-3.0).
