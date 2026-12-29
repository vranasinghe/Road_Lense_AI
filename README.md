# RoadLens AI

[![Checks](https://github.com/vranasinghe/Road_Lense_AI/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/vranasinghe/Road_Lense_AI/actions/workflows/ci.yml) [![Licence: AGPL-3.0](https://img.shields.io/badge/licence-AGPL--3.0-blue)](LICENSE)

RoadLens watches a road through a phone, laptop camera or uploaded video. It finds vehicles, follows them, and counts them by type and
direction as they cross a line you draw. The results become live charts and a saved history.

![The live page: tracked cars on a motorway with boxes and numbers, a counting line, and the counts beside it](docs/images/live.png)

*The real application on the sample video, played as if it were a camera. Video by LarsMueller, CC0.*

**Status: version 0.10.0, a project that runs on your own computer with Docker.** It is prepared for a public server but not deployed, so there is no public address.

## The problem

Counting traffic by hand is slow, and fixed sensors are expensive. Many junctions, in Sri Lanka and elsewhere, are therefore never measured. RoadLens
explores how far a phone, an open detector and careful counting can go, and is open about where they fail.

## What it does

- Live camera with tracked boxes, drawn on exactly the picture they belong to
- Up to four counting lines with two directions each, and regions to ignore the rest of the scene
- Uploaded video, analysed by the file's own frame times. A sample video needs no camera
- Traffic conditions: flow, estimated congestion with its reasons, data-quality warnings, alerts, and average speed after you measure a distance
- History by minute, five minutes or hour, which separates "nothing observed" from "no vehicles", with CSV export
- No accounts, no face or number-plate recognition, and no stored video

## How accurate is it?

**Nobody knows yet for Sri Lankan traffic, because it has not been tested there.** These four numbers measure different things:

| Question | Measure | Result |
|---|---|---|
| Does it find and name the vehicles in a picture? | Detection, AP50 (0 to 1) on 819 pictures from Bengaluru, five shared types | **0.451** with the default model |
| Does it count a crossing once, in the right direction? | Counting, on five short European clips | 138 to 140 of 140 crossings matched, but we made both the labels and the tests |
| Does it keep the same number on the same vehicle? | Tracking accuracy | **Not measured** |
| Is it fast enough? | Throughput on this laptop's processor, limited to 2 cores | 25 frames a second for one visitor, 15 for two |

Congestion levels agreed with only 2 of 6 labels in a first check, and speeds have never been compared with a real one. Treat both as untested estimates.
Details: [detection](docs/MODEL_CARD.md), [counting](docs/COUNTING.md#real-clips), [conditions](docs/ANALYTICS.md#evaluation), [speed](docs/BENCHMARKS.md).

### Three models, one approved

| Model | AP50, five shared types | Also knows | State |
|---|---|---|---|
| YOLO26n, pretrained | 0.451 | | **Approved, the default** |
| RoadLens7n, trained here | 0.768 | Three-wheelers, vans | Experimental |
| RoadLens7s, trained here, larger | 0.811 | Three-wheelers, vans | Experimental |

The two trained models learned from Indian traffic cameras and were tested on the same 819 pictures from there. Their approval was tied to rules written before training, and one asks for evidence from Sri Lanka, which does
not exist. A better score in another country is not that evidence. So the default knows bicycles, cars, motorcycles, buses and trucks, and **not three-wheelers or vans**. Production refuses to run an unapproved model, and the trained files are
not published. The tools for the Sri Lankan test are [ready](docs/evaluation/README.md) and read files from a real [CVAT](docs/evaluation/CVAT.md) correctly; the footage is missing.

## Try it

With [Docker](https://docs.docker.com/get-started/get-docker/):

```powershell
docker compose up --build --wait
```

Open <http://localhost:8080>. Building takes several minutes the first time. Press **Start camera**, or go to **Video file** and use the sample.

To work on the code you need [uv](https://docs.astral.sh/uv/) and Node.js 24. Terminal 1:

```powershell
cd backend
uv sync
uv run python ../scripts/fetch_weights.py
uv run python -m app
```

Terminal 2, then open <http://localhost:3100>:

```powershell
cd frontend
npm ci
npm run dev
```

A phone needs HTTPS, and saved history needs a database; the [development guide](docs/DEVELOPMENT.md) explains both. Settings are in [CONFIGURATION.md](docs/CONFIGURATION.md).

## How it works

```mermaid
flowchart TB
  B["Browser: camera, boxes, charts"] <-->|"frames up, boxes and counts down"| W["Caddy: pages and HTTPS"]
  W <--> S["FastAPI server"]
  S --> D["YOLO26n finds vehicles"]
  D --> T["ByteTrack follows them"]
  T --> C["Lines and regions count them"]
  S -->|"counts, never pictures"| P[("PostgreSQL")]
```

One frame is under way at a time, so a slow server gives fewer frames rather than late ones. [ARCHITECTURE.md](docs/ARCHITECTURE.md) has the details, and
[docs/adr](docs/adr/) the reasons.

**Built with** Python 3.12, FastAPI, PyTorch, Ultralytics YOLO26, OpenCV, SQLAlchemy, PostgreSQL 18, Next.js 16, React 19, Tailwind 4, Caddy, Docker.

## Screens

| History | On a small screen |
|---|---|
| ![History page with crossings for every five minutes, vehicle types, directions and congestion levels](docs/images/history.png) | ![Live page at the width of a phone](docs/images/phone.png) |

The history shows the built-in sample session, which is invented and says so. The small screen is a desktop browser made narrow, not a phone.

## Tests

```powershell
cd backend; uv run pytest
cd frontend; npm test; npm run e2e
```

With the containers running, `uv run python ../scripts/check_stack.py` in `backend` checks them from outside: limits, crashes, a lost database, backup and restore. GitHub runs all of it on
Linux for every change.

## Privacy and security

Frames leave your device for the server, stay in memory, and are gone once the result is sent. An uploaded file is deleted after its analysis. Saved history holds counts and times for 30 days. See
[PRIVACY.md](docs/PRIVACY.md), the [threat model](docs/THREAT_MODEL.md), the [security audit](docs/security/AUDIT.md) and the
[known vulnerabilities](docs/security/VULNERABILITIES.md).

## Limitations

- Accuracy is not established for real use, and the camera must stand still
- Vehicles close together or far away are missed; at night or in rain it has barely been tried
- It has run on a laptop's camera and with simulated ones, never yet on a phone ([devices](docs/DEVICES.md))
- One server process holds all sessions, so a restart ends them, and it cannot grow by adding copies
- Not for enforcement, safety or legal decisions

## Documents

| About | Read |
|---|---|
| Product | [Requirements](docs/SRS.md), [roadmap](docs/ROADMAP.md), [traceability](docs/TRACEABILITY.md), [changelog](CHANGELOG.md) |
| Computer vision | [Detection](docs/DETECTION.md), [model card](docs/MODEL_CARD.md), [training](docs/TRAINING.md), [datasets](docs/DATASETS.md), [annotation rules](docs/ANNOTATION.md), [filming guide](docs/COLLECTION_GUIDE.md), [state of the evaluation](docs/evaluation/README.md), [plan for Sri Lanka](docs/EVALUATION_PLAN.md), [counting](docs/COUNTING.md), [traffic conditions](docs/ANALYTICS.md) |
| Software | [Architecture](docs/ARCHITECTURE.md), [API](docs/API_CONTRACT.md), [data model](docs/DATA_MODEL.md), [development](docs/DEVELOPMENT.md) |
| Operation | [Configuration](docs/CONFIGURATION.md), [deployment, rollback, backup](docs/DEPLOYMENT.md), [benchmarks](docs/BENCHMARKS.md), [hosting](docs/HOSTING.md), [devices](docs/DEVICES.md), [release checklist](docs/RELEASE_CHECKLIST.md) |
| Phase reports | [00](docs/phases/PHASE-00-REPORT.md), [01](docs/phases/PHASE-01-REPORT.md), [02](docs/phases/PHASE-02-REPORT.md), [03](docs/phases/PHASE-03-REPORT.md), [04](docs/phases/PHASE-04-REPORT.md), [05](docs/phases/PHASE-05-REPORT.md), [06](docs/phases/PHASE-06-REPORT.md), [07](docs/phases/PHASE-07-REPORT.md), [08](docs/phases/PHASE-08-REPORT.md), [09](docs/phases/PHASE-09-REPORT.md), [10](docs/phases/PHASE-10-REPORT.md), [11](docs/phases/PHASE-11-REPORT.md), [12](docs/phases/PHASE-12-REPORT.md) |
| Portfolio | [Case study](docs/portfolio/CASE_STUDY.md), [video script](docs/portfolio/DEMO_VIDEO.md) |

| Folder | Contents |
|---|---|
| `backend/` | Server and database migrations |
| `frontend/` | Interface |
| `ml/` | Data preparation, training, evaluation, approval rules |
| `infrastructure/` | Web server, database scripts, deployment |
| `scripts/` | Downloads, benchmarks and checks |

## Licence

[GNU AGPL v3.0](LICENSE) (`AGPL-3.0-only`). Whoever offers RoadLens over a network must offer its source to the users. Model weights and data have their own terms: see
[LICENSING.md](docs/LICENSING.md). The sample video is by LarsMueller, CC0.
